from pathlib import Path
import geopandas as g,pandas as pd,numpy as np,shapely as sh,sys
from scipy.spatial import cKDTree
ROOT=Path(sys.argv[1]);OUT=Path(sys.argv[2]); allrows=[]
for f in sorted(ROOT.glob('*_Operator_QA')):
 k=int(f.name.split('_')[0]);p=next(f.glob('*.gpkg')); rd=lambda l:g.read_file(p,layer=l)
 loc=rd('08_location_QA');n=rd('02_structures_working');w=rd('03_wires_all'); w=w[w.qa_status=='UNMATCHED_ENDPOINT']; measured=n[~n.qa_status.str.startswith('INFERRED')].reset_index(drop=True);tree=cKDTree(measured[['top_x','top_y']].values);rows=[]
 for r in loc[(loc.status=='NOT_CONTINUITY') & (loc.previous_status=='LOCAL_ATTACHMENT_REVIEW')].itertuples():
  v=np.array(r.geometry.coords[0]); d,i=tree.query(v[:2]); q=measured.iloc[i]; ws=w[(w.candidate_a==r.candidate_id)|(w.candidate_b==r.candidate_id)]; dz=v[2]-q.top_z; ground_good=r.ground_n>=5 and r.ground_nearest_m<=1.5 and r.ground_rmse<=.25 and 5<=r.attachment_h<=15; same_circuit=len(set(ws.circuit))==1 and q.circuit in set(ws.circuit); evidence=ground_good and r.class101_n>=2 and r.opposition<-.85 and r.near99_frac>=.7 and len(ws)>=2
  rows.append(dict(cluster=k,candidate_id=r.candidate_id,circuit=q.circuit,nearest_struct=q.struct_id,dist_top_xy_m=d,dz_top_m=dz,dist_top_xyz_m=np.hypot(d,dz),wire_n=len(ws),wire_ids=';'.join(map(str,ws.wire_id)),class101_n=r.class101_n,ground_n=r.ground_n,ground_rmse=r.ground_rmse,ground_nearest_m=r.ground_nearest_m,attachment_h=r.attachment_h,opposition=r.opposition,near99_frac=r.near99_frac,screen_support=bool(evidence),same_circuit=bool(same_circuit),screen_priority='P1_REVIEW' if evidence and same_circuit else 'P2_REVIEW',geometry=r.geometry))
 if rows:
  a=g.GeoDataFrame(rows,crs=n.crs);a.to_file(OUT/f'C{k}_gap_classification.gpkg',layer='local_attachment_review',driver='GPKG',index=False);allrows.append(a.drop(columns='geometry'));print(k,len(a),a.screen_priority.value_counts().to_dict(),a.dist_top_xy_m.describe().to_dict(),flush=True)
pd.concat(allrows,ignore_index=True).to_csv(OUT/'local_attachment_review.csv',index=False)
