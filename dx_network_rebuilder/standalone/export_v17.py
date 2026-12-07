import os,json,collections,zipfile,csv,re,shutil
from pathlib import Path
import geopandas as g,numpy as np,shapefile
from pyproj import CRS
from shapely.geometry import LineString
R=Path(os.environ['ATCO_RUN']);cfg=json.loads((R/'run_config.json').read_text());p=R/'C7_v04/C7_QA_v04.gpkg';dest=R/os.environ.get('ATCO_EXPORT_NAME','Operator_QA');dest.mkdir();rd=lambda l:g.read_file(p,layer=l)
s,n,w=map(rd,['01_centrelines_working','02_structures_working','03_wires_all']);n=n.set_index('struct_id',drop=False);mem=collections.defaultdict(set)
for r in s.itertuples():
 for k in (r.node_a,r.node_b):mem[k].add(r.circuit)
for r in n.itertuples():
 if r.circuit in cfg['circuits']:mem[r.struct_id].add(r.circuit)
uid={c:{k:i+1 for i,k in enumerate(sorted(k for k,v in mem.items() if c in v))} for c in cfg['circuits']}; assigned=w.qa_status.isin(['ASSIGNED','ASSIGNED_INFERRED']);smap=s.set_index('span_id');counts=w[assigned].span_id.value_counts();manifest=[];wkt=CRS(s.crs).to_wkt('WKT1_ESRI')
# Preserve generated structure UIDs from original export; append new ones only.
if cfg.get('baseline_export'):
 base=Path(cfg['baseline_export']); old_uid={c:{} for c in cfg['circuits']}
 for path in base.rglob('*_Structures_*.shp'):
  with shapefile.Reader(str(path),encoding='utf-8') as reader:
   for rec in reader.iterRecords():
    row=rec.as_dict(); old_uid[row['Circuit']][row['Source_ID']]=int(row['UID'])
 for c in cfg['circuits']:
  old=old_uid[c]; assert old and set(old)<=set(uid[c]); assert len(set(old.values()))==len(old)
  extra=sorted(set(uid[c])-set(old)); mx=max(old.values()); uid[c]={**old,**{k:mx+i+1 for i,k in enumerate(extra)}}
wire_fields=[('Circuit','C',80,0),('Span_UID','C',254,0),('Wire_ID','N',10,0),('CAD_Handle','C',20,0),('From_UID','N',10,0),('To_UID','N',10,0),('QA_Status','C',48,0)]
node_fields=[('Circuit','C',80,0),('UID','N',10,0),('Base_Elev','F',18,2),('Top_Elev','F',18,2),('Height','F',18,2),('Source_ID','C',24,0),('QA_Status','C',48,0),('In_Span','L',1,0),('Shared','L',1,0)]
span_fields=[('Circuit','C',80,0),('UID','C',254,0),('Span_UID','C',254,0),('From_UID','N',10,0),('To_UID','N',10,0),('Wire_Count','N',10,0),('Length_m','F',18,6),('QA_Status','C',48,0)]
def densify(geom):
 v=np.asarray(geom.coords,dtype=float)
 out=[v[0]]
 for a,b in zip(v[:-1],v[1:]):
  steps=max(1,int(np.ceil(np.linalg.norm(b-a))))
  out.extend(a+(b-a)*(j/steps) for j in range(1,steps))
  out.append(b)
 result=np.asarray(out)
 assert np.max(np.linalg.norm(np.diff(result,axis=0),axis=1))<=1+1e-8
 return LineString(result)
span_uid={}
for r in s.itertuples():
 u=uid[r.circuit]; span_uid[r.span_id]=f'{r.circuit}_{u[r.node_a]}_{u[r.node_b]}'
assert len(set(span_uid.values()))==len(s), 'Duplicate exported Span UID'
def write(path,typ,fields,items):
 path.parent.mkdir(exist_ok=True,parents=True); expected=[]
 with shapefile.Writer(str(path),shapeType=typ,encoding='utf-8') as f:
  for field in fields:f.field(*field)
  for geom,attrs in items:
   for field,value in zip(fields,attrs):
    if field[1]=='C' and len(str(value or '').encode('utf-8'))>field[2]:raise ValueError(f'DBF field too short: {field[0]} {value}')
   v=np.asarray(geom.coords);expected.append((v,attrs))
   if typ==shapefile.POINTZ:f.pointz(*v[0],m=None)
   elif typ==shapefile.POLYLINEZ:f.linez([[list(q)+[None] for q in v]])
   else:f.line([v[:,:2].tolist()])
   f.record(*attrs)
 path.with_suffix('.prj').write_text(wkt);path.with_suffix('.cpg').write_text('UTF-8')
 with shapefile.Reader(str(path)) as f:
  assert len(f)==len(expected)
  for x,(v,attrs) in zip(f.iterShapeRecords(),expected):
   xy=np.asarray(x.shape.points);actual=np.column_stack([xy,x.shape.z]) if typ in (shapefile.POINTZ,shapefile.POLYLINEZ) else xy
   assert np.array_equal(actual,v),f'Geometry changed in {path}'
   for field,a,b in zip(fields,x.record,attrs):
    if field[1]=='F':assert abs(a-b)<=.5*10**(-field[3])+1e-9
    elif field[1]=='C':assert a==(b or '')
    else:assert a==b,(field,a,b)
 manifest.append((str(path.relative_to(dest)),len(expected)))
