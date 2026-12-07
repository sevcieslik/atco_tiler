"""Conservative DX layer discovery. Never infer DX from geometry alone."""
import collections
import re
import ezdxf

WIRE_TYPES = {'LINE', 'POLYLINE', 'LWPOLYLINE'}

def norm(name):
    return re.sub(r'[^a-z0-9]+', '', name.casefold())

# Common CAD variants including the spelling used by the accepted C7 DXF.
ALIASES = {norm(f'{prefix} {suffix}') for prefix in ('Distribution', 'Distrubution', 'Distribuition', 'DX') for suffix in ('', 'Line', 'Lines', 'Wire', 'Wires', 'Conductor', 'Conductors', 'Mainline', 'Mainline Wire', 'Mainline Wires', 'Mainline Conductor', 'Mainline Conductors')}

def inventory(doc):
    counts = collections.defaultdict(collections.Counter)
    for e in doc.modelspace():
        counts[e.dxf.layer][e.dxftype()] += 1
    return {name: dict(sorted(types.items())) for name, types in sorted(counts.items())}

def resolve(doc, requested='auto'):
    inv = inventory(doc)
    populated = [n for n, t in inv.items() if sum(t.get(k, 0) for k in WIRE_TYPES)]
    requested = (requested or 'auto').strip()
    if requested.casefold() != 'auto':
        exact = [n for n in populated if n.casefold() == requested.casefold()]
        if len(exact) == 1:
            return exact[0], inv
        raise ValueError(f'Explicit wire_layer {requested!r} not found with supported modelspace wires; layers={inv}')
    candidates = [n for n in populated if norm(n) in ALIASES]
    if len(candidates) == 1:
        return candidates[0], inv
    raise ValueError(f'Expected one recognised DX layer, found {candidates}. Set wire_layer explicitly in manifest after reviewing layer inventory: {inv}')
