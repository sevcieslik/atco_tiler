from pathlib import Path
import ezdxf, geopandas as g, pandas as pd, numpy as np, shapely as sh, sys, shapefile
from shapely.geometry import LineString
from shapely.strtree import STRtree
from collections import Counter
base=Path(sys.argv[1]); root=Path(sys.argv[2]); out=Path(sys.argv[3]); out.mkdir(exist_ok=True,parents=True)
summary=[]; allrows=[]
for k in map(int,sys.argv[4:]):
 folder=root/f'{k:02}_Operator_QA'; p=next(folder.glob('*.gpkg')); w=g.read_file(p,layer='03_wires_all'); s=g.read_file(p,layer='01_centrelines_working'); doc=ezdxf.readfile(next(base.glob(f'Cluster-{k}_*.dxf'))); ents=[e for e in doc.modelspace() if e.dxftype() in ('LWPOLYLINE','POLYLINE','LINE') and (e.dxf.layer.lower().replace('_',' ') in ('distrubution wires','distrubution wire','distrubution line'))]; print(k,Counter(e.dxf.layer for e in ents),flush=True)
 src={e.dxf.handle:np.asarray(list(e.vertices_in_wcs()) if e.dxftype()=='LWPOLYLINE' else list(e.points_in_wcs()) if e.dxftype()=='POLYLINE' else [e.dxf.start,e.dxf.end]) for e in ents}; wm=w.set_index('handle'); exported={}
 for f in folder.rglob('*.shp'):
  if '_Wires_' not in f.name and 'Unresolved_Wires' not in f.name and 'Service_Connections' not in f.name:continue
  for r in shapefile.Reader(str(f)).iterShapeRecords():
   d=r.record.as_dict(); exported.setdefault(d['CAD_Handle'],[]).append((f.parent.name,f.name,np.column_stack([r.shape.points,r.shape.z])))
 rows=[]; changed=0; shp_changed=0
 for h,a in src.items():
  r=wm.loc[h] if h in wm.index else None; exp=exported.get(h,[]); match=r is not None and np.array_equal(a,np.asarray(r.geometry.coords)); changed+=r is not None and not match
  cnt=np.maximum(1,np.ceil(np.linalg.norm(np.diff(a,axis=0),axis=1)).astype(int)); ix=np.r_[0,np.cumsum(cnt)]; shp_match=len(exp)==1 and len(exp[0][2])==ix[-1]+1 and np.array_equal(exp[0][2][ix],a); shp_changed+=len(exp)==1 and not shp_match
  main=any(x[0]!='QA' for x in exp); status=r.qa_status if r is not None else 'NOT_IMPORTED'; circuit=r.circuit if r is not None else ''; 
  if not main or not match or not shp_match:
   geom=LineString(a); rows.append(dict(cluster=k,handle=h,wire_id=int(r.wire_id) if r is not None else -1,circuit=circuit,status=status,export_file=';'.join(x[1] for x in exp),in_mainline=main,xyz_match=match,shp_xyz_match=shp_match,length_xy_m=geom.length,length_3d_m=float(np.linalg.norm(np.diff(a,axis=0),axis=1).sum()),candidate_a=r.candidate_a if r is not None else '',candidate_b=r.candidate_b if r is not None else '',node_a=r.node_a if r is not None else '',node_b=r.node_b if r is not None else '',geometry=geom))
 df=g.GeoDataFrame(rows,geometry='geometry',crs=w.crs); df.to_file(out/f'C{k}_DXF_not_in_mainline.gpkg',layer='dxf_reconciliation',index=False)
 allrows.extend(df.drop(columns='geometry').to_dict('records'))
 summary.append(dict(cluster=k,dxf_count=len(src),gpkg_count=len(w),missing_gpkg=len(set(src)-set(wm.index)),extra_gpkg=len(set(wm.index)-set(src)),xyz_changed=changed,missing_all_shp=len(set(src)-set(exported)),extra_shp=len(set(exported)-set(src)),duplicate_shp=sum(len(x)>1 for x in exported.values()),shp_xyz_changed=shp_changed,mainline=sum(any(x[0]!='QA' for x in exp) for exp in exported.values()),qa_only=sum(all(x[0]=='QA' for x in exp) for exp in exported.values())))
 print(summary[-1],flush=True); pd.DataFrame(summary).to_csv(out/'source_reconciliation.csv',index=False);pd.DataFrame(allrows).to_csv(out/'non_mainline_wires.csv',index=False)
