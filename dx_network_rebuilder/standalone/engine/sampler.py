"""Read-only LAS/LAZ sampler for ATCO C7. Python 3.9+.
Run: python sample_c7.py [--source PATH] [--radius 8] [--out DIR]
"""
import argparse, csv, json, logging, sys, zipfile, traceback
from collections import Counter
from datetime import datetime
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent

def centers_from_csv(path):
    with path.open(newline='', encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    xy = np.array([(float(r['x']), float(r['y'])) for r in rows], dtype=np.float64)
    if not len(xy) or not np.isfinite(xy).all():
        raise ValueError('Invalid or empty sampling coordinates')
    return np.unique(xy, axis=0), dict(Counter(r['source'] for r in rows))

def select_points(x, y, tree, radius, workers):
    # Exact horizontal radius; no Z restriction and no classification filter.
    xy = np.column_stack((x, y))
    d, _ = tree.query(xy, k=1, distance_upper_bound=np.nextafter(radius, np.inf), workers=workers)
    return d <= radius

def write_csv(path, rows, fields):
    with path.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore'); w.writeheader(); w.writerows(rows)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--centers', type=Path, default=HERE/'sample_centers.csv')
    p.add_argument('--zone', default='11N')
    p.add_argument('--radius', type=float, default=8.0)
    p.add_argument('--out', type=Path, default=HERE/'results')
    p.add_argument('--chunk', type=int, default=500_000)
    p.add_argument('--workers', type=int, default=4)
    a = p.parse_args()
    if not np.isfinite(a.radius) or a.radius <= 0 or a.chunk < 1 or a.workers < 1:
        p.error('radius, chunk and workers must be positive')
    import laspy
    if not a.source.is_dir():
        p.error(f'Cannot access source: {a.source}. Check W: mapping and permissions.')
    source = a.source.resolve(); dest = a.out.resolve()
    if dest == source or source in dest.parents:
        p.error('Output must be outside the source folder. W: is read-only in this workflow.')
    centers, source_counts = centers_from_csv(a.centers)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    run = dest/f'ATCO_C7_Sample_{stamp}'; tiles = run/'samples'; tiles.mkdir(parents=True)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s', handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(run/'run.log', encoding='utf-8')])
    log = logging.getLogger('sampler')
    log.info('Source: %s; radius %.2f m; unique XY %d; source records %s', source, a.radius, len(centers), source_counts)
    # Record scan failures rather than silently ignoring inaccessible directories.
    import os
    scan_errors=[]; files=[]; inventory=Counter(); unsupported=[]
    def scan_error(e): scan_errors.append(str(e)); log.error('SCAN: %s', e)
    for root, dirs, names in os.walk(source, onerror=scan_error):
        dirs.sort(); names.sort()
        for name in names:
            path = Path(root)/name; ext=path.suffix.lower(); inventory[ext or '(none)']+=1
            if ext in ('.las','.laz'): files.append(path)
            elif ext in ('.zlas','.xyz','.pts','.e57','.copc'): unsupported.append(str(path.relative_to(source)))
    files.sort(); log.info('Found %d LAS/LAZ files; inventory %s', len(files), dict(inventory))
    if unsupported: log.warning('Unsupported potential point-cloud formats: %d (see summary)',len(unsupported))
    rows=[]; totals=Counter(); bounds_hits=np.zeros(len(centers), dtype=bool)
    for i, path in enumerate(files, 1):
        rel=path.relative_to(source); target=tiles/f'{i:06d}.laz'
        row=dict(source=str(rel), output='', status='ERROR', input_points=0, sampled_points=0, centers_in_bbox=0, crs='', note='')
        hist=Counter()
        try:
            with laspy.open(path) as reader:
                h=reader.header; row['input_points']=int(h.point_count)
                # Do not reproject or change vertical datum. Reject known incompatible projected CRS.
                try:
                    crs=h.parse_crs()
                    if crs is not None:
                        row['crs']=crs.to_string(); horiz=crs.sub_crs_list[0] if crs.is_compound else crs
                        if horiz.is_geographic or (horiz.is_projected and (any(abs(ax.unit_conversion_factor-1)>1e-8 for ax in horiz.axis_info[:2]) or (horiz.utm_zone and horiz.utm_zone!=a.zone))):
                            raise ValueError('CRS incompatible with metric UTM zone '+a.zone+' sample coordinates: '+row['crs'])
                    else: row['crs']='MISSING'; row['note']='CRS not declared; native XY assumed NAD83(CSRS) UTM 11N'
                except ValueError: raise
                except Exception as exc: row['crs']='UNREADABLE'; row['note']=f'CRS inspection failed: {exc}; native XY assumed'
                lo=np.asarray(h.mins[:2],dtype=float); hi=np.asarray(h.maxs[:2],dtype=float)
                if not np.isfinite([lo,hi]).all() or np.any(lo>hi): raise ValueError('Invalid LAS bounds')
                ix=np.flatnonzero(np.all((centers>=lo-a.radius)&(centers<=hi+a.radius),axis=1)); row['centers_in_bbox']=len(ix)
                if not len(ix): row['status']='OUTSIDE'; continue
                bounds_hits[ix]=True; local=centers[ix]; tree=cKDTree(local)
                log.info('[%d/%d] %s | %s input points | %d nearby centers',i,len(files),rel,f'{h.point_count:,}',len(ix))
                # Write only when a chunk contains selected points. Preserve original point format, scaling and classification.
                writer=None
                try:
                    for points in reader.chunk_iterator(a.chunk):
                        x=np.asarray(points.x); y=np.asarray(points.y)
                        mask=select_points(x,y,tree,a.radius,a.workers)
                        if not mask.any(): continue
                        sel=points[mask]
                        if writer is None: writer=laspy.open(target, mode='w', header=h, do_compress=True)
                        writer.write_points(sel)
                        values, counts=np.unique(np.asarray(sel.classification),return_counts=True)
                        hist.update({int(k):int(v) for k,v in zip(values,counts)})
                        row['sampled_points']+=len(sel)
                finally:
                    if writer is not None: writer.close()
                if row['sampled_points']:
                    with laspy.open(target) as verify:
                        if verify.header.point_count != row['sampled_points']: raise RuntimeError('Output point count mismatch')
                    row['output']=str(target.relative_to(run)); row['status']='OK'; totals.update(hist)
                else: row['status']='NO_POINTS'
                log.info('  retained %s points',f"{row['sampled_points']:,}")
        except Exception as exc:
            target.unlink(missing_ok=True); row['sampled_points']=0; row['output']=''; row['status']='ERROR'; row['note']=repr(exc)
            log.error('FAILED %s: %s',rel,exc)
        finally:
            rows.append(row)
    fields=['source','output','status','input_points','sampled_points','centers_in_bbox','crs','note']
    write_csv(run/'tile_manifest.csv',rows,fields)
    write_csv(run/'classification_counts.csv',[{'class':k,'points':v} for k,v in sorted(totals.items())],['class','points'])
    write_csv(run/'centers_outside_tile_bounds.csv',[{'x':x,'y':y} for x,y in centers[~bounds_hits]],['x','y'])
    import shutil
    shutil.copyfile(a.centers,run/'sample_centers.csv')
    status=Counter(r['status'] for r in rows)
    complete=bool(files and totals and not status['ERROR'] and not scan_errors and not unsupported)
    summary=dict(source=str(source), radius_m=a.radius, sampling='2D union of circles, all Z and all classes, no thinning', expected_horizontal_crs='NAD83(CSRS) / UTM zone '+a.zone+'; no coordinate transformation', source_center_counts=source_counts, unique_xy=len(centers), centers_outside_all_candidate_tile_bounds=int((~bounds_hits).sum()), coverage_note='Bounding-box hits are not proof of point coverage', file_inventory=dict(inventory), status_counts=dict(status), total_sampled_points=sum(totals.values()), classification_counts=dict(totals), scan_errors=scan_errors, unsupported_pointcloud_candidates=unsupported, complete=complete)
    (run/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    log.info('DONE: %s; total %s points; complete=%s',dict(status),f'{sum(totals.values()):,}',complete)
    logging.shutdown()
    archive=run.with_suffix('.zip')
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_STORED,allowZip64=True) as z:
        for f in sorted(run.rglob('*')):
            if f.is_file(): z.write(f,f.relative_to(run))
    print(f'UPLOAD THIS ZIP: {archive}',flush=True)
    if not complete: print('WARNING: incomplete extraction; review summary.json and run.log before relying on the samples.',flush=True)
    return 0 if complete else 2

if __name__=='__main__':
    sys.exit(main())
