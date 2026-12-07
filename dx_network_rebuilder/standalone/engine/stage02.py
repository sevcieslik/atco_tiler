from pathlib import Path
import numpy as np,pandas as pd,geopandas as g,shapely as sh,zipfile,json,collections
from shapely.geometry import Point,LineString
from shapely.strtree import STRtree
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
import os
R=Path(os.environ['ATCO_RUN'])
cfg=json.loads((R/'run_config.json').read_text()); O=R/'C7_v02'; G=O/'C7_LiDAR_Rebuilt.gpkg'; G.unlink(missing_ok=True)
z=zipfile.ZipFile(R/'features.zip'); load=lambda c:pd.read_csv(z.open(f'class_{c}.csv'))[['x','y','z']].to_numpy(); B,T,P,C=map(load,[113,121,101,99]); src=R/'ATCO_C7_repair/C7_rebuilt_QA.gpkg'; w=g.read_file(src,layer='09_wires_3d'); old=g.read_file(src,layer='07_original_centrelines'); crs=old.crs; cs=cfg['circuits']; tags=cfg['tags']; p=Path(cfg['coverage']); orig=[sh.union_all(old[old.circuit==c].geometry.array) for c in cs]; poly=[sh.union_all(g.read_file(p/f'{c}_Polygon.shp').geometry.array) for c in cs]; E=np.array([[r.coords[0],r.coords[-1]] for r in w.geometry]).reshape(-1,3); W=sh.force_2d(w.geometry.array); nk=cKDTree(T); bk=cKDTree(B[:,:2]); pk=cKDTree(P); ck=cKDTree(C); pts=sh.points(T[:,:2]); inside=np.array([sh.covers(q,pts) for q in poly]).T; nodecir=np.where(inside.sum(axis=1)==1,inside.argmax(axis=1),-1)
near=bk.query_ball_point(T[:,:2],2); valid=[[i for i in ns if 2<=T[j,2]-B[i,2]<=45] for j,ns in enumerate(near)]; rev=collections.Counter(i for ns in valid for i in ns); pair={j:ns[0] for j,ns in enumerate(valid) if len(ns)==1 and rev[ns[0]]==1}; inv={v:k for k,v in pair.items()}; print('pairs',len(pair),flush=True)
d,it=nk.query(E,k=2); ds=pk.query(E)[0]; dc=ck.query(E)[0]; ep=[]
for k,e in enumerate(E):
 j=int(it[k,0]); xy=float(np.linalg.norm(e[:2]-T[j,:2])); margin=float(d[k,1]-d[k,0]); mode='TOP_3D'; ok=d[k,0]<=4 and xy<=3 and margin>=.5
 if not ok:
  js=[inv[i] for i in bk.query_ball_point(e[:2],2) if i in inv and B[i,2]+1<=e[2]<=T[inv[i],2]+1]
  if len(js)==1 and ds[k]<=1: j=js[0]; ok=True; mode='SHAFT_101'
 ep.append(dict(node=j if ok else -1,mode=mode if ok else 'UNMATCHED',dist=float(np.linalg.norm(e-T[j])),candidate=''))
