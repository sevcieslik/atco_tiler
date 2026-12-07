# DX Network Rebuilder — v1.7 candidate checkpoint (2026-12-07)
Independent of the reTiler. Reconstruct 2D centrelines, PointZ structures and PolyLineZ wires from original CAD, coverage and classified point-cloud evidence. This folder contains the generic standalone v1.6 pipeline and additive v1.7 recovery stage, not client data or an approved production release.

## Reproduce a run
Install the standalone Python environment using `standalone/SETUP.bat` or the pinned `requirements.txt` in an approved existing environment. Run from `standalone`:

```powershell
python run.py --cluster 1 --dxf "C:\data\example.dxf" --coverage "C:\data\coverage" --sample-zip "C:\cache\sample.zip" --out "C:\runs"
```
Use `--lidar` only if no matching cache is available, or use `--features` and matching `--targeted` for replay. `--coverage` accepts a folder, zip or mapping CSV with the required matching Lines, Polygon and Structure_Locations inputs. For Product05 mapping supply `--register` and `--root` explicitly. `RUN.bat`, `RUN_BATCH.bat`, `RESUME_STAGE04.bat` and `REEXPORT.bat` are available. Legacy folder names C7_v02/v03/v04 are internal names, not cluster labels.

For additive recovery of completed runs, do not rerun sampling. Provide explicit run folder names to `PREPARE_V17_RECOVERY.py` via repeated `--run` and a local `--root`. Then invoke `python RUN_V17_RECOVERY.py <evidence.zip> --root <local-run-root>`. Recovered products are written to new timestamped folders. No writes to source data. Read the original local project checkpoint for exact fixture paths, approved overrides, and evidence. `verify_v17.py` compares baseline vs candidate exports. QA scripts in `qa/` use extracted Operator_QA folders; review their arguments before use.

## Publication boundary
This public-safe copy omits all client-specific inputs, circuit registers, file fingerprints, manually reviewed benchmark mappings, precise results and internal network paths. Generic code is based on the original local v1.6 and v1.7 sources with configuration changes only for publication: explicit source paths, generic tags, no reviewed fixture overrides, explicit recovery run list, generic QA paths. Use the exact local checkpoint for the accepted benchmark; do not use this public variant to replace it. Syntax checked, not replay-tested after anonymization. v1.7 remains an independent candidate stage, not yet integrated into the full standalone workflow. Do not publish products without operator and contractual QA.
