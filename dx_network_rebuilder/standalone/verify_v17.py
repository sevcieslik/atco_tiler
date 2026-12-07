import argparse, json, glob
from pathlib import Path
import pandas as pd, numpy as np, shapefile, geopandas as g
p=argparse.ArgumentParser();p.add_argument('results',type=Path);p.add_argument('baseline',type=Path);a=p.parse_args();results=[]
def read(folder,kind,key):
 d={}
 for f in folder.rglob(f'*_{kind}_*.shp'):
  with shapefile.Reader(str(f),encoding='utf-8') as s:
   for r in s.iterShapeRecords():
    x=r.record.as_dict(); k=(x['Circuit'],x[key]);assert k not in d;d[k]=(x,r.shape)
 return d
for x in sorted(a.results.glob('Cluster*')):
 c=x.name.split('_')[1];base=a.baseline/f'{int(c):02}_Operator_QA';out=x/'Operator_QA_v17';n=read(out,'Structures','UID');n0=read(base,'Structures','UID');s=read(out,'Centerline','Span_UID');s0=read(base,'Centerline','Span_UID');w=read(out,'Wires','CAD_Handle');w0=read(base,'Wires','CAD_Handle');
 assert set(n0)<=set(n) and set(s0)<=set(s) and set(w0)<=set(w)
 for before,after,ignore in [(n0,n,{'In_Span'}),(s0,s,{'Wire_Count'}),(w0,w,set())]:
  for k,(r,geom) in before.items():
   new,newgeom=after[k]; assert all(r[f]==new[f] for f in r if f not in ignore),(k,r,new);assert geom.points==newgeom.points and getattr(geom,'z',None)==getattr(newgeom,'z',None)
 for k,(r,geom) in w.items():
  assert (r['Circuit'],r['Span_UID']) in s
  coords=np.column_stack([geom.points,geom.z]);assert np.linalg.norm(np.diff(coords,axis=0),axis=1).max()<=1+1e-8
 for k,(r,geom) in s.items():
  assert np.array_equal(geom.points[0],n[(r['Circuit'],r['From_UID'])][1].points[0]) and np.array_equal(geom.points[-1],n[(r['Circuit'],r['To_UID'])][1].points[0])
 results.append(dict(cluster=c,old_wires=len(w0),new_wires=len(w),new_spans=len(s)-len(s0),new_structure_records=len(n)-len(n0),prior_uids_geometry_and_wire_attributes_preserved=True,max_spacing_pass=True,span_uid_pass=True))
print(json.dumps(results,indent=2));(a.results/'export_regression.json').write_text(json.dumps(results,indent=2))
