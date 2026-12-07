from pathlib import Path
import numpy as np,pandas as pd,geopandas as g,shapely as sh,zipfile,json,collections,ezdxf
from shapely.geometry import Point,LineString,Polygon
from shapely.strtree import STRtree
from scipy.spatial import cKDTree
import os
R=Path(os.environ['ATCO_RUN'])
cfg=json.loads((R/'run_config.json').read_text()); O=R/'C7_v03'; G=O/'C7_Recovery_QA.gpkg';G.unlink(missing_ok=True); src=R/'C7_v02/C7_LiDAR_Rebuilt.gpkg';read=lambda l:g.read_file(src,layer=l);s=read('01_centrelines_confirmed');n=read('02_structures_measured');w=read('03_wires_all');a=read('05_unmatched_endpoint_groups');old=read('10_original_centrelines');tops=read('08_structure_tops');unb=read('09_unpaired_bases');crs=s.crs
z=zipfile.ZipFile(R/'features.zip');load=lambda c:pd.read_csv(z.open(f'class_{c}.csv'))[['x','y','z']].to_numpy();B,T,P,C,X=map(load,[113,121,101,99,93]);pk=cKDTree(P);ck=cKDTree(C);xk=cKDTree(X);tk=cKDTree(T[:,:2]);pt=cKDTree(P[:,:2]);cs=cfg['circuits'];tags=cfg['tags'];p=Path(cfg['coverage']);polys={c:sh.union_all(g.read_file(p/f'{c}_Polygon.shp').geometry.array) for c in cs};
# Measured base/top recovery: explicit review of four wire-bearing ambiguous tops; ground-level candidate retained, not generated.
if cfg['c7_overrides']: raise ValueError('Private reviewed fixture required; use exact local checkpoint')
pairs={}; newnodes=[]
for j,i in pairs.items():
 t,b=T[j-1],B[i-1];newnodes.append(dict(struct_id=f'N{j:05}',circuit='',base_z=b[2],top_z=t[2],height_m=t[2]-b[2],top_x=t[0],top_y=t[1],base_top_xy=float(np.linalg.norm(t[:2]-b[:2])),qa_status='RECOVERED_POA_PAIR',geometry=Point(b)))
n=g.GeoDataFrame(pd.concat([n,g.GeoDataFrame(newnodes,crs=crs)],ignore_index=True),crs=crs) if newnodes else n; nm=n.set_index('struct_id'); assert nm.index.is_unique
# Candidate groups with uniquely identified measured structure, class 101 support and coherent attachment geometry.
# Wide structures are local exceptions, not a global nearest-neighbour tolerance.
mapping={}
# All original XYZ retained; new assignments use measured nodes and never insert a synthetic base.
s['qa_status']='CONFIRMED'; w['prior_status']=w.qa_status; w['recovery_rule']='';w['scope_evidence']=''; existing={(r.circuit,*sorted([r.node_a,r.node_b])):r.span_id for r in s.itertuples()}; counters={c:max((int(x.split('S')[-1]) for x in s[s.circuit==c].span_id),default=0) for c in cs}; pending=collections.defaultdict(list)
for i,r in w[w.qa_status!='ASSIGNED'].iterrows():
 j=r.node_a or mapping.get(r.candidate_a,''); k=r.node_b or mapping.get(r.candidate_b,''); c=r.circuit
 if j not in nm.index or k not in nm.index or j==k or c not in cs:continue
 line=sh.force_2d(r.geometry); chord=LineString([nm.loc[j].geometry.coords[0][:2],nm.loc[k].geometry.coords[0][:2]])
 if chord.length<2 or line.intersection(polys[c]).length/line.length<.98 or chord.hausdorff_distance(line)>8.5:continue
 # Recovered wide support needs explicit mapped group, otherwise same v0.2 shape threshold.
 if chord.hausdorff_distance(line)>5 and not (r.candidate_a in mapping or r.candidate_b in mapping):continue
 # Exclude intermediate measured top matching actual 3D conductor.
 vv=np.array(r.geometry.coords); segs=vv[1:]-vv[:-1]; den=np.maximum((segs*segs).sum(axis=1),1e-12); cand=tk.query_ball_point(np.mean(vv[[0,-1],:2],axis=0),line.length/2+10); bad=False
 for m in cand:
  if f'N{m+1:05}' in (j,k):continue
  pt0=Point(T[m,:2]); along=line.project(pt0)
  if along<3 or along>line.length-3 or line.distance(pt0)>2:continue
  f=np.clip(((T[m]-vv[:-1])*segs).sum(axis=1)/den,0,1)
  if np.linalg.norm(vv[:-1]+f[:,None]*segs-T[m],axis=1).min()<=3:bad=True;break
 if bad:continue
 pending[(c,*sorted([j,k]))].append((i,j,k,chord))
