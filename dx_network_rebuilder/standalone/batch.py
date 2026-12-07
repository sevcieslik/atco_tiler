"""Sequential DX batch with DXF inventory and per-cluster preflight."""
import argparse,csv,subprocess,sys,json
from pathlib import Path
from datetime import datetime
import ezdxf
from dxf_layers import inventory,resolve

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('manifest',type=Path);p.add_argument('--out',type=Path,required=True);p.add_argument('--preflight-only',action='store_true');a=p.parse_args();out=a.out.resolve()
 if out.drive.upper()=='W:':p.error('Use local output')
 with a.manifest.open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f))
 if not rows:p.error('Empty manifest')
 if any(any(not (r.get(k) or '').strip() for k in ('cluster','dxf','coverage')) for r in rows):p.error('Required CSV columns: cluster,dxf,coverage; all rows must be populated')
 out.mkdir(parents=True,exist_ok=True);report=out/f'batch_{datetime.now():%Y%m%d_%H%M%S_%f}';report.mkdir();failed=False;checks=[]
 print('DXF preflight: inspecting all clusters before LiDAR sampling',flush=True)
 for i,r in enumerate(rows,1):
  layer='';err='';inv={}
  try:
   if not Path(r['dxf']).is_file():raise ValueError('Missing DXF')
   doc=ezdxf.readfile(r['dxf']);inv=inventory(doc)
   layer,_=resolve(doc,r.get('wire_layer') or 'auto');del doc
   if not Path(r['coverage']).exists():raise ValueError('Missing Product 05')
   if r.get('sample_zip') and not Path(r['sample_zip']).is_file():raise ValueError('Missing sample ZIP')
   if r.get('lidar') and not r.get('sample_zip') and not Path(r['lidar']).is_dir():raise ValueError('Missing LiDAR directory')
  except Exception as exc:err=str(exc)
  (report/f'{i:03}_dxf_layers.json').write_text(json.dumps(inv,indent=2),encoding='utf-8')
  checks.append((layer,err));print(f'Cluster {r["cluster"]}: '+(f'BLOCKED: {err}' if err else f'READY | {layer}'),flush=True)
 with (report/'dxf_preflight.csv').open('w',newline='',encoding='utf-8-sig') as f:
  w=csv.writer(f);w.writerow(['cluster','wire_layer','status','detail','dxf']);w.writerows((r['cluster'],layer,'BLOCKED' if err else 'READY',err,r['dxf']) for r,(layer,err) in zip(rows,checks))
 if a.preflight_only:
  print('Preflight report:',report,flush=True);return int(any(err for _,err in checks))
 with (report/'status.csv').open('w',newline='',encoding='utf-8') as f:
  w=csv.writer(f);w.writerow(['cluster','status','exit_code','log']);f.flush()
  for i,(r,(layer,err)) in enumerate(zip(rows,checks),1):
   log=report/f'{i:03}_run.log'
   if err:
    log.write_text(err+'\n',encoding='utf-8');w.writerow([r['cluster'],'SKIPPED_PREFLIGHT',1,str(log)]);f.flush();failed=True;continue
   cmd=[sys.executable,str(Path(__file__).resolve().parent/'run.py'),'--cluster',r['cluster'],'--dxf',r['dxf'],'--coverage',r['coverage'],'--out',str(out),'--wire-layer',layer]
   for key,opt in [('lidar','--lidar'),('sample_zip','--sample-zip')]:
    if (r.get(key) or '').strip():cmd.extend([opt,r[key]])
   print(f'[{i}/{len(rows)}] Cluster {r["cluster"]}: {log}',flush=True)
   with log.open('w',encoding='utf-8') as lf:rc=subprocess.run(cmd,stdout=lf,stderr=subprocess.STDOUT).returncode
   w.writerow([r['cluster'],'FAILED' if rc else 'SUCCESS',rc,str(log)]);f.flush();failed|=bool(rc)
 print('Batch report:',report,flush=True);return int(failed)
if __name__=='__main__':sys.exit(main())
