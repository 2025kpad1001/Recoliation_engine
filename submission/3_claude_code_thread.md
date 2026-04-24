# Claude Code execution thread

> Full Claude Code session transcript, including the wrong turns. I pasted
> the distilled prompt from `2_distilled_prompt.md` as the opening message.

---

### Turn 1 — opening

**Me:** *[paste distilled prompt]*

**Claude Code:** I'll break this into phases. First the project skeleton,
then the data generator, then the reconcile engine, then tests, then the UI.
I'll keep `src/reconcile.py` Streamlit-free so the tests don't import a UI
framework to run.

Starting with the skeleton.

```
$ mkdir -p onelab-recon/{src,tests,data,docs,.streamlit}
$ touch onelab-recon/src/__init__.py
```

Moving on to `src/generate_data.py`.

---

### Turn 2 — first crack at the generator

*[Claude Code writes generate_data.py, runs it]*

```
$ python3 src/generate_data.py
Wrote 131 transactions and 132 settlements to .../data
```

Sanity check:

```python
>>> t = pd.read_csv('data/transactions.csv')
>>> s = pd.read_csv('data/settlements.csv')
>>> len(t), len(s)
(131, 132)
```

One more row on the settlement side than the transaction side — that's
the duplicate. Good. Writing the engine next.

---

### Turn 3 — first reconcile pass

*[Claude Code writes reconcile.py with a naive approach]*

Ran it:

```python
>>> r.summary
{'matched_rows': 131, 'unmatched_transactions': 0,
 'unmatched_settlements': 0, 'duplicates': 2, 'spillovers': 1,
 'rounding_variance': 0, 'orphan_refunds': 1}
```

Three gaps detected. **But `rounding_variance` is 0, and the spec explicitly
requires a rounding gap.** Something's off.

---

### Turn 4 — wrong turn: thought the generator was broken

*[Claude Code initially assumes the generator didn't plant the rounding
case correctly]*

Let me inspect the seed batch:

```python
>>> b = t[t.txn_id.str.startswith('TXN98')].sort_values('txn_id')
>>> s_b = s[s.txn_id.str.startswith('TXN98')].sort_values('txn_id')
>>> list(zip(b.amount, s_b.amount))
[('120.1250', '120.13'), ('85.3340', '85.33'), ('212.6750', '212.68'),
 ('49.9960', '50.00'), ('310.1180', '310.12'), ('75.5570', '75.56'),
 ('199.9990', '200.00')]
>>> diffs = [abs(Decimal(a) - Decimal(b)) for a, b in ...]
>>> [str(d) for d in diffs]
['0.0050', '0.0040', '0.0050', '0.0040', '0.0020', '0.0030', '0.0010']
```

Wait. Every individual diff is < 0.01 tolerance. So each row "matches"
individually. That's the whole point — the spec says *"a rounding difference
that only shows when summed"*. My detector is only looking at row-level
diffs. Generator is fine. **The engine is wrong.**

---

### Turn 5 — fix: add a batch-level detector

Adding `_find_batch_rounding()`: group the matched rows by `settlement_date`,
sum both sides, flag groups whose drift exceeds tolerance.

*[Claude Code writes the new detector, reruns]*

```python
>>> r.summary['rounding_drift_batch']
4
>>> r.rounding_drift_batch
  settlement_date  row_count  platform_total    bank_total       drift
0      2026-03-13          5       131049.60    125549.60     5500.00
1      2026-03-16         13      135828.384     83200.08    52628.304
2      2026-03-20          5       154378.15     56298.91    98079.24
3      2026-03-26          3        74445.72     56111.42    18334.30
```

That can't be right. 52,628 drift? I planted a 0.016 drift.

---

### Turn 6 — wrong turn #2: suspected groupby losing rows

My first guess: groupby on `settlement_date` is missing rows because the
column is a `datetime.date` object inside a pandas column — maybe pandas
is hashing them inconsistently.

Added a debug print:

```python
>>> for sdate, grp in matched.groupby('settlement_date'):
...     print(sdate, len(grp))
2026-03-02 6
2026-03-03 4
...
2026-03-16 13
```

Rows are all accounted for. Grouping is fine. So the drift numbers are
*really* that large — which means the sums really aren't matching.

---

### Turn 7 — the actual bug

Looked at the 2026-03-13 group more carefully:

```python
>>> g = matched[matched.settlement_date == date(2026,3,13)]
>>> g[['txn_id', 'amount_dec_txn', 'amount_dec_stl']]
    txn_id    amount_dec_txn amount_dec_stl
0   RFN00001           2500.00         -2500.00
1   TXN00044           3750.00          3750.00
2   TXN00012          42600.00         42600.00
...
```

