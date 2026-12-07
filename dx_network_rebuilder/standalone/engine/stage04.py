from pathlib import Path
import geopandas as g,pandas as pd,numpy as np,shapely as sh,ezdxf,zipfile,collections,json
from shapely.geometry import Point,Polygon,LineString
from shapely.strtree import STRtree
import os
R=Path(os.environ['ATCO_RUN'])
cfg=json.loads((R/'run_config.json').read_text()); O=R/'C7_v04'; G=R/'C7_v03/C7_Recovery_QA.gpkg'; out=O/'C7_QA_v04.gpkg';out.unlink(missing_ok=True)
rd=lambda l:g.read_file(G,layer=l); w=rd('03_wires_all'); q=rd('05_remaining_endpoint_groups'); n=rd('02_structures'); s=rd('01_centrelines'); old=rd('07_original_centrelines'); crs=w.crs
# Exact point-in-polygon, no buffer, no extrapolation. Use closed CAD polygon outlines and face footprints.
d=ezdxf.readfile(Path(cfg['dxf'])); buildings=[]
for e in d.modelspace():
 if e.dxf.layer not in ('Dwelling','Other Buildings'):continue
 if e.dxftype()=='LWPOLYLINE':
  v=[tuple(x)[:2] for x in e.vertices_in_wcs()]
  if not e.closed and (not v or v[0]!=v[-1]):continue
 elif e.dxftype()=='3DFACE':v=[tuple(getattr(e.dxf,f'vtx{i}'))[:2] for i in range(4)]
 else:continue
 if len(set(v))<3:continue
 for geom in sh.get_parts(sh.make_valid(Polygon(v))):
  if geom.geom_type=='Polygon' and geom.area>0:buildings.append(dict(handle=e.dxf.handle,layer=e.dxf.layer,geometry=geom))
b=g.GeoDataFrame(buildings,columns=['handle','layer','geometry'],geometry='geometry',crs=crs);tr=STRtree(b.geometry.to_numpy()); hits=[]
for r in w.itertuples():
 for k,xyz in zip('ab',[r.geometry.coords[0],r.geometry.coords[-1]]):
  pt=Point(xyz[:2]); ids=tr.query(pt,predicate='within')
  if len(ids):hits.append(dict(handle=r.handle,endpoint=k,candidate_id=getattr(r,'candidate_'+k),building_handles=','.join(b.iloc[ids].handle),building_type=','.join(sorted(set(b.iloc[ids].layer))),geometry=Point(xyz)))
h=g.GeoDataFrame(hits,columns=['handle','endpoint','candidate_id','building_handles','building_type','geometry'],geometry='geometry',crs=crs);service=set(h.handle)
# Approved rule applies even to previously assigned conductors; retain evidence.
prior_service=w.loc[w.handle.isin(service),['handle','qa_status','span_id','node_a','node_b']].copy()
prior_service=prior_service.rename(columns={'qa_status':'previous_qa_status','span_id':'previous_span_id','node_a':'previous_node_a','node_b':'previous_node_b'})
h=h.merge(prior_service,on='handle',how='left')
reclassified=set(prior_service.loc[prior_service.previous_qa_status=='ASSIGNED','handle'])
previous_spans=s.copy()

