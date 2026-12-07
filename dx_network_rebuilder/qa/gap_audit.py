import geopandas as g,pandas as pd,numpy as np,shapely as sh,sys
from pathlib import Path
from shapely.strtree import STRtree
ROOT=Path(sys.argv[1]); OUT=Path(sys.argv[2]); tab=pd.read_csv(OUT/'circuit_qa.csv'); top=[]
labels=['ASSIGNED_DXF_20M','UNRESOLVED_DXF_20M','SERVICE_DXF_20M','OTHER_OR_UNATTRIBUTED_DXF_20M','NO_DXF_20M']
def parts(geom):
 for x in sh.get_parts(geom):
  if x.geom_type=='LineString' and x.length>1e-7:yield x
  elif x.geom_type in ('MultiLineString','GeometryCollection'):yield from parts(x)
for folder in sorted(ROOT.glob('*_Operator_QA')):
 k=int(folder.name.split('_')[0]); p=next(folder.glob('*.gpkg')); s=g.read_file(p,layer='01_centrelines_working'); w=g.read_file(p,layer='03_wires_all'); old=g.read_file(p,layer='09_original_centrelines'); rows=[]; assigned=w.qa_status.isin(['ASSIGNED','ASSIGNED_INFERRED']); svc=w.qa_status.eq('SERVICE_CONNECTION')
 for c in s.circuit.unique():
  own=w.circuit==c; arrays=[sh.force_2d(w[m].geometry.array) for m in [own&assigned,own&~assigned&~svc,own&svc,~own]]; trees=[STRtree(a) for a in arrays]; orig=sh.union_all(old[old.circuit==c].geometry.array); diff=orig.difference(sh.union_all(s[s.circuit==c].geometry.array).buffer(5)); sums=np.zeros(5)
  for i,line in enumerate(parts(diff)):
   if line.length<.05:continue
   rest=line; segsum=np.zeros(5); gid=f'C{k}-{c}-{i+1}'
   for j,(a,tr) in enumerate(zip(arrays,trees)):
    if rest.is_empty:break
    ids=tr.query(rest,predicate='dwithin',distance=20)
    if not len(ids):continue
    buf=sh.union_all(sh.buffer(a[ids],20)); got=rest.intersection(buf); rest=rest.difference(buf); segsum[j]=got.length
    for piece in parts(got):rows.append(dict(cluster=k,circuit=c,gap_id=gid,category=labels[j],length_m=piece.length,geometry=piece))
   segsum[4]=rest.length
   for piece in parts(rest):rows.append(dict(cluster=k,circuit=c,gap_id=gid,category=labels[4],length_m=piece.length,geometry=piece))
   assert abs(sum(segsum)-line.length)<.001,(gid,segsum,line.length)
   sums+=segsum
   if line.length>=100:top.append(dict(cluster=k,circuit=c,gap_id=gid,length_m=line.length,**{l.lower()+'_m':v for l,v in zip(labels,segsum)},x=line.interpolate(.5,normalized=True).x,y=line.interpolate(.5,normalized=True).y))
  for l,v in zip(labels,sums):tab.loc[(tab.cluster==k)&(tab.circuit==c),l.lower()+'_km']=v/1000
  print(k,c,np.round(sums/1000,3),flush=True)
 f=OUT/f'C{k}_gap_classification.gpkg';f.unlink(missing_ok=True);g.GeoDataFrame(rows,crs=s.crs).to_file(f,layer='alignment_gap_segments',driver='GPKG',index=False)
tab.to_csv(OUT/'circuit_qa.csv',index=False);pd.DataFrame(top).sort_values('length_m',ascending=False).to_csv(OUT/'gap_priority_100m.csv',index=False)