bad=np.array([i for i,x in enumerate(ep) if x['node']<0]); A=E[bad]; pp=cKDTree(A[:,:2]).query_pairs(1.5,output_type='ndarray'); mat=coo_matrix((np.ones(len(pp)),(pp[:,0],pp[:,1])),shape=(len(A),len(A))); _,labs=connected_components(mat,directed=False); candidates=[]
for lab in np.unique(labs):
 ids=bad[labs==lab]; cen=np.median(E[ids],axis=0); rad=float(np.linalg.norm(E[ids,:2]-cen[:2],axis=1).max()); n=len(set(ids//2)); cid=f'J-{lab+1:04}'
 for k in ids:ep[k]['candidate']=cid
 candidates.append(dict(candidate_id=cid,endpoint_n=len(ids),wire_n=n,radius_m=rad,structure_dist_m=float(min(ds[ids])),conductor_dist_m=float(min(dc[ids])),qa_status='STRUCTURE_POINTS_NEAR' if min(ds[ids])<=1 else ('MULTI_WIRE_JUNCTION' if n>=2 and rad<=1.5 else 'UNRESOLVED_END'),geometry=Point(cen)))
wireout=[]; groups=collections.defaultdict(list); ttree=STRtree(pts); nid=lambda j:f'N{j+1:05}' if j>=0 else ''
for i,r in enumerate(w.itertuples()):
 a,b=ep[2*i],ep[2*i+1]; j,k=a['node'],b['node']; line=W[i]; L=line.length; cover=[line.intersection(q).length/max(L,1e-9) for q in poly]; ci=-1; status='UNMATCHED_ENDPOINT'; mids=[]
 if j>=0 and k>=0:
  ja,ka=nodecir[j],nodecir[k]
  if ja==ka and ja>=0:ci=int(ja)
  elif ja>=0 and ka<0 and cover[ja]>=.98:ci=int(ja)
  elif ka>=0 and ja<0 and cover[ka]>=.98:ci=int(ka)
  elif ja<0 and ka<0 and max(cover)>=.98 and (len(cover)==1 or sorted(cover)[-1]-sorted(cover)[-2]>.1):ci=int(np.argmax(cover))
  if j==k:status='SAME_STRUCTURE'
  elif ci<0:status='CIRCUIT_AMBIGUITY'
  elif j not in pair or k not in pair:status='BASE_TOP_PAIR_REVIEW'
  elif cover[ci]<.98:status='OUTSIDE_SCOPE'
  else:
   chord=LineString(B[[pair[j],pair[k]],:2]); vv=np.asarray(r.geometry.coords); segs=vv[1:]-vv[:-1]; denom=np.maximum((segs*segs).sum(axis=1),1e-12)
   for m in ttree.query(line,predicate='dwithin',distance=2):
    if m in (j,k) or nodecir[m] not in (ci,-1):continue
    q=line.project(pts[m]);
    if q<3 or q>L-3:continue
    f=np.clip(((T[m]-vv[:-1])*segs).sum(axis=1)/denom,0,1); delta=np.linalg.norm(vv[:-1]+f[:,None]*segs-T[m],axis=1).min()
    if delta<=3:mids.append(int(m))
   if mids:status='INTERMEDIATE_STRUCTURE'
   elif chord.length<2 or chord.hausdorff_distance(line)>5:status='GEOMETRY_REVIEW'
   else:status='ASSIGNED';groups[(ci,*sorted([j,k]))].append(i)
 if ci<0 and max(cover)>=.98 and (len(cover)==1 or sorted(cover)[-1]-sorted(cover)[-2]>.1):ci=int(np.argmax(cover))
 wireout.append(dict(handle=r.handle,wire_id=int(r.wire_id),circuit=cs[ci] if ci>=0 else '',node_a=nid(j),node_b=nid(k),candidate_a=a['candidate'],candidate_b=b['candidate'],a_method=a['mode'],b_method=b['mode'],a_top_dist=a['dist'],b_top_dist=b['dist'],intermediate=','.join(nid(x) for x in mids),qa_status=status,span_id='',geometry=r.geometry))
print('initial',collections.Counter(x['qa_status'] for x in wireout),len(groups),flush=True)
spans=[]; counts=collections.Counter()
for (ci,j,k),ids in sorted(groups.items()):
 line=LineString(B[[pair[j],pair[k]],:2]); counts[ci]+=1; sid=f'{tags[ci]}-S{counts[ci]:05}'; spans.append(dict(circuit=cs[ci],span_id=sid,node_a=nid(j),node_b=nid(k),wire_n=len(ids),length_m=line.length,qa_status='CONFIRMED',geometry=line))
 for i in ids:wireout[i]['span_id']=sid
for c in cs:
 ii=[i for i,r in enumerate(spans) if r['circuit']==c]; ar=np.array([spans[i]['geometry'] for i in ii]); tr=STRtree(ar); pp=tr.query(ar,predicate='intersects')
 for a,b in zip(*pp):
  if a<b and ar[a].intersection(ar[b]).length>.02:spans[ii[a]]['qa_status']=spans[ii[b]]['qa_status']='OVERLAP_REVIEW'
blocked={s['span_id'] for s in spans if s['qa_status']!='CONFIRMED'}
for r in wireout:
 if r['span_id'] in blocked:r['qa_status']='SPAN_OVERLAP_REVIEW';r['span_id']=''
confirmed=[s for s in spans if s['qa_status']=='CONFIRMED']; used=collections.defaultdict(set)
for s in confirmed:
 for key in ['node_a','node_b']:used[s[key]].add(s['circuit'])
structures=[]; alltop=[]
for j,t in enumerate(T):
 ci=int(nodecir[j]); memberships=used[nid(j)]; circ=next(iter(memberships)) if len(memberships)==1 else (cs[ci] if ci>=0 else '')
 if j in pair:
  b=B[pair[j]]; structures.append(dict(struct_id=nid(j),circuit=circ,base_z=b[2],top_z=t[2],height_m=t[2]-b[2],top_x=t[0],top_y=t[1],base_top_xy=float(np.linalg.norm(t[:2]-b[:2])),qa_status='CONFIRMED' if memberships else 'NO_CONFIRMED_SPAN',geometry=Point(b)))
 alltop.append(dict(struct_id=nid(j),circuit=circ,qa_status='PAIRED' if j in pair else 'BASE_PAIR_REVIEW',geometry=Point(t)))
unpaired=[dict(base_id=f'B{i+1:05}',geometry=Point(b)) for i,b in enumerate(B) if i not in inv]; gaps=[]; summary=[]
for ci,c in enumerate(cs):
 rr=[s for s in confirmed if s['circuit']==c]; union=sh.union_all([s['geometry'] for s in rr]); buf=union.buffer(5); diff=orig[ci].difference(buf)
 for seg in sh.get_parts(diff):
  if seg.geom_type=='LineString' and seg.length>.05:gaps.append(dict(circuit=c,length_m=seg.length,geometry=seg))
 summary.append(dict(circuit=c,confirmed_spans=len(rr),assigned_wires=sum(r['circuit']==c and r['qa_status']=='ASSIGNED' for r in wireout),structures_in_confirmed_spans=len(set(s[k] for s in rr for k in ['node_a','node_b'])),source_coverage_5m_pct=100*orig[ci].intersection(buf).length/orig[ci].length,source_gap_5m_m=diff.length,span_length_m=sum(s['length_m'] for s in rr)))
print(summary,flush=True)
def write(rows,name):
 if len(rows):g.GeoDataFrame(rows,geometry='geometry',crs=crs).to_file(G,layer=name,driver='GPKG',index=False)
write(confirmed,'01_centrelines_confirmed');write(structures,'02_structures_measured');write(wireout,'03_wires_all');write([r for r in wireout if r['qa_status']!='ASSIGNED'],'04_wires_review');write(candidates,'05_unmatched_endpoint_groups');write(gaps,'06_source_gaps');write([r for r in spans if r['qa_status']!='CONFIRMED'],'07_spans_review');write(alltop,'08_structure_tops');write(unpaired,'09_unpaired_bases');write(old,'10_original_centrelines')
for ci,c in enumerate(cs):
 folder=O/tags[ci];folder.mkdir(exist_ok=True)
 for rows,name,cols in [([r for r in confirmed if r['circuit']==c],'Centrelines',['circuit','span_id','node_a','node_b','wire_n','geometry']),([dict(r,circuit=c) for r in structures if c in used[r['struct_id']]],'Structures',['struct_id','circuit','base_z','top_z','height_m','geometry']),([r for r in wireout if r['circuit']==c and r['qa_status']=='ASSIGNED'],'Wires',['circuit','span_id','handle','node_a','node_b','geometry'])]:
  if rows:g.GeoDataFrame(rows,geometry='geometry',crs=crs)[cols].to_file(folder/f'{name}.shp',index=False)
res=dict(base_points=len(B),top_points=len(T),unique_pairs=len(pair),unpaired_bases=len(unpaired),unpaired_tops=len(T)-len(pair),endpoint_status=dict(collections.Counter(x['mode'] for x in ep)),wire_count=len(wireout),wire_status=dict(collections.Counter(r['qa_status'] for r in wireout)),confirmed_spans=len(confirmed),overlap_review_spans=len(blocked),candidate_groups=len(candidates),candidate_status=dict(collections.Counter(r['qa_status'] for r in candidates)),circuits=summary);(O/'summary.json').write_text(json.dumps(res,indent=2));print(json.dumps(res,indent=2),flush=True)