w.loc[w.handle.isin(service),['qa_status','recovery_rule','span_id']]=['SERVICE_CONNECTION','ENDPOINT_WITHIN_BUILDING','']
counts=w.loc[w.qa_status=='ASSIGNED','span_id'].value_counts()
s['wire_n']=s.span_id.map(counts).fillna(0).astype(int)
removed=s[s.wire_n==0].copy();s=s[s.wire_n>0].copy()
assert len(previous_spans)-len(s)==len(removed)
assert set(counts.index)==set(s.span_id)
print(f'Building rule: {len(service)} service wires, {len(reclassified)} previously assigned, {len(removed)} unsupported spans removed',flush=True)
remain=w[w.qa_status=='UNMATCHED_ENDPOINT'].copy()
# Ground Z estimate at inferred XY. Do not label as measured POA. Fit local plane with robust residual clipping.
z=zipfile.ZipFile(R/'ATCO_C7_Targeted_QA_XYZ.zip'); t=pd.read_csv(z.open('points.csv')); estimates=[]; evals=[]
for r in q.itertuples():
 v=np.array(r.geometry.coords[0]); sub=t[t.nearest_candidate==r.candidate_id]; a=sub[['x','y','z']].to_numpy(); dist=np.linalg.norm(a[:,:2]-v[:2],axis=1); cl=sub.classification.to_numpy(); ground=np.unique(a[(cl==2)&(dist<=2.5)],axis=0); st=np.unique(a[(cl==101)&(dist<=2.5)],axis=0); wires=remain[(remain.candidate_a==r.candidate_id)|(remain.candidate_b==r.candidate_id)]; circuits=sorted(set(wires.circuit));
 row=dict(candidate_id=r.candidate_id,previous_status=r.qa_status,wire_n=len(wires),ground_n=len(ground),class101_n=len(st),near99_frac=r.near99_frac,opposition=r.opposition,geometry=r.geometry)
 reason='NOT_CONTINUITY'; z0=np.nan; rms=np.nan; near=np.nan; spread=np.nan
 if len(ground)>=3:
  X=np.column_stack((np.ones(len(ground)),ground[:,:2]-v[:2])); near=float(np.min(np.linalg.norm(ground[:,:2]-v[:2],axis=1))); beta=np.linalg.lstsq(X,ground[:,2],rcond=None)[0]; resid=ground[:,2]-X@beta; med=np.median(resid); mad=np.median(np.abs(resid-med)); keep=np.abs(resid-med)<=max(.12,3*1.4826*mad)
  if sum(keep)>=3: X=X[keep];ground=ground[keep];beta=np.linalg.lstsq(X,ground[:,2],rcond=None)[0]
  z0=float(beta[0]);rms=float(np.sqrt(np.mean((ground[:,2]-X@beta)**2)));spread=float(np.ptp(ground[:,2])); rank=np.linalg.matrix_rank(X)
  # Require supporting ground near the estimated position and avoid unstable extrapolation.
  valid_ground=rank==3 and len(ground)>=5 and near<=1.5 and rms<=.25 and ground[:,2].min()-.3<=z0<=ground[:,2].max()+.3
 else:valid_ground=False
 if r.candidate_id in set(h.candidate_id):reason='SERVICE_CONNECTION'
 elif r.qa_status=='CONTINUITY_WITHOUT_POA':
  if len(circuits)!=1:reason='AMBIGUOUS_CIRCUIT'
  elif not valid_ground:reason='GROUND_ESTIMATE_UNRELIABLE'
  elif not 5<=v[2]-z0<=15:reason='ATTACHMENT_HEIGHT_REVIEW'
  elif r.near99_frac<.7 and len(st)<2:reason='INSUFFICIENT_CLASS_SUPPORT'
  else:
   reason='INFERRED_WITH_CLASS101' if len(st)>=2 else 'INFERRED_FROM_WIRE_CONTINUITY'; c=circuits[0]; estimates.append(dict(struct_id=r.candidate_id,circuit=c,base_z=z0,top_z=float(v[2]),height_m=float(v[2]-z0),top_x=float(v[0]),top_y=float(v[1]),base_top_xy=0.,qa_status=reason,geometry=Point(v[0],v[1],z0)))
 row.update(status=reason,ground_z=z0,ground_rmse=rms,ground_nearest_m=near,ground_range_m=spread,attachment_h=float(v[2]-z0));evals.append(row)
