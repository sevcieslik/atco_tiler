"""Read explicitly selected Product 05 directories; stage only local copies."""
import csv
import shutil
from pathlib import Path


def selected_dirs(manifest, cluster):
    with manifest.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if not {'cluster', 'coverage_path'}.issubset(reader.fieldnames or []):
            raise ValueError('Circuit map requires CSV columns cluster,coverage_path')
        rows = list(reader)
    dirs = []
    for r in rows:
        if (r.get('cluster') or '').strip() != str(cluster):
            continue
        value = (r.get('coverage_path') or '').strip()
        if not value:
            raise ValueError(f'Empty coverage_path for cluster {cluster}')
        p = Path(value)
        if not p.is_absolute():
            p = manifest.parent / p
        p = p.resolve()
        if not p.is_dir():
            raise ValueError(f'Circuit Product 05 folder not found: {p}')
        if p in dirs:
            raise ValueError(f'Duplicate Product 05 folder in map: {p}')
        dirs.append(p)
    if not dirs:
        raise ValueError(f'No circuit Product 05 folders mapped to cluster {cluster}')
    return dirs


def stage_circuit_map(manifest, cluster, root):
    folders = selected_dirs(manifest, cluster)
    records = []
    seen = {}
    for folder in folders:
        lines = sorted(folder.rglob('*_Lines.shp'))
        if not lines:
            raise ValueError(f'No _Lines.shp in selected Product 05: {folder}')
        for line in lines:
            name = line.name[:-10]
            key = name.casefold()
            if key in seen:
                raise ValueError(f'Duplicate circuit name/version: {line} vs {seen[key]}')
            seen[key] = line
            required = [line.parent / (name + suffix) for suffix in (
                '_Lines.shp', '_Lines.shx', '_Lines.dbf', '_Lines.prj',
                '_Polygon.shp', '_Polygon.shx', '_Polygon.dbf', '_Polygon.prj',
                '_Structure_Locations.csv')]
            missing = [str(p) for p in required if not p.is_file()]
            if missing:
                raise ValueError('Incomplete Product 05 for ' + name + ': ' + '; '.join(missing))
            optional = [line.parent / (name + suffix) for suffix in ('_Lines.cpg', '_Polygon.cpg')]
            records.append((name, line, required + [p for p in optional if p.is_file()]))
    dest = root / 'coverage_input'
    dest.mkdir()
    for name, line, paths in records:
        for p in paths:
            shutil.copy2(p, dest / p.name)
    with (root / 'coverage_sources.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['cluster', 'circuit', 'source_lines', 'source_polygon', 'source_structure_locations'])
        for name, line, paths in records:
            w.writerow([cluster, name, line, line.parent / (name + '_Polygon.shp'), line.parent / (name + '_Structure_Locations.csv')])
    print(f'Product 05: staged {len(records)} circuits from {len(folders)} explicitly selected folders', flush=True)
    return dest
