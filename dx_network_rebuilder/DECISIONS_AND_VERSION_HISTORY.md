# Decisions and version history
- v0.1: initial source-CSV network; insufficient topology accuracy. Do not revert to CSV-only graph.
- v0.2–0.4: measured POA and CAD based assignment, reviewed local recovery and an accepted benchmark. Keep benchmark immutable.
- v1.0–1.2: standalone replay, private Python setup, extraction fix and reuse of matching sampling cache.
- v1.3: common span UID, two-decimal elevation attributes, 1 m maximum 3D wire vertex spacing, original vertex preservation, separate export and batch.
- v1.4: circuit-level coverage mapping, explicit source version selection and checks.
- v1.5: exact DX layer detection and per-cluster preflight. No unrelated TX/underbuild fallback.
- v1.6: strict building footprint rule applied to already assigned wires; recompute wire counts and remove spans only if unsupported. Resume Stage04 + export without resampling. Keep original CAD XYZ, prior valid topology and source data read-only.
- v1.7 candidate: separate recovery stage from completed v1.6 results and local evidence. Measured-pair and local attachment recovery with unique competing-pole margins, class evidence and scope/geometry checks. No global tolerance increase, no unsupported synthetic poles. Preserve existing UIDs and geometry, append recovered spans. Recovered records remain review candidates. Regression verified on the original local dataset; anonymized distribution not replay-tested.

## Rules retained
Endpoint strictly within a supported building polygon is a service connection, with no extra buffer; exclude from mainline, keep in QA. No invented spans simply to improve alignment coverage. Use measured base/top and shaft evidence; where continuity inference is allowed, require local ground and conductor evidence and distinct valid edges. One span per valid pair/circuit, base XY endpoints, no overlap beyond tolerance. Common Span_UID between line and wire; 2 decimals for heights in DBF; <=1 m 3D spacing through linear interpolation; preserve original sag and XYZ. Treat source CAD reconciliation and mainline completeness as distinct tests. Missing source, ambiguous attribution and insufficient evidence remain QA/HOLD, not automatically forced assignments.
