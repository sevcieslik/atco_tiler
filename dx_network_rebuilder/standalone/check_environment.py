"""Check the local runtime and exercise the binary dependencies before processing."""
import argparse
import hashlib
import importlib.metadata as md
import json
from pathlib import Path
import struct
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
STAMP = ROOT / ".runtime" / "environment_ok.json"

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()
    if sys.version_info[:3] != (3, 12, 10) or struct.calcsize("P") != 8:
        raise RuntimeError("Expected private Python 3.12.10 x64")
    if Path(sys.prefix).resolve() != (ROOT / ".runtime" / "venv").resolve():
        raise RuntimeError("Not running inside the private environment")
    import ezdxf, geopandas, shapely, scipy, laspy, lazrs, shapefile, numpy, pandas, pyproj, pyogrio
    from packaging.requirements import Requirement
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        requirement = Requirement(line)
        actual = md.version(requirement.name)
        if actual not in requirement.specifier:
            raise RuntimeError(f"Dependency mismatch: {requirement.name} {actual}; expected {requirement.specifier}")
    state = {
        "python": sys.version,
        "requirements_sha256": hashlib.sha256((ROOT / "requirements.txt").read_bytes()).hexdigest(),
        "check_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "packages": sorted((d.metadata["Name"], d.version) for d in md.distributions()),
    }
    if args.quick:
        if not STAMP.exists() or json.loads(STAMP.read_text()) != json.loads(json.dumps(state)):
            raise RuntimeError("Environment needs full setup verification")
        return
    from scipy.spatial import cKDTree
    from shapely.geometry import Point
    with tempfile.TemporaryDirectory(prefix="atco_check_") as folder:
        folder = Path(folder)
        las = laspy.create(point_format=3, file_version="1.2")
        las.x = [100.0, 101.0]; las.y = [200.0, 201.0]; las.z = [10.0, 11.0]
        las.classification = [2, 21]
        laz = folder / "test.laz"; las.write(laz)
        assert list(laspy.read(laz).classification) == [2, 21]
        assert cKDTree([[0, 0], [1, 1]]).query([0, 0])[1] == 0
        gdf = geopandas.GeoDataFrame({"UID": [1]}, geometry=[Point(100, 200, 10)], crs="EPSG:2955")
        for name, driver in [("test.shp", "ESRI Shapefile"), ("test.gpkg", "GPKG")]:
            dst = folder / name; gdf.to_file(dst, driver=driver, index=False, engine="pyogrio")
            back = geopandas.read_file(dst, engine="pyogrio")
            assert back.geometry.iloc[0].has_z and back.geometry.iloc[0].z == 10 and back.UID.iloc[0] == 1
        doc = ezdxf.new(); doc.modelspace().add_line((0, 0, 1), (1, 1, 2)); doc.saveas(folder / "test.dxf")
        assert len(ezdxf.readfile(folder / "test.dxf").modelspace()) == 1
    STAMP.write_text(json.dumps(state, indent=2))
    print("PASS: local Python, pinned dependencies, LAZ, GIS, DXF and spatial index")

if __name__ == "__main__":
    main()
