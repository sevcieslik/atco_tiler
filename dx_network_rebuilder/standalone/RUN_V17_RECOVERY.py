import argparse, json, os, subprocess, sys, zipfile
from datetime import datetime
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('input',type=Path);p.add_argument('--root',type=Path,default=Path(r'D:\ATCO'));a=p.parse_args(); root=a.root.resolve(); home=Path(__file__).resolve().parent; stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f'); out=root/f'ATCO_V17_CANDIDATE_{stamp}'; evidence=root/f'ATCO_V17_EVIDENCE_{stamp}';evidence.mkdir();
with zipfile.ZipFile(a.input) as z:
 for n in z.namelist():
  target=(evidence/n).resolve();assert target.is_relative_to(evidence.resolve()),n
 z.extractall(evidence)
subprocess.run([sys.executable,str(home/'recover.py'),'--evidence',str(evidence),'--baseline-root',str(root),'--out',str(out),'--local-layout'],check=True)
for run in json.loads((evidence/'batch_manifest.json').read_text())['runs']:
 folder=out/run['run'];env=dict(os.environ,ATCO_RUN=str(folder),ATCO_EXPORT_NAME='Operator_QA_v17'); subprocess.run([sys.executable,str(home/'export_v17.py')],env=env,check=True)
print('DONE:',out)
