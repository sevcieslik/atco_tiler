"""Re-export an existing successful run without sampling or rebuilding."""
import argparse, os, subprocess, sys
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('run_folder',type=Path);a=p.parse_args();root=a.run_folder.resolve()
if root.drive.upper()=='W:':p.error('Use local run folder')
for name in ['run_config.json','C7_v04/C7_QA_v04.gpkg','C7_v04/summary.json','C7_v04/location_QA.csv','C7_v04/unresolved_wires.csv','C7_v04/service_connections.csv']:
 if not (root/name).is_file():p.error(f'Missing {name}')
name='Operator_QA_v13'
if (root/name).exists() or (root/(name+'.zip')).exists():p.error('v1.3 export already exists; move it before retrying')
subprocess.run([sys.executable,str(Path(__file__).resolve().parent/'engine/export.py')],env={**os.environ,'ATCO_RUN':str(root),'ATCO_EXPORT_NAME':name},check=True)
print('DONE:',root/(name+'.zip'),flush=True)
