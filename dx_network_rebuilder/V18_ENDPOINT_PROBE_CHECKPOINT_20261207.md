# v1.8 endpoint evidence probe (2026-12-07)

Status: diagnostic checkpoint, not recovery release. Parent: v1.7 candidate.

The private v1.7 delta was used to build a residual-only endpoint inventory. The public repository deliberately omits client geometry, identifiers, paths, fingerprints and per-location results.

- Preserve all previously recovered assignments, structure and span UIDs, service exclusions and the approved benchmark.
- Group unassigned endpoint sides by existing candidate ID; keep ungrouped sides separate. A candidate group is a review unit, not proof of a pole.
- A same-circuit v1.7 recovered endpoint within 0.3 m XYZ is a review witness only; not an automatic assignment. The test does not inspect all baseline assigned wires.
- Optional existing recovery-input ZIP adds nearest measured base/top, shaft and conductor class evidence at actual original endpoints. Require archive SHA256 from handover and original XYZ equality. Do not sample LiDAR or change any products.
- Separate scope and intermediate/same-node cases. No blanket tolerance increase, synthetic pole, source geometry split or release.
- Run in existing Python environment:
  python probe_v18.py --handover <local-private-handover.zip> --cache <existing-private-recovery-input.zip>
  Omit --cache for delta-only report. New timestamped folder and ZIP; existing folders are not overwritten. Output is private.
- Delta-only mode executed on the private handover; actual cache was not available in this session. Cache mode requires local evidence. The full v1.7 candidate products are required for subsequent additive recovery and UID/geometry regression.

Next: inspect group evidence, resolve real structures or defensible attachment links, and create a new candidate only after topology, source completeness and regression checks. Do not change existing outputs or rerun sampling.
