"""Extract only relevant classes from existing sampler ZIP; no network drive access."""
import sys, zipfile, io, csv, json, tempfile, shutil
from pathlib import Path
from collections import Counter
import numpy as np
import laspy
CLASSES=(93,99,101,106,112,113,121)

def main():
    root=Path(__file__).resolve().parent
    if len(sys.argv)>1:
        source=Path(sys.argv[1].strip('"'))
    else:
        candidates=sorted(root.glob('ATCO_C7_Sample_*.zip'), key=lambda p:p.stat().st_mtime, reverse=True)
        if not candidates: source=Path(input('Path to existing ATCO_C7_Sample ZIP: ').strip().strip('"'))
        else: source=candidates[0]
    if not source.is_file(): raise FileNotFoundError(source)
    # Explicit output for orchestration; standalone defaults alongside source.
    target=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else source.resolve().with_name(source.stem+'_FEATURE_XYZ.zip')
    if target == source.resolve(): raise ValueError('Output must not overwrite source ZIP')
    target.parent.mkdir(parents=True,exist_ok=True)
    counts=Counter()
    with zipfile.ZipFile(source) as zin, tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        members=[m for m in zin.infolist() if not m.is_dir() and m.filename.lower().endswith(('.las','.laz'))]
        if not members: raise ValueError('No LAS/LAZ files in source ZIP')
        # Separate CSVs permit fast reads; preserve source tile and all XYZ, no deduplication.
        from contextlib import ExitStack
        with ExitStack() as stack:
            outputs={c:stack.enter_context((tmp/f'class_{c}.csv').open('w',newline='',encoding='utf-8')) for c in CLASSES}
            for f in outputs.values(): f.write('x,y,z,source_sample\n')
            for i,m in enumerate(members,1):
                with laspy.open(io.BytesIO(zin.read(m))) as reader:
                    for pts in reader.chunk_iterator(500_000):
                        cls=np.asarray(pts.classification)
                        for c in CLASSES:
                            sel=cls==c; n=int(sel.sum())
                            if not n: continue
                            xyz=np.column_stack((np.asarray(pts.x)[sel],np.asarray(pts.y)[sel],np.asarray(pts.z)[sel]))
                            # nine decimals preserves usual LAS coordinate precision
                            outputs[c].writelines(f'{x:.9f},{y:.9f},{z:.9f},{Path(m.filename).name}\n' for x,y,z in xyz)
                            counts[c]+=n
                if i%25==0 or i==len(members): print(f'{i}/{len(members)} samples | {sum(counts.values()):,} selected points',flush=True)
        expected={}
        if 'classification_counts.csv' in zin.namelist():
            expected={int(r['class']):int(r['points']) for r in csv.DictReader(io.StringIO(zin.read('classification_counts.csv').decode('utf-8-sig')))}
            for c in CLASSES:
                if counts[c]!=expected.get(c,0): raise RuntimeError(f'Class {c}: extracted {counts[c]}, expected {expected.get(c,0)}')
        (tmp/'extraction_summary.json').write_text(json.dumps({'source':source.name,'files_read':len(members),'counts':{c:counts[c] for c in CLASSES},'expected_counts_checked':bool(expected),'coordinate_transform':False,'deduplicated':False},indent=2))
        partial=target.with_suffix('.tmp')
        with zipfile.ZipFile(partial,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as zout:
            for p in sorted(tmp.iterdir()): zout.write(p,p.name)
            for name in ('summary.json','classification_counts.csv','tile_manifest.csv'):
                if name in zin.namelist(): zout.writestr('original_'+name,zin.read(name))
        partial.replace(target)
    print(f'\nDONE: {target}\n{target.stat().st_size/1024**2:.2f} MiB')
if __name__=='__main__': main()
