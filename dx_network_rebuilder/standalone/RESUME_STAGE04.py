"""Resume failed ATCO runs from completed Stage 03 and targeted extraction."""
import os, sys, subprocess, json, zipfile
from pathlib import Path
from datetime import datetime
HERE=Path(__file__).resolve().parent

def resume(root):
    root=root.resolve()
    if (root/'SUCCESS.txt').exists() or (root/'Operator_QA.zip').exists():
        raise ValueError(f'Already completed: {root}. Will not overwrite.')
    for name in ('run_config.json','C7_v03/C7_Recovery_QA.gpkg','ATCO_C7_Targeted_QA_XYZ.zip'):
        if not (root/name).is_file(): raise FileNotFoundError(root/name)
    cfg=json.loads((root/'run_config.json').read_text())
    if not Path(cfg['dxf']).is_file(): raise FileNotFoundError(cfg['dxf'])
    with zipfile.ZipFile(root/'ATCO_C7_Targeted_QA_XYZ.zip') as z:
        if 'points.csv' not in z.namelist() or z.testzip() is not None: raise ValueError('Invalid targeted ZIP')
    ts=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backup=root/f'pre_resume_{ts}';backup.mkdir()
    for name in ('C7_v04','Operator_QA','FAILED.txt'):
        p=root/name
        if p.exists():p.rename(backup/name)
    (root/'C7_v04').mkdir()
    env={**os.environ,'ATCO_RUN':str(root),'PYTHONUNBUFFERED':'1'}
    env.pop('ATCO_EXPORT_NAME',None)
    try:
        with (root/f'resume_{ts}.log').open('w',encoding='utf-8') as f:
            for step in ('stage04.py','export.py'):
                print(f'=== {root.name}: {step} ===',flush=True)
                proc=subprocess.Popen([sys.executable,str(HERE/'engine'/step)],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
                for line in proc.stdout:
                    print(line,end='',flush=True);f.write(line);f.flush()
                if proc.wait():raise RuntimeError(f'{step} failed: see {f.name}')
        with zipfile.ZipFile(root/'Operator_QA.zip') as z:
            if z.testzip() is not None:raise ValueError('Export ZIP failed integrity test')
        with zipfile.ZipFile(root/'Operator_QA.zip','a',zipfile.ZIP_DEFLATED) as z:
            z.write(root/'C7_v04/service_removed_spans.csv','service_removed_spans.csv')
        (root/'SUCCESS.txt').write_text('Operator QA only. Resumed Stage 04 with v1.6.\n')
        print('DONE:',root/'Operator_QA.zip',flush=True)
    except Exception as e:
        (root/'FAILED.txt').write_text(repr(e));raise

if __name__=='__main__':
    if len(sys.argv)<2:sys.exit('Provide one or more failed run folders.')
    failed=False
    for arg in sys.argv[1:]:
        try:resume(Path(arg))
        except Exception as e:print('FAILED:',arg,repr(e),flush=True);failed=True
    sys.exit(int(failed))
