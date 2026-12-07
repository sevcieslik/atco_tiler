"""ATCO DX network rebuild. Local run, no writes to source drives."""
import argparse, collections, hashlib, json, os, re, shutil, subprocess, sys, zipfile
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd, geopandas as g, shapely as sh, ezdxf
from shapely.geometry import LineString
from pyproj import CRS
from coverage_inputs import stage_circuit_map
from dxf_layers import resolve as resolve_wire_layer, inventory as dxf_inventory
HERE=Path(__file__).resolve().parent
ENG=HERE/'engine'

def run(script, args, root):
    print('\n=== '+script+' ===',flush=True)
    subprocess.run([sys.executable,str(ENG/script),*map(str,args)],env={**os.environ,'ATCO_RUN':str(root)},check=True)

def digest(p):
    with open(p,'rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def coverage_dir(p,root,cluster=None):
    if p.is_file() and p.suffix.lower()=='.csv':
        return stage_circuit_map(p,cluster,root)
    if p.is_file():
        dest=root/'coverage_input';dest.mkdir()
        with zipfile.ZipFile(p) as z:
            for m in z.infolist():
                if not (dest/m.filename).resolve().is_relative_to(dest.resolve()):raise ValueError('Unsafe ZIP member')
            z.extractall(dest)
        p=dest
    folders={x.parent for x in p.rglob('*_Lines.shp') if (x.parent/(x.name[:-10]+'_Polygon.shp')).exists()}
    if len(folders)!=1:raise ValueError(f'Expected one Product 05 folder with matching _Lines.shp and _Polygon.shp; found {folders}')
    return folders.pop()

def prepare(cfg, root):
    p=Path(cfg['coverage']); cs=cfg['circuits']; tags=cfg['tags']; old=[]; centers=[]; wires=[]; crs=None
    for c,t in zip(cs,tags):
        a=g.read_file(p/f'{c}_Lines.shp'); b=g.read_file(p/f'{c}_Polygon.shp')
        if a.crs is None or b.crs!=a.crs or (crs is not None and a.crs!=crs):raise ValueError('Missing or inconsistent Product 05 CRS')
        crs=a.crs; a.geometry=sh.force_2d(a.geometry.array);a['source_fid']=np.arange(len(a));a['circuit']=c;old.append(a)
        if b.empty or not b.geometry.is_valid.all():raise ValueError(f'Invalid coverage polygon: {c}')
        q=pd.read_csv(p/f'{c}_Structure_Locations.csv',header=None,names=['x','y','z']);
        if not np.isfinite(q.to_numpy(dtype=float)).all():raise ValueError(f'Invalid structure CSV: {c}')
        centers.extend(dict(source='STRUCTURE',id=f'{t}-{i+1}',x=x,y=y,z=z) for i,(x,y,z) in enumerate(q.to_numpy()))
    c=CRS(crs); zone=c.utm_zone
    if not zone or not zone.endswith('N') or not c.is_projected or any(abs(ax.unit_conversion_factor-1)>1e-8 for ax in c.axis_info[:2]):raise ValueError('Expected metric northern UTM coverage CRS')
    cfg['zone']=zone;cfg['crs']=c.to_string()
    doc=ezdxf.readfile(cfg['dxf']); ends=[]
    (root/'dxf_layers.json').write_text(json.dumps(dxf_inventory(doc),indent=2),encoding='utf-8')
    cfg['wire_layer'], _ = resolve_wire_layer(doc,cfg['wire_layer'])
    print(f'DXF wire layer: {cfg["wire_layer"]}',flush=True)
    for e in doc.modelspace():
        if e.dxf.layer.casefold()!=cfg['wire_layer'].casefold():continue
        if e.dxftype()=='LWPOLYLINE':v=np.array([tuple(x) for x in e.vertices_in_wcs()])
        elif e.dxftype()=='POLYLINE':v=np.array([tuple(x) for x in e.points_in_wcs()])
        elif e.dxftype()=='LINE':v=np.array([tuple(e.dxf.start),tuple(e.dxf.end)])
        else:raise ValueError(f'Unsupported wire entity {e.dxftype()} {e.dxf.handle}')
        if len(v)<2 or not np.isfinite(v).all() or np.ptp(v[:,:2],axis=0).max()==0:raise ValueError(f'Invalid wire {e.dxf.handle}')
        wires.append(dict(handle=e.dxf.handle,wire_id=len(wires)+1,geometry=LineString(v)))
        ends.extend(dict(source='WIRE',id=f'{e.dxf.handle}:{k}',x=x,y=y,z=z) for k,(x,y,z) in zip('AB',v[[0,-1]]))
    if not wires:raise ValueError('No wires on configured DX layer')
    for xyz in [ends,centers]:
        if not xyz:raise ValueError('Empty sampling coordinates')
    f=root/'ATCO_C7_repair'/'C7_rebuilt_QA.gpkg'; f.parent.mkdir()
    g.GeoDataFrame(wires,crs=crs).to_file(f,layer='09_wires_3d',driver='GPKG',index=False)
    g.GeoDataFrame(pd.concat(old,ignore_index=True),crs=crs).to_file(f,layer='07_original_centrelines',driver='GPKG',index=False)
    pd.DataFrame(ends+centers).to_csv(root/'sample_centers.csv',index=False,float_format='%.6f')
    print(f'Prepared {len(wires)} wires, {len(centers)} source structures; {zone}',flush=True)

def c7_verified(cfg,root):
    # Reviewed project fixture is private; use the exact local checkpoint for its replay.
    return False

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--cluster',default='7');p.add_argument('--dxf',required=True,type=Path);p.add_argument('--coverage',required=True,type=Path,help='Product 05 folder, ZIP or circuit mapping CSV');p.add_argument('--lidar',type=Path);p.add_argument('--out',type=Path,default=HERE/'results');p.add_argument('--features',type=Path,help='Replay existing FEATURE_XYZ.zip');p.add_argument('--targeted',type=Path,help='Replay matching targeted XYZ.zip');p.add_argument('--sample-zip',type=Path,help='Reuse existing full sampler ZIP');p.add_argument('--wire-layer',default='auto');p.add_argument('--year',default='2026');a=p.parse_args()
    if not a.dxf.is_file() or not a.coverage.exists():p.error('DXF and Product 05 are required')
    if a.targeted and not a.features:p.error('--targeted requires --features')
    if not re.fullmatch(r'[A-Za-z0-9_-]+',a.cluster) or not re.fullmatch(r'20[0-9]{2}',a.year):p.error('Invalid cluster or year')
    if a.features and not (a.targeted or a.sample_zip):p.error('--features requires --targeted or --sample-zip')
    out=a.out.resolve();
    if out.drive.upper()=='W:':p.error('Outputs must be local, not W:')
    for source in (a.coverage,a.lidar):
        if source and source.is_dir() and out.is_relative_to(source.resolve()):p.error('Output must be outside input directories')
    root=out/f'Cluster_{a.cluster}_{datetime.now():%Y%m%d_%H%M%S_%f}';root.mkdir(parents=True);print('Run:',root,flush=True)
    try:
        cov=coverage_dir(a.coverage.resolve(),root,a.cluster);cs=sorted(x.name[:-10] for x in cov.glob('*_Lines.shp') if (cov/(x.name[:-10]+'_Polygon.shp')).exists() and (cov/(x.name[:-10]+'_Structure_Locations.csv')).exists())
        if not cs:raise ValueError('No DX circuit triplets found')
        # Never silently omit incomplete line inputs.
        if len(cs)!=len(list(cov.glob('*_Lines.shp'))):raise ValueError('At least one _Lines.shp has no matching polygon or structure CSV')
        tags=[f'C{i+1:03}' for i in range(len(cs))]
        cfg=dict(dxf=str(a.dxf.resolve()),coverage=str(cov),circuits=cs,tags=tags,wire_layer=a.wire_layer,year=a.year,cluster=a.cluster,c7_overrides=False)
        prepare(cfg,root)
        for d in ('C7_v02','C7_v03','C7_v04'): (root/d).mkdir()
        sample=a.sample_zip.resolve() if a.sample_zip else None
        if not a.features:
            if not sample:
                if a.lidar is None: raise ValueError('Provide --lidar or a matching --sample-zip/--features cache')
                lidar=a.lidar
                sample_dir=root/'samples';run('sampler.py',['--source',lidar,'--centers',root/'sample_centers.csv','--out',sample_dir,'--zone',cfg['zone']],root);sample=next(sample_dir.glob('*.zip'))
            # extraction tool writes alongside source: copy supplied sample to local run first
            local=root/'sample.zip';shutil.copyfile(sample,local);sample=local
            with zipfile.ZipFile(sample) as z:
                if not json.loads(z.read('summary.json')).get('complete'):raise ValueError('Incomplete sample; see sampler manifest')
                previous=pd.read_csv(z.open('sample_centers.csv')); current=pd.read_csv(root/'sample_centers.csv')
                pa=np.unique(previous[['x','y']].to_numpy(),axis=0); ca=np.unique(current[['x','y']].to_numpy(),axis=0)
                if pa.shape!=ca.shape or not np.allclose(pa,ca,rtol=0,atol=1e-7):raise ValueError('Sampler ZIP belongs to different sampling centers')
            run('extract_xyz.py',[sample,root/'features.zip'],root)
            if not (root/'features.zip').is_file():raise FileNotFoundError(f'Feature extractor did not create {root / "features.zip"}')
        else:shutil.copyfile(a.features,root/'features.zip')
        cfg['c7_overrides']=c7_verified(cfg,root)
        print('C7 reviewed exceptions enabled:',cfg['c7_overrides'],flush=True)
        (root/'run_config.json').write_text(json.dumps(cfg,indent=2))
        run('stage02.py',[],root)
        if cfg['c7_overrides']:
            groups=g.read_file(root/'C7_v02/C7_LiDAR_Rebuilt.gpkg',layer='05_unmatched_endpoint_groups').sort_values('candidate_id')
            sig=hashlib.sha256(np.round(np.column_stack([groups.geometry.x,groups.geometry.y,groups.geometry.z]),6).astype('<f8').tobytes()).hexdigest()
            if sig!=json.loads((HERE/'c7_fingerprints.json').read_text())['candidate_groups']:
                raise ValueError('C7 candidate numbering changed; reviewed mappings cannot safely be applied')
        run('stage03.py',[],root)
        if a.targeted:
            with zipfile.ZipFile(a.targeted) as z:
                old=pd.read_csv(z.open('remaining_locations.csv'));new=pd.read_csv(root/'C7_v03'/'remaining_locations.csv');
                if list(old.candidate_id)!=list(new.candidate_id) or not np.allclose(old[['x','y','z']],new[['x','y','z']],rtol=0,atol=1e-6):raise ValueError('Targeted XYZ does not match current remaining locations')
            shutil.copyfile(a.targeted,root/'ATCO_C7_Targeted_QA_XYZ.zip')
        else:
            if not sample:raise ValueError('Need --sample-zip or matching --targeted for targeted extraction')
            run('targeted_extract.py',[sample,root/'C7_v03'],root);(root/'C7_v03'/'ATCO_C7_Targeted_QA_XYZ.zip').replace(root/'ATCO_C7_Targeted_QA_XYZ.zip')
        run('stage04.py',[],root);run('export.py',[],root)
        (root/'SUCCESS.txt').write_text('Operator QA only. Review unresolved and inferred records. No source files changed.\n')
        print('DONE:',root/'Operator_QA.zip',flush=True)
    except Exception as e:
        (root/'FAILED.txt').write_text(repr(e));raise
if __name__=='__main__':main()
