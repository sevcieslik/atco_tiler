"""Additive recovery from v1.6 outputs and local preflight cache; never edit input."""
import argparse, json, hashlib, collections, shutil
from pathlib import Path
import geopandas as g, pandas as pd, numpy as np, shapely as sh
from shapely.geometry import Point, LineString
from shapely.strtree import STRtree
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

ASSIGNED=['ASSIGNED','ASSIGNED_INFERRED']
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def process(base,evidence,out):
 p=base/'C7_QA_v04.gpkg'; m=json.loads((evidence/'manifest.json').read_text()); cluster=m['cluster']; assert cluster!='7'; assert sha(p)==m['baseline_sha256'], 'Baseline fingerprint mismatch'
 rd=lambda l:g.read_file(p,layer=l)
 s,n,w=map(rd,['01_centrelines_working','02_structures_working','03_wires_all']); old=rd('09_original_centrelines'); crs=w.crs
 scope=g.read_file(evidence/'scope.gpkg'); assert scope.crs==crs
 polys={c:sh.union_all(scope[scope.circuit==c].geometry.array) for c in m['circuits']}
 q=g.read_file(evidence/'unresolved.gpkg',layer='unresolved_wires'); assert len(q)==m['unresolved_wires']; unresolved=w[~w.qa_status.isin(ASSIGNED+['SERVICE_CONNECTION'])]; assert set(q.handle)==set(unresolved.handle)
 qm=q.set_index('handle'); assert all(np.array_equal(np.asarray(r.geometry.coords),np.asarray(qm.loc[r.handle].geometry.coords)) for r in unresolved.itertuples())
 b,t,pc,cc=[pd.read_csv(evidence/f'class_{c}.csv')[['x','y','z']].to_numpy() for c in [113,121,101,99]]
 bt=cKDTree(b[:,:2]); tt=cKDTree(t[:,:2]); pt=cKDTree(pc); pxy=cKDTree(pc[:,:2]); ct=cKDTree(cc)
 nodes={r.struct_id:r._asdict() for r in n.itertuples(index=False)}; oldkeys=set(nodes); usedbase=set()
 for r in n.itertuples():
  if not r.struct_id.startswith('N'):continue
  v=np.array(r.geometry.coords[0]); j=int(r.struct_id[1:])-1
  assert 0<=j<len(t) and np.linalg.norm(t[j]-[r.top_x,r.top_y,r.top_z])<1e-6, 'POA ordering changed'
  ids=bt.query_ball_point(v[:2],1e-6); usedbase.update(i for i in ids if abs(b[i,2]-v[2])<1e-6)
 # Preserve measured pairs; recover only mutual unique nearest remaining base/top with explicit distance margin and shaft evidence.
 missing={j for j in range(len(t)) if f'N{j+1:05}' not in nodes}
 options={j:sorted((float(np.linalg.norm(t[j,:2]-b[i,:2])),i) for i in bt.query_ball_point(t[j,:2],3) if i not in usedbase and 2<=t[j,2]-b[i,2]<=45) for j in missing}
 best={j:v[0] for j,v in options.items() if v and (len(v)==1 or v[1][0]-v[0][0]>=.5)}
 rev=collections.defaultdict(list)
 for j,v in options.items():
  for d,i in v:rev[i].append((d,j))
 pairs={}
 for j,(d,i) in best.items():
  rr=sorted(rev[i]);
  if rr[0][1]!=j or (len(rr)>1 and rr[1][0]-rr[0][0]<.5):continue
  a=b[i];z=t[j];v=pc[pxy.query_ball_point(z[:2],3)]; vec=z-a; f=np.clip(((v-a)@vec)/np.dot(vec,vec),0,1); near=v[np.linalg.norm(v-a-f[:,None]*vec,axis=1)<=1]
  if d>2:
   # Local extended POA pairing: measured points only, no competing top/base, vertical class101 column.
   if any(h!=j and np.linalg.norm(t[h,:2]-a[:2])<d+.5 for h in tt.query_ball_point(a[:2],d+.5)):continue
   support=False
   for center in (a,z):
    v0=pc[pxy.query_ball_point(center[:2],1.0)];v0=v0[(v0[:,2]>=a[2]-.5)&(v0[:,2]<=z[2]+.5)]
    if len(np.unique(v0,axis=0))>=3 and np.ptp(v0[:,2])>=2:support=True
   if not support:continue
  elif len(np.unique(near,axis=0))<3 or np.ptp(near[:,2])<1:continue
  k=f'N{j+1:05}';pairs[k]=dict(struct_id=k,circuit='',base_z=float(a[2]),top_z=float(z[2]),height_m=float(z[2]-a[2]),top_x=float(z[0]),top_y=float(z[1]),base_top_xy=d,qa_status='V17_RECOVERED_POA_PAIR',geometry=Point(a))
 nodes.update(pairs)
 # Local continuity exception for a unique measured pole, no synthetic node. Both sides must be accepted later.
 loc=g.read_file(evidence/'unresolved.gpkg',layer='location_QA').set_index('candidate_id'); continuity={}
 for candidate,r in loc.iterrows():
  if r.previous_status!='LOCAL_ATTACHMENT_REVIEW' or r.opposition>=-.85 or r.near99_frac<.7 or r.ground_n<5 or r.ground_rmse>.25 or r.ground_nearest_m>1.5:continue
  v=np.asarray(r.geometry.coords[0]); near=sorted((np.linalg.norm(t[j,:2]-v[:2]),j) for j in tt.query_ball_point(v[:2],5))
  if not near or (len(near)>1 and near[1][0]-near[0][0]<1):continue
  d,j=near[0]; k=f'N{j+1:05}';a=nodes.get(k)
  if a is None or abs(v[2]-t[j,2])>1 or abs(r.ground_z-a['base_z'])>1.5:continue
  A=np.asarray(a['geometry'].coords[0]);T=t[j];axis=T-A;pts=pc[pxy.query_ball_point(T[:2],3)];f=np.clip(((pts-A)@axis)/np.dot(axis,axis),0,1);v0=pts[np.linalg.norm(pts-A-f[:,None]*axis,axis=1)<=1.25]
  if len(np.unique(v0,axis=0))<3 or np.ptp(v0[:,2])<2:continue
  continuity[candidate]=(k,v)
 # Existing inferred locations are valid only under their original candidate ID and tolerance.
 def endpoint_strong(v,known,candidate,c):
  if known in nodes:
   a=nodes[known];return (known,'MEASURED_PAIR' if known in pairs else 'EXISTING_ENDPOINT') if a['circuit'] in ('',c) else ('','CIRCUIT_CONFLICT')
  if known:return '','UNRESOLVED_MEASURED_PAIR'
  if candidate in nodes:
   a=nodes[candidate]; z=np.array([a['top_x'],a['top_y'],a['top_z']]);
   if a['circuit']==c and np.linalg.norm(v[:2]-z[:2])<=1.5 and abs(v[2]-z[2])<=2:return candidate,'EXISTING_INFERRED_NODE'
  # Local class101 link: not just proximity to a pole. Require unique plausible top, a connected point component
  # reaching both the attachment and measured shaft, and DX conductor evidence at endpoint.
  near=tt.query_ball_point(v[:2],5); candidates=[]
  for j in near:
   k=f'N{j+1:05}'; a=nodes.get(k)
   if a is None:continue
   if a['circuit'] not in ('',c) or not a['base_z']+1<=v[2]<=a['top_z']+1:continue
   candidates.append((float(np.linalg.norm(t[j,:2]-v[:2])),j,k,a))
  candidates.sort(key=lambda x:x[0]);
  if not candidates:return '','NO_LOCAL_NODE'
  d,j,k,a=candidates[0]
  if any(h!=j and np.linalg.norm(t[h,:2]-v[:2])<d+1 for h in near):return '','AMBIGUOUS_LOCAL_TOP'
  if ct.query(v)[0]>1.5:return '','NO_DX_ENDPOINT_SUPPORT'
  A=np.array(a['geometry'].coords[0]); T=t[j]; axis=T-A
  ids=pxy.query_ball_point(v[:2],7); pts=np.unique(pc[ids],axis=0); pts=pts[(pts[:,2]>=v[2]-3)&(pts[:,2]<=v[2]+3)]
  if len(pts)<3:return '','NO_LOCAL_SHAFT_SUPPORT'
  f=np.clip(((pts-A)@axis)/np.dot(axis,axis),0,1); nearshaft=np.linalg.norm(pts-A-f[:,None]*axis,axis=1)<=1.25; nearep=np.linalg.norm(pts-v,axis=1)<=1.25
  if not nearshaft.any() or not nearep.any():return '','NO_SHAFT_ATTACHMENT_LINK'
  pp=cKDTree(pts).query_pairs(1.25,output_type='ndarray'); graph=coo_matrix((np.ones(len(pp)),(pp[:,0],pp[:,1])),shape=(len(pts),len(pts))); _,labels=connected_components(graph,directed=False)
  if not any(np.sum(labels==lab)>=3 for lab in set(labels[nearshaft])&set(labels[nearep])):return '','NO_CONNECTED_CLASS101_LINK'
  return k,'LOCAL_CLASS101_LINK'
 def endpoint(v,known,candidate,c):
  k,reason=endpoint_strong(v,known,candidate,c)
  if k or known:return k,reason
  if candidate in continuity:
   key,center=continuity[candidate];a=nodes[key]
   if a['circuit'] in ('',c) and np.linalg.norm(v[:2]-center[:2])<=1.5 and abs(v[2]-center[2])<=1 and ct.query(v)[0]<=1.5:return key,'LOCAL_MEASURED_CONTINUITY'
  return k,reason
 # Freeze all baseline spans; group proposals then reject intersecting overlaps and contradictory membership.
 existing={(r.circuit,*sorted([r.node_a,r.node_b])):r.span_id for r in s.itertuples()}; proposals=collections.defaultdict(list); decisions=[]
 toppts=sh.points(t[:,:2]); tree=STRtree(toppts)
 for i,r in unresolved.iterrows():
  rec={'handle':r.handle,'circuit':r.circuit,'prior_status':r.qa_status,'result':'HOLD'}; decisions.append(rec)
  if r.qa_status not in ['UNMATCHED_ENDPOINT','BASE_TOP_PAIR_REVIEW','CIRCUIT_AMBIGUITY']:
   rec['reason']='INTERMEDIATE_OR_SAME_STRUCTURE_REVIEW';continue
  geom=sh.force_2d(r.geometry); L=geom.length
  if L<2:rec['reason']='SHORT_WIRE';continue
  cover=sorted(((geom.intersection(poly).length/L,c) for c,poly in polys.items()),reverse=True)
  if cover[0][0]<.98 or (len(cover)>1 and cover[0][0]-cover[1][0]<.1):rec['reason']='SCOPE_AMBIGUITY';continue
  c=cover[0][1]
  if r.circuit and r.circuit!=c:rec['reason']='CIRCUIT_CONFLICT';continue
  v=np.asarray(r.geometry.coords); a,ar=endpoint(v[0],r.node_a,r.candidate_a,c); z,zr=endpoint(v[-1],r.node_b,r.candidate_b,c);rec.update(node_a=a,node_b=z,reason_a=ar,reason_b=zr,circuit=c)
  if not a or not z or a==z:rec['reason']='ENDPOINT_HOLD';continue
  A,Z=nodes[a],nodes[z]; chord=LineString([A['geometry'].coords[0][:2],Z['geometry'].coords[0][:2]])
  if chord.length<2 or chord.hausdorff_distance(geom)>5:rec['reason']='CHORD_GEOMETRY';continue
  # Intermediate measured top near actual 3D conductor remains a blocker.
  seg=v[1:]-v[:-1]; den=np.maximum((seg*seg).sum(axis=1),1e-12); bad=False
  for j in tree.query(geom,predicate='dwithin',distance=2):
   if f'N{j+1:05}' in (a,z):continue
   along=geom.project(toppts[j]);
   if along<3 or along>L-3:continue
   f=np.clip(((t[j]-v[:-1])*seg).sum(axis=1)/den,0,1)
   if np.linalg.norm(v[:-1]+f[:,None]*seg-t[j],axis=1).min()<=3:bad=True;break
  if bad:rec['reason']='INTERMEDIATE_TOP';continue
  key=(c,*sorted([a,z]));proposals[key].append((i,a,z,rec))
 # Continuity proposals must link two different other nodes with opposed directions.
 def prune_continuity(items):
  while True:
   groups=collections.defaultdict(list); weak=set()
   for key,rows in items.items():
    for i,a,z,rec in rows:
     r=w.loc[i];v=np.asarray(r.geometry.coords)
     for side,k,other,direction in [('a',a,z,v[-1,:2]-v[0,:2]),('b',z,a,v[0,:2]-v[-1,:2])]:
      if rec['reason_'+side] in ('LOCAL_MEASURED_CONTINUITY','LOCAL_CLASS101_LINK'):
       group=(r['candidate_'+side],key[0],k);groups[group].append((other,direction/np.linalg.norm(direction)))
       if rec['reason_'+side]=='LOCAL_MEASURED_CONTINUITY':weak.add(group)
   bad={k for k,vals in groups.items() if k in weak and not any(a!=b and np.dot(u,v)<-.85 for a,u in vals for b,v in vals)}
   if not bad:return items
   fresh={}
   for key,rows in items.items():
    kept=[]
    for i,a,z,rec in rows:
     r=w.loc[i]
     if any(rec['reason_'+side]=='LOCAL_MEASURED_CONTINUITY' and (r['candidate_'+side],key[0],k) in bad for side,k in [('a',a),('b',z)]):rec['reason']='CONTINUITY_PAIR_INCOMPLETE'
     else:kept.append((i,a,z,rec))
    if kept:fresh[key]=kept
   items=fresh
 proposals=prune_continuity(proposals)
 # Reject newly paired structures proposed across more than one circuit (no unproven shared membership).
 membership=collections.defaultdict(set)
 for c,a,z in proposals:
  for k in (a,z):
   if k in pairs:membership[k].add(c)
 ar={c:list(s[s.circuit==c].geometry) for c in polys}; new=[]; used=set(); accepted=[]; selected={}
 for (c,a,z),items in sorted(proposals.items()):
  if any(len(membership[k])>1 for k in (a,z)):
   for _,_,_,r in items:r['reason']='NEW_NODE_CIRCUIT_AMBIGUITY'
   continue
  chord=LineString([nodes[a]['geometry'].coords[0][:2],nodes[z]['geometry'].coords[0][:2]]);sid=existing.get((c,a,z))
  if not sid:
   tr=STRtree(ar[c]);
   if any(chord.intersection(ar[c][j]).length>.02 for j in tr.query(chord,predicate='intersects')):
    for _,_,_,r in items:r['reason']='SPAN_OVERLAP'
    continue
   ar[c].append(chord)
  selected[(c,a,z)]=items
 selected=prune_continuity(selected)
 for (c,a,z),items in sorted(selected.items()):
  chord=LineString([nodes[a]['geometry'].coords[0][:2],nodes[z]['geometry'].coords[0][:2]]);sid=existing.get((c,a,z))
  if not sid:
   sid=f'C{cluster}-V17-{len(new)+1:05}';new.append(dict(circuit=c,span_id=sid,node_a=a,node_b=z,wire_n=0,length_m=chord.length,qa_status='V17_RECOVERED_REVIEW',geometry=chord))
  for k in (a,z):
   if k in pairs:used.add(k);nodes[k]['circuit']=c
  for i,j,k,rec in items:
   rule='+'.join(sorted(set([rec['reason_a'],rec['reason_b']]))); w.loc[i,['circuit','node_a','node_b','span_id','qa_status','recovery_rule']]=[c,j,k,sid,'ASSIGNED',f'V17_{rule}'];rec.update(result='RECOVERED',reason=rule,span_id=sid);accepted.append(i)
 ns=g.GeoDataFrame([nodes[k] for k in sorted(used)],columns=n.columns,geometry='geometry',crs=crs)
 if len(ns):n=g.GeoDataFrame(pd.concat([n,ns],ignore_index=True),crs=crs)
 sp=g.GeoDataFrame(new,columns=s.columns,geometry='geometry',crs=crs)
 if len(sp):s=g.GeoDataFrame(pd.concat([s,sp],ignore_index=True),crs=crs)
 assigned=w.qa_status.isin(ASSIGNED); s['wire_n']=s.span_id.map(w[assigned].span_id.value_counts()).astype(int)
 prior=rd('03_wires_all'); prior_assigned=prior.qa_status.isin(ASSIGNED+['SERVICE_CONNECTION']); assert w.loc[prior_assigned].equals(prior.loc[prior_assigned]); assert all(np.array_equal(np.asarray(a.coords),np.asarray(b.coords)) for a,b in zip(w.geometry,prior.geometry));assert s.span_id.is_unique and n.struct_id.is_unique and (s.wire_n>0).all();assert sum(s.wire_n)==sum(assigned)
 sm=s.set_index('span_id');nm=n.set_index('struct_id');
 for r in w[assigned].itertuples():
  x=sm.loc[r.span_id];assert r.circuit==x.circuit and {r.node_a,r.node_b}=={x.node_a,x.node_b}
 for r in s.itertuples():assert all(np.array_equal(v,nm.loc[k].geometry.coords[0][:2]) for v,k in zip(r.geometry.coords,[r.node_a,r.node_b]))
 gaps=[]; stats=[]
 for c in polys:
  arr=s[s.circuit==c].geometry.to_numpy(); tr=STRtree(arr); ii,jj=tr.query(arr,predicate='intersects');assert all(arr[i].intersection(arr[j]).length<=.02 for i,j in zip(ii,jj) if i<j)
  original=sh.union_all(old[old.circuit==c].geometry.array); diff=original.difference(sh.union_all(arr).buffer(5)); cad=sh.force_2d(w[w.circuit==c].geometry.array); ct2=STRtree(cad); no=0
  for line in sh.get_parts(diff):
   if line.geom_type!='LineString' or line.length<.05:continue
   ids=ct2.query(line,predicate='dwithin',distance=20); missing=line.length-line.intersection(sh.union_all(sh.buffer(cad[ids],20))).length;no+=missing;gaps.append(dict(circuit=c,length_m=line.length,no_dxf_20m_m=missing,geometry=line))
  stats.append(dict(circuit=c,recovered=int(sum(w.loc[accepted].circuit==c)),coverage_pct=100*(1-diff.length/original.length),gap_m=diff.length,no_dxf_20m_m=no))
 out.mkdir(parents=True,exist_ok=False); dest=out/'C7_v04';dest.mkdir();gp=dest/'C7_QA_v04.gpkg'; review=w[~w.qa_status.isin(ASSIGNED+['SERVICE_CONNECTION'])];
 replacements={'01_centrelines_working':s,'02_structures_working':n,'03_wires_all':w,'05_wires_unresolved':review,'10_residual_source_gaps':g.GeoDataFrame(gaps,columns=['circuit','length_m','no_dxf_20m_m','geometry'],geometry='geometry',crs=crs)}
 for l in g.list_layers(p).name:
  frame=replacements.get(l);frame=rd(l) if frame is None else frame
  if len(frame):frame.to_file(gp,layer=l,index=False)
 for frame,l in [(w.loc[accepted],'14_v17_recovered_wires'),(sp,'15_v17_recovered_spans'),(ns,'16_v17_recovered_structures')]:
  if len(frame):frame.to_file(gp,layer=l,index=False)
 pd.DataFrame(decisions).to_csv(out/'recovery_decisions.csv',index=False);review.drop(columns='geometry').to_csv(dest/'unresolved_wires.csv',index=False)
 for name in ['location_QA.csv','service_connections.csv']:shutil.copyfile(base/name,dest/name)
 result=dict(cluster=cluster,baseline_unresolved=len(unresolved),recovered=len(accepted),remaining=len(review),new_spans=len(sp),new_structures=len(ns),circuits=stats,validation='PASS',baseline_sha256=m['baseline_sha256'],note='Candidate recovery only; operator review required. Original location_QA and inferred evidence retained from v1.6.')
 (dest/'summary.json').write_text(json.dumps(result,indent=2));(out/'run_config.json').write_text(json.dumps(dict(cluster=cluster,circuits=m['circuits'],year=2026,baseline_export=str(base.resolve())))); print(json.dumps(result),flush=True);return result

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--evidence',type=Path,required=True);ap.add_argument('--baseline-root',type=Path,required=True);ap.add_argument('--out',type=Path,required=True);ap.add_argument('--local-layout',action='store_true');a=ap.parse_args();manifest=json.loads((a.evidence/'batch_manifest.json').read_text());assert manifest['complete'] and not manifest['failures'];a.out.mkdir(parents=True,exist_ok=False);results=[]
 for m in sorted(manifest['runs'],key=lambda x:[6,9,1,4,3,5].index(int(x['cluster']))):
  base=a.baseline_root/(m['run']+'/Operator_QA' if a.local_layout else f"{int(m['cluster']):02}_Operator_QA")
  results.append(process(base,a.evidence/m['run'],a.out/m['run']))
 (a.out/'batch_summary.json').write_text(json.dumps(results,indent=2))
if __name__=='__main__':main()
