from pathlib import Path
import geopandas as g, pandas as pd, numpy as np, shapely as sh, shapefile, json, collections, sys
from shapely.strtree import STRtree
from pyproj import CRS
ROOT=Path(sys.argv[1]); OUT=Path(sys.argv[2]); OUT.mkdir(exist_ok=True,parents=True)
clusters=[]; circuits=[]; gaps=[]; statuses=[]; hits=[]; location=[]; issues=[]; unresolved=[]
A=['ASSIGNED','ASSIGNED_INFERRED']
def coords(x):return np.asarray(x.coords)
def near(line,ar,tr,dist):
 idx=tr.query(line,predicate='dwithin',distance=dist) if len(ar) else []
 return line.intersection(sh.union_all(sh.buffer(ar[idx],dist))) if len(idx) else sh.GeometryCollection()
def lineparts(geom):
 for x in sh.get_parts(geom):
  if x.geom_type=='LineString' and x.length>1e-7:yield x
  elif x.geom_type in ('MultiLineString','GeometryCollection'):yield from lineparts(x)
for folder in sorted(ROOT.glob('*_Operator_QA')):
 k=int(folder.name.split('_')[0]); print('C',k,flush=True); p=next(folder.glob('*.gpkg')); read=lambda x:g.read_file(p,layer=x)
 s,n,w,old,b,loc=map(read,['01_centrelines_working','02_structures_working','03_wires_all','09_original_centrelines','11_buildings','08_location_QA']); assigned=w.qa_status.isin(A); service=w.qa_status.eq('SERVICE_CONNECTION'); qa=w[~assigned & ~service]; sm=s.set_index('span_id'); nm=n.set_index('struct_id'); wm=w.set_index('wire_id'); mapping=pd.read_csv(folder/'span_uid_mapping.csv').set_index('internal_span_id'); reverse=mapping.reset_index().set_index('export_span_uid'); summary=json.loads((folder/'summary.json').read_text()); crs=s.crs
 err=collections.Counter(); maxspacing=0.; exportcounts=collections.Counter(); sourceverts=0; outputverts=0; gapgeo=[]
 def ck(name,ok,ref=''):
  if not ok:err[name]+=1;issues.append(dict(cluster=k,check=name,reference=str(ref)))
 ck('unique_gpkg_ids',s.span_id.is_unique and n.struct_id.is_unique and w.handle.is_unique and w.wire_id.is_unique)
 ck('summary_wire_counts',w.qa_status.value_counts().to_dict()==summary['wires']); ck('mapping_unique',mapping.export_span_uid.is_unique and set(mapping.index)==set(s.span_id)); ck('gpkg_valid',s.is_valid.all() and w.is_valid.all() and n.is_valid.all())
 counts=w[assigned].span_id.value_counts(); ck('gpkg_every_span_has_wire',set(counts.index)==set(s.span_id));
 for r in s.itertuples():
  ck('gpkg_wire_count',counts.get(r.span_id,0)==r.wire_n,r.span_id);ck('gpkg_endpoints',np.array_equal(coords(r.geometry)[0],coords(nm.loc[r.node_a].geometry)[0,:2]) and np.array_equal(coords(r.geometry)[-1],coords(nm.loc[r.node_b].geometry)[0,:2]),r.span_id)
 for r in w[assigned].itertuples():
  q=sm.loc[r.span_id];ck('gpkg_wire_span_nodes',r.circuit==q.circuit and {r.node_a,r.node_b}=={q.node_a,q.node_b},r.wire_id)
 bt=STRtree(b.geometry.to_numpy()); ends=np.array([[coords(x)[0,:2],coords(x)[-1,:2]] for x in w.geometry]).reshape(-1,2); ii,jj=bt.query(sh.points(ends),predicate='within'); actual=set(ii//2); expected=set(np.flatnonzero(service)); ck('building_rule',actual==expected)
 for i in sorted(actual|expected):
  r=w.iloc[i];hits.append(dict(cluster=k,wire_id=r.wire_id,handle=r.handle,circuit=r.circuit,status=r.qa_status,inside=i in actual,classified=i in expected))
 loc=loc.drop(columns='geometry');loc.insert(0,'cluster',k);location.append(loc)
 for (c,st),num in w.groupby(['circuit','qa_status'],dropna=False).size().items():statuses.append(dict(cluster=k,circuit=c,status=st,count=num))
 manifest=pd.read_csv(folder/'export_manifest.csv'); export_ids=[]
 for m in manifest.itertuples():
  path=folder/(m.layer.replace('\\','/')+'.shp'); f=shapefile.Reader(str(path)); ck('manifest_count',len(f)==m.feature_count,path.name); ck('shp_crs',CRS.from_wkt(path.with_suffix('.prj').read_text()).equals(CRS(crs),ignore_axis_order=True),path.name)
  name=path.name; typ='structures' if '_Structures_' in name else 'centrelines' if '_Centerline_' in name else 'wires' if '_Wires_' in name else 'qa'; exportcounts[typ]+=len(f)
  if typ=='structures':
   ck('height_dbf_precision',all(next(x for x in f.fields if x[0]==field)[3]==2 for field in ['Base_Elev','Top_Elev','Height']),name); nodes={}
   for r in f.iterShapeRecords():
    d=r.record.as_dict(); q=nm.loc[d['Source_ID']]; v=np.array([*r.shape.points[0],r.shape.z[0]]);ck('structure_xyz',np.array_equal(v,coords(q.geometry)[0]),d['Source_ID']);ck('height_values',all(abs(d[x]-q[y])<=.005000001 for x,y in [('Base_Elev','base_z'),('Top_Elev','top_z'),('Height','height_m')]),d['Source_ID']);ck('unique_structure_uid',d['UID'] not in nodes,d['UID']);nodes[d['UID']]=v
   continue
  if typ=='centrelines':
   ns=next(path.parent.glob('*_Structures_*.shp')); nf=shapefile.Reader(str(ns));localnodes={r.record['UID']:np.array(r.shape.points[0]) for r in nf.iterShapeRecords()}; seen=set()
   for r in f.iterShapeRecords():
    d=r.record.as_dict();uid=d['Span_UID']; q=reverse.loc[uid]; base=sm.loc[q.internal_span_id]; v=np.asarray(r.shape.points); ck('export_span_uid',uid==d['UID']==f"{d['Circuit']}_{d['From_UID']}_{d['To_UID']}" and uid not in seen,uid);seen.add(uid);ck('export_span_geometry',np.array_equal(v,coords(base.geometry)),uid);ck('export_span_endpoint',np.array_equal(v[0],localnodes.get(d['From_UID'])) and np.array_equal(v[-1],localnodes.get(d['To_UID'])),uid);ck('export_span_count',d['Wire_Count']==base.wire_n,uid)
   continue
  for r in f.iterShapeRecords():
   d=r.record.as_dict(); wid=d['Wire_ID']; q=wm.loc[wid]; export_ids.append(wid); v=np.column_stack([r.shape.points,r.shape.z]); orig=coords(q.geometry); sourceverts+=len(orig);outputverts+=len(v); step=np.linalg.norm(np.diff(v,axis=0),axis=1); maxspacing=max(maxspacing,float(step.max(initial=0)));ck('wire_spacing',step.max(initial=0)<=1+1e-8,wid)
   count=np.maximum(1,np.ceil(np.linalg.norm(np.diff(orig,axis=0),axis=1)).astype(int)); positions=np.r_[0,np.cumsum(count)]; ck('original_vertices',len(v)==positions[-1]+1 and np.array_equal(v[positions],orig),wid)
   expecteduid=mapping.loc[q.span_id,'export_span_uid'] if q.qa_status in A else '';ck('wire_span_uid',d['Span_UID']==expecteduid and d['QA_Status']==q.qa_status and d['CAD_Handle']==q.handle,wid)
 ck('all_wires_exported_once',len(export_ids)==len(w) and set(export_ids)==set(w.wire_id))
 allcad=sh.force_2d(w.geometry.array); alltree=STRtree(allcad)
 for c in sorted(s.circuit.unique()):
  sc=s[s.circuit==c]; wc=w[w.circuit==c]; ac=wc[wc.qa_status.isin(A)]; qc=wc[~wc.qa_status.isin(A+['SERVICE_CONNECTION'])]; svc=wc[wc.qa_status=='SERVICE_CONNECTION']; ar=sc.geometry.to_numpy(); tree=STRtree(ar); ii,jj=tree.query(ar,predicate='intersects'); overlaps=sum(ar[i].intersection(ar[j]).length>.02 for i,j in zip(ii,jj) if i<j);ck('span_overlap',overlaps==0,c)
  orig=sh.union_all(old[old.circuit==c].geometry.array); diff=orig.difference(sh.union_all(ar).buffer(5)); group=collections.Counter(); cadsets=[('ASSIGNED_DXF_20M',ac),('UNRESOLVED_DXF_20M',qc),('SERVICE_DXF_20M',svc),('OTHER_OR_UNATTRIBUTED_DXF_20M',w[w.circuit!=c])]; refs=[(label,sh.force_2d(df.geometry.array)) for label,df in cadsets]; refs=[(label,a,STRtree(a)) for label,a in refs]; gi=0
  for line in lineparts(diff):
   if line.length<.05:continue
   gi+=1; rest=line
   for label,a,tr in refs:
    ids=tr.query(rest,predicate="dwithin",distance=20) if len(a) else []; buf=sh.union_all(sh.buffer(a[ids],20)) if len(ids) else sh.GeometryCollection(); got=rest.intersection(buf);group[label]+=got.length
    for piece in lineparts(got):gapgeo.append(dict(cluster=k,circuit=c,gap_id=f'C{k}-{c}-{gi}',category=label,length_m=piece.length,geometry=piece))
    rest=rest.difference(buf)
   group['NO_DXF_20M']+=rest.length
   for piece in lineparts(rest):gapgeo.append(dict(cluster=k,circuit=c,gap_id=f'C{k}-{c}-{gi}',category='NO_DXF_20M',length_m=piece.length,geometry=piece))
   if line.length>=100:gaps.append(dict(cluster=k,circuit=c,gap_id=f'C{k}-{c}-{gi}',length_m=line.length,no_dxf_any_m=line.length-near(line,allcad,alltree,20).length,x=line.interpolate(.5,normalized=True).x,y=line.interpolate(.5,normalized=True).y))
  parent={}
  def find(x):
   parent.setdefault(x,x)
   while parent[x]!=x:parent[x]=parent[parent[x]];x=parent[x]
   return x
  for r in sc.itertuples():parent[find(r.node_a)]=find(r.node_b)
  sizes=collections.Counter(find(x) for x in parent); nd=n[n.circuit==c]; isolated=len(set(nd.struct_id)-set(parent));
  circuits.append(dict(cluster=k,circuit=c,source_wires=len(wc),assigned=len(ac),service=len(svc),qa=len(qc),spans=len(sc),inferred_spans=int(sc.qa_status.eq('INFERRED_STRUCTURE_REVIEW').sum()),source_km=orig.length/1000,coverage_pct=100*(1-diff.length/orig.length),gap_km=diff.length/1000,**{key.lower()+'_km':group[key]/1000 for key in ['ASSIGNED_DXF_20M','UNRESOLVED_DXF_20M','SERVICE_DXF_20M','OTHER_OR_UNATTRIBUTED_DXF_20M','NO_DXF_20M']},graph_components=len(sizes),largest_component_nodes=max(sizes.values(),default=0),isolated_native_structures=isolated))
 for r in qa.itertuples():unresolved.append(dict(cluster=k,circuit=r.circuit,wire_id=r.wire_id,handle=r.handle,qa_status=r.qa_status,node_a=r.node_a,node_b=r.node_b,candidate_a=r.candidate_a,candidate_b=r.candidate_b,length_xy_m=r.geometry.length))
 clusters.append(dict(cluster=k,wires=len(w),assigned=int(assigned.sum()),service=int(service.sum()),qa=len(qa),spans=len(s),structures_unique=len(n),structures_exported=exportcounts['structures'],inferred_used=summary['inferred_nodes_used'],max_spacing_m=maxspacing,original_vertices=sourceverts,export_vertices=outputverts,failed_checks=sum(err.values()),building_hits=len(actual),building_mismatches=len(actual^expected),crs=str(crs)))
 if gapgeo:g.GeoDataFrame(gapgeo,crs=crs).to_file(OUT/f'C{k}_gap_classification.gpkg',layer='alignment_gap_segments',driver='GPKG',index=False)
 print(clusters[-1],flush=True)
 for name,data in [('cluster_qa',clusters),('circuit_qa',circuits),('gap_priority_100m',gaps),('wire_status_counts',statuses),('building_audit',hits),('check_failures',issues),('unresolved_wires',unresolved)]:pd.DataFrame(data).to_csv(OUT/(name+'.csv'),index=False)
 pd.concat(location,ignore_index=True).to_csv(OUT/'location_qa.csv',index=False)