# Existing exact topology is frozen. Check each new chord against prior and accepted spans.
newspans=[]; accepted=0
for key,items in sorted(pending.items()):
 c,j,k=key; chord=items[0][3];sid=existing.get(key)
 if not sid:
  ar=list(s[s.circuit==c].geometry)+[x['geometry'] for x in newspans if x['circuit']==c]; tr=STRtree(ar)
  if any(chord.intersection(ar[t]).length>.02 for t in tr.query(chord,predicate='intersects')):continue
  counters[c]+=1;sid=f'{tags[cs.index(c)]}-S{counters[c]:05}';newspans.append(dict(circuit=c,span_id=sid,node_a=j,node_b=k,wire_n=0,length_m=chord.length,qa_status='RECOVERED_POA',geometry=chord));existing[key]=sid
 for i,jj,kk,_ in items:
  w.loc[i,['node_a','node_b','span_id','qa_status','recovery_rule']]=[jj,kk,sid,'ASSIGNED','LOCAL_CLASS101_ATTACHMENT' if w.loc[i,'candidate_a'] or w.loc[i,'candidate_b'] else 'MEASURED_BASE_TOP_PAIR'];accepted+=1
if newspans:s=g.GeoDataFrame(pd.concat([s,g.GeoDataFrame(newspans,crs=crs)],ignore_index=True),crs=crs)
s['wire_n']=s.span_id.map(w[w.qa_status=='ASSIGNED'].span_id.value_counts()).astype(int)
# Diagnose remaining endpoints independently from topology. Buildings from DXF are used as proximity evidence only.
doc=ezdxf.readfile(Path(cfg['dxf']));build=[]
for e in doc.modelspace():
 if e.dxf.layer not in ('Dwelling','Other Buildings'):continue
 if e.dxftype()=='LWPOLYLINE':
  q=[tuple(v)[:2] for v in e.vertices_in_wcs()]
 elif e.dxftype()=='3DFACE':q=[tuple(getattr(e.dxf,f'vtx{i}'))[:2] for i in range(4)]
 else:continue
 if len(set(q))>=3:
  poly=sh.make_valid(Polygon(q));
  if not poly.is_empty:build.append(poly)
btr=STRtree(build); br=[]; remain=w[w.qa_status!='ASSIGNED'];
for r in a.itertuples():
 q=remain[(remain.candidate_a==r.candidate_id)|(remain.candidate_b==r.candidate_id)]
 if q.empty:continue
 c=np.array(r.geometry.coords[0]); ee=[]; dirs=[]; sample=[]
 for wr in q.itertuples():
  v=np.array(wr.geometry.coords); v=v[::-1] if wr.candidate_b==r.candidate_id else v;ee.append(v[0]); d=v[-1,:2]-v[0,:2];dirs.append(d/max(np.linalg.norm(d),1e-9)); line=LineString(v); sample.extend([line.interpolate(t).coords[0] for t in np.arange(0,min(5,line.length)+.01,.5)])
 ee=np.array(ee); sample=np.array(sample); d99=ck.query(sample)[0];d93=xk.query(sample)[0]; near99=float(np.mean(d99<=1));near93=float(np.mean(d93<=1));v=P[pt.query_ball_point(c[:2],2.5)]; minz=float(v[:,2].min()) if len(v) else np.nan; bd=float(Point(c[:2]).distance(build[btr.nearest(Point(c[:2]))])) if build else float('inf'); nearest=float(tk.query(c[:2])[0]); opposition=float(np.min(np.array(dirs)@np.array(dirs).T)); status='MISSING_POA_REVIEW'
 if near93>=.7 and near99<=.15:status='NON_MODELLED_93_CANDIDATE'
 elif len(q)==1 and bd<=3 and nearest>5:status='BUILDING_TERMINATION_CANDIDATE'
 elif nearest>5 and opposition<-.85 and len(q)>=2:status='CONTINUITY_WITHOUT_POA'
 elif nearest<=8:status='LOCAL_ATTACHMENT_REVIEW'
 elif len(q)>=2:status='JUNCTION_WITHOUT_POA'
 elif len(q)==1:status='TERMINAL_WITHOUT_POA'
 br.append(dict(candidate_id=r.candidate_id,wire_n=len(q),qa_status=status,near99_frac=near99,near93_frac=near93,nearest_top_xy=nearest,building_dist=bd,class101_n=len(v),class101_depth_m=float(c[2]-minz) if len(v) else np.nan,opposition=opposition,geometry=r.geometry))
