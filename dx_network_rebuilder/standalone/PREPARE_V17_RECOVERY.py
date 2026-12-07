"""Read-only evidence collector for v1.7 recovery. No LAZ reads, no changes to original runs."""
from pathlib import Path
from datetime import datetime
import argparse, json, zipfile, tempfile, hashlib
import pandas as pd, numpy as np, geopandas as g
from scipy.spatial import cKDTree

RUNS=[]

def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def collect(run,out):
    gp=run/'C7_v04/C7_QA_v04.gpkg'; feat=run/'features.zip'; tar=run/'ATCO_C7_Targeted_QA_XYZ.zip'
    for p in (gp,feat,tar):
        if not p.is_file():raise FileNotFoundError(p)
    cfg=json.loads((run/'run_config.json').read_text()); out.mkdir()
    w=g.read_file(gp,layer='03_wires_all'); u=w[~w.qa_status.isin(['ASSIGNED','ASSIGNED_INFERRED','SERVICE_CONNECTION'])].copy()
    u.to_file(out/'unresolved.gpkg',layer='unresolved_wires',index=False)
    q=g.read_file(gp,layer='08_location_QA'); ids=set(u.candidate_a)|set(u.candidate_b); q=q[q.candidate_id.isin(ids)]
    n=g.read_file(gp,layer='02_structures_working');
    # Include every original endpoint and any intermediate surveyed top, not just stage03 candidate medians.
    ep=np.asarray([[x.coords[0],x.coords[-1]] for x in u.geometry]).reshape(-1,3)
    with zipfile.ZipFile(feat) as z:
        for c in (113,121):
            name=f'class_{c}.csv'; data=z.read(name); (out/name).write_bytes(data)
        tops=pd.read_csv(out/'class_121.csv'); extra=[]
        for value in u.intermediate.fillna(''):
            for k in str(value).split(','):
                if k.startswith('N') and k[1:].isdigit() and 0<int(k[1:])<=len(tops):extra.append(tops.iloc[int(k[1:])-1][['x','y','z']].to_numpy(dtype=float))
        xy=np.vstack([ep[:,:2],np.asarray(extra)[:,:2] if extra else np.empty((0,2)),np.asarray([[v.x,v.y] for v in q.geometry]).reshape(-1,2)])
        tree=cKDTree(np.unique(xy,axis=0)); radius=8.; counts={}
        for c in (101,99,93):
            name=f'class_{c}.csv'; total=0; first=True; offset=0
            with z.open(name) as f:
                for chunk in pd.read_csv(f,chunksize=250000):
                    chunk.insert(0,'source_row_1based',np.arange(offset+1,offset+len(chunk)+1));offset+=len(chunk)
                    dist,_=tree.query(chunk[['x','y']].to_numpy(),distance_upper_bound=radius); sel=chunk[np.isfinite(dist)];total+=len(sel)
                    sel.to_csv(out/name,mode='w' if first else 'a',header=first,index=False);first=False
            counts[name]=total
    # Retain all targeted classes in the existing QA extraction for the unresolved groups.
    total=0; first=True
    with zipfile.ZipFile(tar) as z,z.open('points.csv') as f:
        for chunk in pd.read_csv(f,chunksize=250000):
            sel=chunk[chunk.nearest_candidate.isin(ids)].copy();total+=len(sel)
            sel.to_csv(out/'targeted_points.csv',mode='w' if first else 'a',header=first,index=False);first=False
    # Scope polygons: only local copies, never network source paths.
    coverage=Path(cfg['coverage']).resolve(); root=run.resolve()
    if not coverage.is_relative_to(root):raise ValueError(f'Coverage outside run folder: {coverage}; refusing external read')
    frames=[]
    for c in cfg['circuits']:
        a=g.read_file(coverage/f'{c}_Polygon.shp');a=g.GeoDataFrame({'circuit':[c]*len(a)},geometry=a.geometry,crs=a.crs);frames.append(a)
    if frames:
        g.GeoDataFrame(pd.concat(frames,ignore_index=True),crs=frames[0].crs).to_file(out/'scope.gpkg',layer='circuit_scope',index=False)
    if len(q):q.to_file(out/'unresolved.gpkg',layer='location_QA',index=False)
    meta={'run':run.name,'cluster':cfg['cluster'],'circuits':cfg['circuits'],'unresolved_wires':len(u),'targeted_points':total,'filtered_features':counts,'feature_radius_xy_m':radius,'base_top_full_tables':True,'baseline_sha256':sha(gp),'note':'Evidence only. Feature rows filtered from existing cache, not newly sampled. Absence at cache boundaries is not proof of absence in original LiDAR.'}
    (out/'manifest.json').write_text(json.dumps(meta,indent=2));print(json.dumps(meta),flush=True)
    return meta

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',default=r'D:\ATCO');p.add_argument('--run',action='append',required=True,help='Completed run folder name; repeat for multiple runs');args=p.parse_args();root=Path(args.root).resolve()
    ts=datetime.now().strftime('%Y%m%d_%H%M%S_%f');dest=root/f'ATCO_V17_RECOVERY_INPUT_{ts}.zip';fail=[]; metas=[]
    with tempfile.TemporaryDirectory(prefix='atco_v17_',dir=root) as tmp:
        work=Path(tmp)
        for name in args.run or RUNS:
            run=root/name
            try:metas.append(collect(run,work/name))
            except Exception as e:fail.append({'run':name,'error':repr(e)});print('FAILED:',name,repr(e),flush=True)
        (work/'batch_manifest.json').write_text(json.dumps({'complete':not fail,'runs':metas,'failures':fail},indent=2))
        with zipfile.ZipFile(dest,'x',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
            for f in work.rglob('*'):
                if f.is_file():z.write(f,f.relative_to(work))
    print('RESULT:',dest,flush=True);return int(bool(fail))
if __name__=='__main__':raise SystemExit(main())
