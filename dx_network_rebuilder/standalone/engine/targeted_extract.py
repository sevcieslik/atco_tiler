"""Extract every point class around 55 QA locations from existing sampler ZIP, not W:."""
from pathlib import Path
import csv,io,sys,zipfile,tempfile,json,collections
import numpy as np
from scipy.spatial import cKDTree
import laspy
root=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else Path(__file__).resolve().parent
src=Path(sys.argv[1].strip('"')) if len(sys.argv)>1 else Path(input('Path to ORIGINAL ATCO_C7_Sample ZIP (with LAZ): ').strip().strip('"'))
with (root/'remaining_locations.csv').open() as f: rows=list(csv.DictReader(f))
xy=np.array([[float(r['x']),float(r['y'])] for r in rows]); tree=cKDTree(xy); radius=5.; counts=collections.Counter(); targets=collections.Counter(); target=root/'ATCO_C7_Targeted_QA_XYZ.zip'
with zipfile.ZipFile(src) as zi, tempfile.TemporaryDirectory() as tmp:
 members=[m for m in zi.infolist() if m.filename.lower().endswith(('.las','.laz'))]; assert members,'Original LAZ sampler ZIP required'
 fp=Path(tmp)/'points.csv'
 with fp.open('w',newline='') as f:
  writer=csv.writer(f);writer.writerow(['x','y','z','classification','nearest_candidate','source_sample'])
  for i,m in enumerate(members,1):
   with laspy.open(io.BytesIO(zi.read(m))) as rd:
    lo=np.array(rd.header.mins[:2]);hi=np.array(rd.header.maxs[:2]);
    if not np.any(np.all((xy>=lo-radius)&(xy<=hi+radius),axis=1)):continue
    for pts in rd.chunk_iterator(500_000):
     x,y=np.asarray(pts.x),np.asarray(pts.y); dist,ids=tree.query(np.column_stack([x,y]),distance_upper_bound=radius);sel=np.isfinite(dist)
     if not sel.any():continue
     zz=np.asarray(pts.z)[sel];cls=np.asarray(pts.classification)[sel];ix=ids[sel]; counts.update(map(int,cls));targets.update(rows[j]['candidate_id'] for j in ix)
     writer.writerows((f'{a:.9f}',f'{b:.9f}',f'{c:.9f}',int(d),rows[j]['candidate_id'],Path(m.filename).name) for a,b,c,d,j in zip(x[sel],y[sel],zz,cls,ix))
   if i%50==0:print(f'{i}/{len(members)} samples; {sum(counts.values()):,} points',flush=True)
 with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as zo:
  zo.write(fp,'points.csv');zo.write(root/'remaining_locations.csv','remaining_locations.csv');zo.writestr('summary.json',json.dumps({'source':src.name,'radius_m':radius,'class_counts':dict(counts),'nearest_candidate_counts':dict(targets),'targets_without_nearest_points':[r['candidate_id'] for r in rows if not targets[r['candidate_id']]],'total_points':sum(counts.values())},indent=2))
print(f'DONE: {target} | {sum(counts.values()):,} points')