qg=g.GeoDataFrame(br,crs=crs); gaprows=[];summary=[]
for c in cs:
 orig=sh.union_all(old[old.circuit==c].geometry.array); ss=s[s.circuit==c]; u=sh.union_all(ss.geometry.array); wq=remain[remain.circuit==c]; review_union=sh.union_all(sh.force_2d(wq.geometry.array)); diff=orig.difference(u.buffer(5)); withrev=diff.intersection(review_union.buffer(10)); outside=diff.difference(review_union.buffer(10));
 for status,geom in [('NEAR_UNASSIGNED_DXF',withrev),('NO_NEAR_UNASSIGNED_DXF',outside)]:
  for part in sh.get_parts(geom):
   if part.geom_type=='LineString' and part.length>.05:gaprows.append(dict(circuit=c,qa_status=status,length_m=part.length,geometry=part))
 summary.append(dict(circuit=c,spans=len(ss),assigned_wires=int(sum((w.circuit==c)&(w.qa_status=='ASSIGNED'))),unassigned_wires=len(wq),source_gap_m=diff.length,gap_near_review_wires_m=withrev.length,gap_without_review_wires_m=outside.length,coverage_pct=100*(1-diff.length/orig.length)))
# Update measured node status and keep all originals including unpaired POA in separate QA layers.
used=set(s.node_a)|set(s.node_b);n.loc[n.struct_id.isin(used)&(n.qa_status!='RECOVERED_POA_PAIR'),'qa_status']='CONFIRMED';
for r in s.itertuples():
 assert all(np.allclose(np.array(p),np.array(nm.loc[k].geometry.coords[0])[:2],rtol=0,atol=1e-8) for p,k in zip(r.geometry.coords,[r.node_a,r.node_b]))
assert w.span_id[w.qa_status=='ASSIGNED'].isin(s.span_id).all() and s.span_id.is_unique and s.geometry.is_simple.all(); assert sum(s.wire_n)==sum(w.qa_status=='ASSIGNED'); assert all(np.array_equal(np.array(x.coords),np.array(y.coords)) for x,y in zip(w.geometry,read('03_wires_all').geometry));
for c in cs:
 ar=s[s.circuit==c].geometry.to_numpy();tr=STRtree(ar); ii,jj=tr.query(ar,predicate='intersects');assert all(ar[i].intersection(ar[j]).length<=.02 for i,j in zip(ii,jj) if i<j)
for frame,name in [(s,'01_centrelines'),(n,'02_structures'),(w,'03_wires_all'),(remain,'04_wires_review'),(qg,'05_remaining_endpoint_groups'),(g.GeoDataFrame(gaprows,crs=crs),'06_source_gap_diagnosis'),(old,'07_original_centrelines'),(g.GeoDataFrame(newnodes,crs=crs) if newnodes else n.iloc[:0],'08_recovered_poa_pairs'),(tops[~tops.struct_id.isin(n.struct_id)],'09_remaining_unpaired_tops'),(unb[~unb.base_id.isin([f'B{x:05}' for x in pairs.values()])],'10_remaining_unpaired_bases')]:
 if len(frame):frame.to_file(G,layer=name,driver='GPKG',index=False)
qg.drop(columns='geometry').assign(x=qg.geometry.x,y=qg.geometry.y,z=qg.geometry.z).to_csv(O/'remaining_locations.csv',index=False);remain.drop(columns='geometry').to_csv(O/'remaining_wires.csv',index=False);g.GeoDataFrame(gaprows,crs=crs).drop(columns='geometry').to_csv(O/'gap_diagnosis.csv',index=False)
res=dict(previous_assigned=int(sum(w.prior_status=='ASSIGNED')),new_assignments=accepted,assigned=int(sum(w.qa_status=='ASSIGNED')),remaining=len(remain),spans=len(s),new_spans=len(newspans),recovered_poa_pairs=len(newnodes),remaining_groups=len(qg),group_status=qg.qa_status.value_counts().to_dict(),circuits=summary,validation={'wire_xyz_unchanged':True,'no_overlaps_gt_0_02m':True,'span_endpoints_match_base':True,'all_span_ids_valid':True});(O/'summary.json').write_text(json.dumps(res,indent=2));print(json.dumps(res,indent=2));print(qg.drop(columns='geometry').to_string(index=False))