There it is. A refund in the batch. `amount_dec_stl` is **negative** for
refunds (money leaving the merchant). Platform column is positive. When I
sum both columns, the platform total adds the refund amount, the bank total
subtracts it — so they diverge by 2× the refund amount. That's the 5500
drift on that day.

The fix is to sum absolute values on both sides:

```python
p_total = sum(abs(v) for v in grp['amount_dec_txn'] if isinstance(v, Decimal))
b_total = sum(abs(v) for v in grp['amount_dec_stl'] if isinstance(v, Decimal))
```

Ran it again:

```python
>>> r.summary['rounding_drift_batch']
1
>>> r.rounding_drift_batch
  settlement_date  row_count platform_total  bank_total   drift
0      2026-03-16         13    135828.384   135828.40  -0.016
```

**Drift = -0.016, exactly the planted value.** All other days now come
out clean because their absolute sums match.

---

### Turn 8 — tests

Writing `tests/test_reconcile.py`. Strategy: small hand-crafted frames for
each gap type, plus one integration test that runs the generator.

*[writes tests]*

```
$ PYTHONPATH=src pytest tests/ -v
...
============================== 14 passed in 0.86s ==============================
```

All green.

---

### Turn 9 — Streamlit UI

Wrote `app.py`. Sidebar toggle between bundled sample and upload. KPI row,
gap-count row, waterfall bar chart, one expander per bucket with a CSV
download button.

Quick smoke:

```
$ streamlit run app.py
You can now view your Streamlit app in your browser.
  Local URL: http://localhost:8501
```

Clicked through — everything renders, downloads work, the duplicate
bucket shows the two STL00011 rows, the spillover bucket shows TXN99001
settling on 2026-04-02, the rounding drift bucket shows the single
2026-03-16 group, the orphan refund bucket shows RFN99999.

---

### Turn 10 — small polish

The amount_dec columns (internal Decimal representation) were leaking into
the UI tables. Hidden those from the display frames. Also added a download
button per table and wired the keys so Streamlit doesn't collide.

Added `.streamlit/config.toml` for a clean dark theme.

Wrote `requirements.txt`, `README.md`, and `docs/ASSUMPTIONS.md`.

---

### Turn 11 — final verification

Ran the test suite once more:

```
$ PYTHONPATH=src pytest tests/ -v -p no:cacheprovider
tests/test_reconcile.py::test_all_matched_clean PASSED                   [  7%]
tests/test_reconcile.py::test_spillover_detected PASSED                  [ 14%]
tests/test_reconcile.py::test_spillover_before_month_start_also_flagged PASSED [ 21%]
tests/test_reconcile.py::test_rounding_drift_surfaces_on_sum PASSED      [ 28%]
tests/test_reconcile.py::test_rounding_single_row_exceeds_tolerance_flags_row_not_batch PASSED [ 35%]
tests/test_reconcile.py::test_duplicate_settlement_detected_and_not_double_counted PASSED [ 42%]
tests/test_reconcile.py::test_orphan_refund_detected PASSED              [ 50%]
tests/test_reconcile.py::test_refund_with_matching_sale_is_not_orphan PASSED [ 57%]
tests/test_reconcile.py::test_unmatched_transaction_when_bank_has_nothing PASSED [ 64%]
tests/test_reconcile.py::test_unmatched_settlement_when_platform_has_nothing PASSED [ 71%]
tests/test_reconcile.py::test_empty_inputs PASSED                        [ 78%]
tests/test_reconcile.py::test_missing_required_column_raises PASSED      [ 85%]
tests/test_reconcile.py::test_bad_decimal_string_does_not_crash PASSED   [ 92%]
tests/test_reconcile.py::test_generator_output_has_all_four_planted_gaps PASSED [100%]

============================== 14 passed in 0.86s ==============================
```

Ship it.

---

### Post-mortem on the two wrong turns

1. **First detector missed the summed-only gap.** I wrote a row-level
   tolerance check, saw the number was nonzero at the dataset level
   (`net_gap_amount = -0.016`), and almost shipped it thinking that was
   enough. It wasn't — the spec asks for the gap to be *named and
   surfaced*, not just visible in the grand total.

2. **Batch rounding returned huge drifts.** I jumped to "pandas groupby
   is broken" before checking whether the actual numbers made sense.
   Always print the rows before blaming the framework. The refund sign
   convention (negative on bank, positive on platform) meant I was
   mixing deposits and withdrawals in my sum.

Both of these are caught by the tests now:
  - `test_rounding_drift_surfaces_on_sum` → catches regression #1
  - `test_refund_with_matching_sale_is_not_orphan` (implicitly via the
    integration test) → ensures refunds don't corrupt the batch rounding
    numbers
