"""Read-only v1.8 endpoint evidence probe; no new LiDAR sampling or product changes."""
import argparse, collections, hashlib, json, tempfile, zipfile
from pathlib import Path
from datetime import datetime
import geopandas as g
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from shapely.geometry import Point


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1048576), b''): h.update(b)
    return h.hexdigest()


def unique(z, suffix):
    matches = [n for n in z.namelist() if n.endswith(suffix)]
    if len(matches) != 1: raise ValueError(f'Expected exactly one {suffix}: {matches}')
    return matches[0]


def read_layer(z, member, layer, tmp):
    p = Path(tmp) / Path(member).name
    p.write_bytes(z.read(member))
    return g.read_file(p, layer=layer).fillna({'circuit':'','node_a':'','node_b':'','candidate_a':'','candidate_b':''})


def table(z, name):
    with z.open(name) as f: return pd.read_csv(f)


def xyz(a):
    v = a[['x','y','z']].to_numpy(dtype=float)
    if not np.isfinite(v).all(): raise ValueError('Nonfinite cache coordinates')
    return v


def probe(handover, cache, out):
    out.mkdir(parents=True, exist_ok=False)
    rows, groups, points = [], [], []
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(handover) as hz:
        prefix = 'history/v1.7/evidence/'
        d = table(hz, unique(hz, prefix+'remaining_wires.csv')).fillna('')
        loc = table(hz, unique(hz, 'history/mass_qa/location_qa.csv'))
        if d.duplicated(['cluster','handle']).any() or 7 in set(d.cluster): raise ValueError('Duplicate handles or accepted benchmark present')
        if not set(d.reason) <= {'ENDPOINT_HOLD','INTERMEDIATE_OR_SAME_STRUCTURE_REVIEW','INTERMEDIATE_TOP','SCOPE_AMBIGUITY'}: raise ValueError('Unexpected hold type')
        cache_runs = {}
        cz = zipfile.ZipFile(cache) if cache else None
        try:
            if cz:
                artifacts = table(hz, unique(hz, 'ARTIFACTS_SHA256.csv'))
                fingerprints = artifacts.loc[artifacts.file.str.contains('RECOVERY_INPUT'), 'sha256'].tolist()
                if sha(cache) not in fingerprints: raise ValueError('Cache archive fingerprint mismatch')
                manifest = json.loads(cz.read(unique(cz, 'batch_manifest.json')))
                if not manifest['complete'] or manifest['failures']: raise ValueError('Incomplete cached evidence')
                cache_runs = {int(r['cluster']):r for r in manifest['runs']}
                if set(cache_runs) != set(d.cluster): raise ValueError('Cache cluster set mismatch')
            for c in sorted(d.cluster.unique()):
                ds = d[d.cluster==c].set_index('handle')
                member = unique(hz, prefix+f'C{c}_v17_delta.gpkg')
                u = read_layer(hz, member, '05_wires_unresolved', tmp)
                a = read_layer(hz, member, '14_v17_recovered_wires', tmp)
                if not u.handle.is_unique or set(u.handle)!=set(ds.index): raise ValueError('Residual handle mismatch')
                eps, witnesses = [], []
                for r in a.itertuples():
                    for side, v in zip('ab',(r.geometry.coords[0],r.geometry.coords[-1])):
                        eps.append(v); witnesses.append((r.circuit, getattr(r,'node_'+side), r.handle))
                tree = cKDTree(eps) if eps else None
                buckets = collections.defaultdict(list)
                li = loc[loc.cluster==c].set_index('candidate_id')
                if not li.index.is_unique: raise ValueError('Duplicate historical candidate ID')
                arrays, trees = {}, {}
                if cz:
                    run = cache_runs[c]['run']; cached = read_layer(cz, unique(cz, run+'/unresolved.gpkg'),'unresolved_wires',tmp).set_index('handle')
                    for r in u.itertuples():
                        if r.handle not in cached.index or not np.array_equal(np.array(r.geometry.coords),np.array(cached.loc[r.handle].geometry.coords)): raise ValueError('Cached original XYZ mismatch')
                    for cl in (113,121,101,99):
                        arrays[cl] = xyz(table(cz, unique(cz,run+f'/class_{cl}.csv')))
                        trees[cl] = cKDTree(arrays[cl][:,:2] if cl!=99 else arrays[cl])
                for r in u.itertuples():
                    dr=ds.loc[r.handle]
                    if dr.reason!='ENDPOINT_HOLD': continue
                    for side,v in zip('ab',(r.geometry.coords[0],r.geometry.coords[-1])):
                        if dr['node_'+side]: continue
                        v=np.asarray(v); cand=getattr(r,'candidate_'+side) or ''
                        key=cand or f'NO_ID:{r.handle}:{side}'
                        ids=tree.query_ball_point(v,.3) if tree else []
                        ns=sorted({witnesses[i][1] for i in ids if witnesses[i][0]==r.circuit and witnesses[i][1]})
                        other='b' if side=='a' else 'a'
                        row=dict(cluster=int(c),group=key,handle=r.handle,circuit=r.circuit,side=side,reason=dr['reason_'+side],other_node=dr['node_'+other],x=v[0],y=v[1],z=v[2],delta_witness_nodes=';'.join(ns),delta_witness_count=len(ns))
                        if cz:
                            for cl in (113,121):
                                near=sorted((float(np.linalg.norm(arrays[cl][i,:2]-v[:2])),i) for i in trees[cl].query_ball_point(v[:2],8))
                                row[f'class{cl}_n_8m']=len(near)
                                if near:
                                    dist,i=near[0]; row.update({f'class{cl}_nearest_xy_m':dist,f'class{cl}_nearest_dz_m':float(arrays[cl][i,2]-v[2]),f'class{cl}_nearest_row':int(i+1),f'class{cl}_competitor_margin_m':near[1][0]-dist if len(near)>1 else None})
                            p=arrays[101][trees[101].query_ball_point(v[:2],2.5)]; p=np.unique(p,axis=0)
                            row['class101_n_2_5m']=len(p);row['class101_z_range_m']=float(np.ptp(p[:,2])) if len(p) else None
                            row['class99_nearest_xyz_m']=float(trees[99].query(v)[0]) if len(arrays[99]) else None
                        rows.append(row); buckets[key].append(row)
                for key, rr in sorted(buckets.items()):
                    v=np.array([[r[k] for k in ('x','y','z')] for r in rr]); mid=np.median(v,axis=0)
                    historical=li.loc[key].to_dict() if key in li.index else {}
                    group=dict(cluster=int(c),group=key,endpoint_n=len(rr),wire_n=len({r['handle'] for r in rr}),circuits=';'.join(sorted({r['circuit'] for r in rr})),handles=';'.join(sorted({r['handle'] for r in rr})),reasons=';'.join(sorted({r['reason'] for r in rr})),other_nodes=';'.join(sorted({r['other_node'] for r in rr if r['other_node']})),x=mid[0],y=mid[1],z=mid[2],max_xy_offset_m=float(np.max(np.linalg.norm(v[:,:2]-mid[:2],axis=1))),z_range_m=float(np.ptp(v[:,2])),witness_endpoint_n=sum(r['delta_witness_count']==1 for r in rr),**{'historical_'+k:historical[k] for k in historical if k!='cluster'})
                    groups.append(group); points.append((group,Point(mid),u.crs))
        finally:
            if cz: cz.close()
    pd.DataFrame(rows).to_csv(out/'endpoint_evidence.csv',index=False)
    pd.DataFrame(groups).to_csv(out/'endpoint_groups.csv',index=False)
    # Keep per-cluster CRS; never combine differently projected datasets.
    for c in sorted(d.cluster.unique()):
        pp=[(r,p,crs) for r,p,crs in points if r['cluster']==c]
        if pp: g.GeoDataFrame([r for r,p,crs in pp],geometry=[p for r,p,crs in pp],crs=pp[0][2]).to_file(out/f'C{c}_endpoint_groups.gpkg',layer='endpoint_groups',index=False)
    summary={'version':'1.8-probe','mode':'cache_evidence' if cache else 'delta_only','residual_wires':len(d),'hold_reasons':d.reason.value_counts().to_dict(),'missing_endpoint_sides':len(rows),'candidate_groups':len(groups),'multi_endpoint_groups':sum(r['endpoint_n']>1 for r in groups),'no_id_groups':sum(r['group'].startswith('NO_ID:') for r in groups),'unique_delta_witness_sides':sum(r['delta_witness_count']==1 for r in rows),'automatic_assignments':0,'note':'Review evidence only. Historical candidate IDs may represent multiple attachments. No structures, wires, spans, or UIDs are edited.'}
    (out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--handover',type=Path,required=True);p.add_argument('--cache',type=Path);p.add_argument('--out',type=Path);a=p.parse_args()
    out=a.out or a.handover.resolve().parent/('ATCO_V18_PROBE_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    # Explicit local paths only; prohibit W: and UNC, including output.
    for v in (a.handover,a.cache,out):
        if v and (str(v.resolve()).upper().startswith('W:') or str(v.resolve()).startswith(('\\\\','//'))):p.error('Local paths only; W: and UNC prohibited')
    probe(a.handover,a.cache,out)
    with zipfile.ZipFile(str(out)+'.zip','x',zipfile.ZIP_DEFLATED) as z:
        for f in sorted(out.iterdir()):z.write(f,f.name)