for r in w[assigned].itertuples():
 q=smap.loc[r.span_id];assert r.circuit==q.circuit and {r.node_a,r.node_b}=={q.node_a,q.node_b}
for r in s.itertuples():
 assert counts[r.span_id]==r.wire_n
 for v,k in zip(r.geometry.coords,[r.node_a,r.node_b]):assert np.array_equal(v,n.loc[k].geometry.coords[0][:2])
used=set(s.node_a)|set(s.node_b)
def wi(r):
 u=uid.get(r.circuit,{});return densify(r.geometry),[r.circuit,span_uid.get(r.span_id,''),int(r.wire_id),r.handle,u.get(r.node_a),u.get(r.node_b),r.qa_status]
for c in cfg['circuits']:
 name=re.sub(r'[^A-Za-z0-9_]+','_',c.title()).strip('_');folder=dest/name;suffix=f'_{cfg["year"]}_v17';u=uid[c]
 write(folder/f'{name}_Structures{suffix}',shapefile.POINTZ,node_fields,[(n.loc[k].geometry,[c,i,float(n.loc[k].base_z),float(n.loc[k].top_z),float(n.loc[k].height_m),k,n.loc[k].qa_status,k in used,len(mem[k])>1]) for k,i in u.items()])
 write(folder/f'{name}_Centerline{suffix}',shapefile.POLYLINE,span_fields,[(r.geometry,[c,span_uid[r.span_id],span_uid[r.span_id],u[r.node_a],u[r.node_b],int(r.wire_n),r.length_m,r.qa_status]) for r in s[s.circuit==c].itertuples()])
 write(folder/f'{name}_Wires{suffix}',shapefile.POLYLINEZ,wire_fields,[wi(r) for r in w[assigned & (w.circuit==c)].itertuples()])
for name,mask in [('Service_Connections',w.qa_status=='SERVICE_CONNECTION'),('Unresolved_Wires',~assigned & (w.qa_status!='SERVICE_CONNECTION'))]:write(dest/'QA'/f'C{cfg["cluster"]}_{name}',shapefile.POLYLINEZ,wire_fields,[wi(r) for r in w[mask].itertuples()])
assert sum(v for k,v in manifest if '_Wires_' in k or k.startswith(('QA/','QA\\')))==len(w)
with (dest/'export_manifest.csv').open('w',newline='') as f:
 cw=csv.writer(f);cw.writerow(['layer','feature_count']);cw.writerows(manifest)
for x in ['summary.json','location_QA.csv','unresolved_wires.csv','service_connections.csv','C7_QA_v04.gpkg']:
 shutil.copyfile(R/'C7_v04'/x,dest/x)
with (dest/'span_uid_mapping.csv').open('w',newline='',encoding='utf-8') as f:
 cw=csv.writer(f);cw.writerow(['internal_span_id','export_span_uid','circuit','from_uid','to_uid']);cw.writerows((r.span_id,span_uid[r.span_id],r.circuit,uid[r.circuit][r.node_a],uid[r.circuit][r.node_b]) for r in s.itertuples())
(dest/'README.txt').write_text('Operator QA only. v1.7 candidate SHP, baseline UID preserved: structure elevation/height attributes rounded to two decimals; Span UID uses exact Circuit field and centreline From_UID/To_UID order. Wires retain original vertices and direction, linear XYZ interpolation to <=1 m 3D spacing (also <=1 m XY). QA wire records have blank Span UID if unassigned. GPKG and diagnostic CSV remain original engine outputs with internal IDs; span_uid_mapping.csv joins old and new IDs. M=NoData; generated structure UIDs. Inferred structure top is attachment estimate. Review QA and residual gaps. CRS from Product 05; vertical datum not independently checked. No publication.\n',encoding='utf-8')
with zipfile.ZipFile(R/(dest.name+'.zip'),'w',zipfile.ZIP_DEFLATED) as z:
 for f in sorted(dest.rglob('*')):
  if f.is_file():z.write(f,f.relative_to(dest))
print(manifest,flush=True)