e=g.GeoDataFrame(estimates,columns=['struct_id','circuit','base_z','top_z','height_m','top_x','top_y','base_top_xy','qa_status','geometry'],geometry='geometry',crs=crs); ev=g.GeoDataFrame(evals,crs=crs); nm=n.set_index('struct_id').geometry.to_dict(); em=e.set_index('struct_id').geometry.to_dict(); nodes={**nm,**em}; ns={**n.set_index('struct_id').circuit.to_dict(),**e.set_index('struct_id').circuit.to_dict()};groups=collections.defaultdict(list)
for r in remain.itertuples():
 a=r.node_a if r.node_a in nm else r.candidate_a if r.candidate_a in em else ''; b0=r.node_b if r.node_b in nm else r.candidate_b if r.candidate_b in em else ''
 if not a or not b0 or a==b0 or not (a in em or b0 in em) or ns[a]!=r.circuit or ns[b0]!=r.circuit:continue
 a,b0=sorted((a,b0)); line=LineString([nodes[a].coords[0][:2],nodes[b0].coords[0][:2]]); d=line.hausdorff_distance(sh.force_2d(r.geometry))
 if line.length<2 or d>5:continue
 groups[(r.circuit,a,b0)].append((r.handle,line,d))
# Require each inferred node to have at least two distinct connections in the accepted graph; prune unsupported dead ends.
accepted=[]; prior={c:list(s[s.circuit==c].geometry) for c in cfg['circuits']};
for (c,a,b0),items in sorted(groups.items()):
 line=items[0][1]; ar=prior[c]; tree=STRtree(ar)
 if any(line.intersection(ar[j]).length>.02 for j in tree.query(line,predicate='intersects')):continue
 accepted.append((c,a,b0,items));ar.append(line)
while True:
 deg=collections.Counter(k for _,a,b0,_ in accepted for k in (a,b0)); bad={k for k in em if deg[k]<2}; fresh=[v for v in accepted if v[1] not in bad and v[2] not in bad]
 if len(fresh)==len(accepted):break
 accepted=fresh
rows=[]; idx=w.set_index('handle').index; wi={k:i for i,k in enumerate(w.handle)}
for i,(c,a,b0,items) in enumerate(accepted,1):
 sid=f'{cfg["tags"][cfg["circuits"].index(c)]}-INF{i:04}'; line=items[0][1];rows.append(dict(circuit=c,span_id=sid,node_a=a,node_b=b0,wire_n=len(items),length_m=line.length,qa_status='INFERRED_STRUCTURE_REVIEW',geometry=line))
 for handle,_,_ in items:
  j=wi[handle];r=w.iloc[j]; aa=r.node_a if r.node_a in nm else r.candidate_a;bb=r.node_b if r.node_b in nm else r.candidate_b;w.loc[j,['node_a','node_b','span_id','qa_status','recovery_rule']]=[aa,bb,sid,'ASSIGNED_INFERRED','CONTINUITY_AND_GROUND_ESTIMATE']
sp=g.GeoDataFrame(rows,columns=['circuit','span_id','node_a','node_b','wire_n','length_m','qa_status','geometry'],geometry='geometry',crs=crs); used=set(sp.node_a)|set(sp.node_b); e['used_in_span']=e.struct_id.isin(used);ev['used_in_span']=ev.candidate_id.isin(used);eused=e[e.used_in_span].copy(); review=w[~w.qa_status.isin(['ASSIGNED','ASSIGNED_INFERRED','SERVICE_CONNECTION'])].copy();allsp=g.GeoDataFrame(pd.concat([s,sp],ignore_index=True),crs=crs); alln=g.GeoDataFrame(pd.concat([n,eused],ignore_index=True),crs=crs)
# Source coverage and residual gaps: distinguish proximity to CAD, but do not invent geometry without measured wires.
gaps=[]; stats=[]
for c in cfg['circuits']:
 orig=sh.union_all(old[old.circuit==c].geometry.array); ar=allsp[allsp.circuit==c].geometry.to_numpy(); union=sh.union_all(ar);diff=orig.difference(union.buffer(5));cad=sh.force_2d(w[w.circuit==c].geometry.array);ct=STRtree(cad);nox=0.
 for line in sh.get_parts(diff):
  if line.geom_type!='LineString' or line.length<.05:continue
  ids=ct.query(line,predicate='dwithin',distance=20); near=sh.union_all(sh.buffer(cad[ids],20)); nearlen=line.intersection(near).length; nox+=line.length-nearlen;gaps.append(dict(circuit=c,length_m=line.length,no_dxf_20m_m=line.length-nearlen,geometry=line))
 stats.append(dict(circuit=c,confirmed=int(sum((w.circuit==c)&(w.qa_status=='ASSIGNED'))),inferred=int(sum((w.circuit==c)&(w.qa_status=='ASSIGNED_INFERRED'))),service=int(sum((w.circuit==c)&(w.qa_status=='SERVICE_CONNECTION'))),unresolved=int(sum((w.circuit==c)&(~w.qa_status.isin(['ASSIGNED','ASSIGNED_INFERRED','SERVICE_CONNECTION'])))),spans=int(sum(allsp.circuit==c)),coverage_pct=100*(1-diff.length/orig.length),gap_m=diff.length,no_dxf_20m_m=nox))
 tree=STRtree(ar); ii,jj=tree.query(ar,predicate='intersects');assert all(ar[i].intersection(ar[j]).length<=.02 for i,j in zip(ii,jj) if i<j)
