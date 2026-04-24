# Test cases

14 pytest tests in `tests/test_reconcile.py`. All pass.

```
$ PYTHONPATH=src python3 -m pytest tests/ -v -p no:cacheprovider
tests/test_reconcile.py::test_all_matched_clean PASSED                             [  7%]
tests/test_reconcile.py::test_spillover_detected PASSED                            [ 14%]
tests/test_reconcile.py::test_spillover_before_month_start_also_flagged PASSED     [ 21%]
tests/test_reconcile.py::test_rounding_drift_surfaces_on_sum PASSED                [ 28%]
tests/test_reconcile.py::test_rounding_single_row_exceeds_tolerance_flags_row_not_batch PASSED [ 35%]
tests/test_reconcile.py::test_duplicate_settlement_detected_and_not_double_counted PASSED [ 42%]
tests/test_reconcile.py::test_orphan_refund_detected PASSED                        [ 50%]
tests/test_reconcile.py::test_refund_with_matching_sale_is_not_orphan PASSED       [ 57%]
tests/test_reconcile.py::test_unmatched_transaction_when_bank_has_nothing PASSED   [ 64%]
tests/test_reconcile.py::test_unmatched_settlement_when_platform_has_nothing PASSED [ 71%]
tests/test_reconcile.py::test_empty_inputs PASSED                                  [ 78%]
tests/test_reconcile.py::test_missing_required_column_raises PASSED                [ 85%]
tests/test_reconcile.py::test_bad_decimal_string_does_not_crash PASSED             [ 92%]
tests/test_reconcile.py::test_generator_output_has_all_four_planted_gaps PASSED    [100%]

============================== 14 passed in 0.86s ==============================
```

## Coverage map

| # | Test | What it proves |
|---|------|----------------|
| 1 | `test_all_matched_clean` | Happy path: two clean txn/stl pairs produce zero gaps in every bucket. Baseline. |
| 2 | `test_spillover_detected` | Planted gap G1. A txn at `2026-03-31T23:00` settling on `2026-04-02` lands in `spillovers`, not `matched`. |
| 3 | `test_spillover_before_month_start_also_flagged` | Symmetric check — spillover works on the lower bound too. |
| 4 | `test_rounding_drift_surfaces_on_sum` | Planted gap G2. Three rows that each match within tolerance but whose sum drifts by 0.015 land in `rounding_drift_batch`, not `rounding_variance_row`. The "summed-only" case. |
| 5 | `test_rounding_single_row_exceeds_tolerance_flags_row_not_batch` | Guard against false collapse: a single-row big miss (100 vs 150) goes to `rounding_variance_row`, not batch. |
| 6 | `test_duplicate_settlement_detected_and_not_double_counted` | Planted gap G3. A duplicated `settlement_id` lands in `duplicates` AND is deduplicated before matching, so `matched_rows` is 1 — not 2. |
| 7 | `test_orphan_refund_detected` | Planted gap G4. Refund from `C_NEW` with no sale from `C_NEW` → orphan. |
| 8 | `test_refund_with_matching_sale_is_not_orphan` | Negative control: refund from `C1` with a same-amount sale from `C1` is **not** flagged as orphan. |
| 9 | `test_unmatched_transaction_when_bank_has_nothing` | Platform row with no bank counterpart → `unmatched_transactions`. |
| 10 | `test_unmatched_settlement_when_platform_has_nothing` | Bank row with no platform counterpart → `unmatched_settlements`. |
| 11 | `test_empty_inputs` | Empty frames produce zero counts, no exceptions. |
| 12 | `test_missing_required_column_raises` | Schema validation: missing required columns → `ValueError`. |
| 13 | `test_bad_decimal_string_does_not_crash` | Malformed money like `"not-a-number"` does not kill the engine. |
| 14 | `test_generator_output_has_all_four_planted_gaps` | Integration: run the generator, reconcile, assert all 4 assessment-spec gaps are detected in a single pipeline. This is the closest thing to an end-to-end test. |

## How to run

```bash
cd onelab-recon
PYTHONPATH=src python3 -m pytest tests/ -v
```

The `-p no:cacheprovider` flag is optional — it just skips pytest's on-disk
cache, which was causing noisy output in the environment I was using. Not
needed for correctness.

## What's intentionally not tested

- **UI behaviour.** Streamlit apps are painful to unit test without a full
  headless-browser setup. The UI is thin: it calls `reconcile()` and
  renders the result. Every bit of logic is in `reconcile()` and is tested.
- **Exact amount formatting.** The engine returns `Decimal` objects; how
  they're rendered is a UI concern.
- **Large-dataset performance.** At 10k rows, the current implementation
  takes well under a second. At 10M rows, the `groupby -> for -> sum(Decimal)`
  pattern would be a bottleneck — but that's out of scope for a 2-hour
  assessment.
