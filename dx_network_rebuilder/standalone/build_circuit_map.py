"""Resolve explicit A02 DX register against published circuit Product 05 folders."""
import argparse, csv, re, sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUFFIXES = ('_Lines.shp','_Lines.shx','_Lines.dbf','_Lines.prj','_Polygon.shp','_Polygon.shx','_Polygon.dbf','_Polygon.prj','_Structure_Locations.csv')

def norm(s):
    return re.sub(r'[\s_]+','_',s.strip()).casefold()

def read_csv(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f); return list(r.fieldnames or []),list(r)

def write_csv(p,fields,rows):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)

def resolve(entry, folders):
    key=norm(entry['circuit_folder']); matches=folders.get(key,[])
    if len(matches)!=1: raise ValueError(f'Expected one circuit folder, found {len(matches)}: {matches}')
    product=matches[0]/'05_minimum_coverage_polygon'
    versions=sorted([(int(m.group(1)),p) for p in product.iterdir() if p.is_dir() and (m:=re.fullmatch(r'v(\d+)',p.name,re.I))],key=lambda t:t[0])
    preferred=entry.get('preferred_version','').strip()
    if preferred: versions=[v for v in versions if v[1].name.casefold()==preferred.casefold()]
    if not versions: raise ValueError(f'No matching version in {product} (preferred={preferred or "latest"})')
    n=versions[-1][0]; choices=[p for i,p in versions if i==n]
    if len(choices)!=1: raise ValueError(f'Ambiguous version: {choices}')
    version=choices[0]
    lines=sorted(version.rglob('*_Lines.shp'))
    if len(lines)!=1: raise ValueError(f'Expected exactly one _Lines.shp in {version}; found {len(lines)}')
    line=lines[0]; stem=line.name[:-10]
    if norm(stem)!=norm(entry['circuit']): raise ValueError(f'Circuit name mismatch: {stem!r} vs {entry["circuit"]!r}')
    missing=[s for s in SUFFIXES if not (line.parent/(stem+s)).is_file()]
    if missing: raise ValueError(f'Incomplete {version}: {", ".join(missing)}')
    return version,stem

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest',type=Path,default=HERE/'batch_manifest.csv')
    p.add_argument('--register',type=Path,required=True)
    p.add_argument('--root',type=Path,required=True)
    a=p.parse_args(); manifest=a.manifest.resolve(); fields,rows=read_csv(manifest)
    if not {'cluster','dxf','coverage'}.issubset(fields) or not rows: p.error('Invalid batch manifest')
    _,entries=read_csv(a.register); bycluster={}
    for e in entries: bycluster.setdefault(e['cluster'].strip(),[]).append(e)
    clusters=[r['cluster'].strip() for r in rows]
    if len(set(clusters))!=len(clusters): p.error('Duplicate cluster in batch manifest')
    if any(c not in bycluster for c in clusters): p.error('Manifest includes cluster without DX in A02')
    folders={}
    for folder in a.root.iterdir():
        if folder.is_dir(): folders.setdefault(norm(folder.name),[]).append(folder)
    dest=manifest.parent/('Product05_mapping_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));dest.mkdir()
    results=[]; mapping=[]; errors=[]
    for c in clusters:
        for e in bycluster[c]:
            record=dict(cluster=c,circuit=e['circuit'],version='',coverage_path='',status='',detail='')
            try:
                version,stem=resolve(e,folders)
                record.update(version=version.name,coverage_path=str(version.resolve()),status='READY',detail=f'File stem: {stem}')
                mapping.append(dict(cluster=c,coverage_path=str(version.resolve())))
            except (ValueError,OSError) as exc:
                record.update(status='BLOCKED',detail=str(exc));errors.append(record)
            results.append(record); print(f'{c} | {e["circuit"]} | {record["status"]} | {record["version"] or record["detail"]}',flush=True)
    write_csv(dest/'product05_check.csv',['cluster','circuit','version','coverage_path','status','detail'],results)
    if errors:
        print(f'BLOCKED: {len(errors)} circuit(s). No runnable manifest written. See {dest / "product05_check.csv"}',flush=True);return 1
    mapfile=dest/'circuit_coverage_map.csv';write_csv(mapfile,['cluster','coverage_path'],mapping)
    # Preserve corrected paths and original order; normalize relative paths against old manifest location.
    for r in rows:
        r['coverage']=str(mapfile.resolve())
        for key in ('dxf','lidar','sample_zip'):
            if r.get(key,'').strip():
                path=Path(r[key]);r[key]=str(path if path.is_absolute() else (manifest.parent/path).resolve())
    output=dest/'batch_manifest_circuits.csv';write_csv(output,fields,rows)
    print(f'READY: {len(mapping)} DX circuits, {len(rows)} clusters. Review selected versions: {dest / "product05_check.csv"}')
    print(f'Run after review:\n.\\RUN_BATCH.bat "{output}" "D:\\ATCO"',flush=True);return 0

if __name__=='__main__':sys.exit(main())