assert len(w)==len(rd('03_wires_all')) and w.handle.is_unique and all(np.array_equal(np.asarray(a.coords),np.asarray(b0.coords)) for a,b0 in zip(w.geometry,rd('03_wires_all').geometry));assert allsp.span_id.is_unique and allsp.geometry.is_simple.all();assert w[w.qa_status.isin(['ASSIGNED','ASSIGNED_INFERRED'])].span_id.isin(allsp.span_id).all(); assert sum(allsp.wire_n)==sum(w.qa_status.isin(['ASSIGNED','ASSIGNED_INFERRED'])); assert not set(w[w.qa_status=='SERVICE_CONNECTION'].span_id)-{''}; assert alln.struct_id.is_unique
for rr in allsp.itertuples():
 for xyz,key in zip(rr.geometry.coords,[rr.node_a,rr.node_b]):assert np.allclose(xyz,nodes[key].coords[0][:2],rtol=0,atol=1e-8)
for frame,l in [(allsp,'01_centrelines_working'),(alln,'02_structures_working'),(w,'03_wires_all'),(w[w.qa_status=='SERVICE_CONNECTION'],'04_service_connections'),(review,'05_wires_unresolved'),(sp,'06_inferred_spans'),(e,'07_inferred_structure_candidates'),(ev,'08_location_QA'),(old,'09_original_centrelines'),(g.GeoDataFrame(gaps,columns=['circuit','length_m','no_dxf_20m_m','geometry'],geometry='geometry',crs=crs),'10_residual_source_gaps'),(b,'11_buildings'),(h,'12_service_endpoint_evidence'),(removed,'13_service_removed_spans')]:
 if len(frame):frame.to_file(out,layer=l,driver='GPKG',index=False)
ev.drop(columns='geometry').to_csv(O/'location_QA.csv',index=False);review.drop(columns='geometry').to_csv(O/'unresolved_wires.csv',index=False);h.drop(columns='geometry').to_csv(O/'service_connections.csv',index=False)
removed.drop(columns='geometry').to_csv(O/'service_removed_spans.csv',index=False)
result=dict(service_reclassified_assigned=len(reclassified),service_removed_spans=len(removed),wires=w.qa_status.value_counts().to_dict(),confirmed_spans=len(s),inferred_spans=len(sp),inferred_candidates=len(e),inferred_nodes_used=len(eused),location_status=ev.groupby(['status','used_in_span']).size().reset_index(name='n').to_dict('records'),circuits=stats,validation={'original_wire_xyz_unchanged':True,'no_overlap_over_0_02m_within_circuit':True,'all_span_endpoints_match_structure_xy':True,'all_span_ids_unique_and_valid':True,'service_no_mainline_span':True});(O/'summary.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
