# Protocol

## Temporal boundary

- Declare non-overlapping Train, Valid, and OOS or holdout ranges before computation.
- Estimate preprocessing, structure, parameters, representatives, and model state only from the ranges allowed by the declared workflow.
- Freeze the selection or model decision before sealed OOS or holdout access.

## Input audit

- Validate schema, primary keys, factor identifiers, date ordering, universe membership, finite values, and duplicate handling.
- Record the complete candidate manifest and SHA256 receipts before any filtering.
- Reject ambiguous time semantics rather than guessing whether a timestamp is an observation, availability, signal, or execution time.

## Method receipt

- Compare signed Train-period factor return curves with Pearson correlation and threshold-based complete-linkage grouping.
- Require complete Train calendars without imputation; retain one real representative per cluster and audit failed factors.
- Persist every resolved parameter, seed, software version, warning, failure, and deterministic tie-break.

## Output audit

- Emit the registered `ranked-factor-set` profile in a `quantskills-envelope` version `1.0.0`.
- Preserve local diagnostic artifacts needed to reproduce candidate outcomes and verify counts.
- Every candidate must have an explicit selected, excluded, outlier, or failed outcome where applicable.
- Hash the resolved configuration, main assignments or predictions, and final output envelope.

## Runnable evidence

The current `runnable` declaration requires install instructions, pinned minimum dependencies, a CLI help path, synthetic example input/output, pytest coverage, output Profile validation, Registry `enforce` validation, and a passing GitHub Actions workflow. Promotion to `verified` additionally requires attributable real-data evidence, independent no-lookahead review, research results, and documented limitations.

## Runnable contract

- Native local inputs are accepted through the documented CLI; the catalog interface is therefore `hybrid`.
- The primary structured output is `ranked_factor_set.json` using QuantSkills Envelope/Profile version 1.0.0.
- Method-specific CSV, JSON and NPY artifacts are audit evidence and do not replace the ranked-factor-set output.
- Run the synthetic fixture and pytest suite before release.
