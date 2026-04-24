# Distilled prompt — the one I fed to Claude Code

> This is the exact prompt I pasted into Claude Code after the brainstorming
> session above. One prompt, self-contained, no follow-ups until the thing
> was running.

---

```
Build a payments reconciliation tool. A payments company records a
transaction instantly when a customer pays. The bank batches and settles
the funds 1–2 days later. At month end every transaction should have a
matching settlement. They don't match. I need to find and categorise the
gaps.

# Deliverable
Streamlit app (deployable to Streamlit Cloud free tier) that:
  1. Loads a transactions.csv and a settlements.csv (either bundled sample
     data or user upload).
  2. Runs a reconciliation for a user-selected month window.
  3. Shows KPI tiles: totals, matched count, net gap amount, and a count
     per gap bucket.
  4. Lists each gap bucket as a table with a download-as-CSV button.
  5. Draws a simple bar chart of the buckets.

# Gap buckets to detect
  - matched                         : txn and settlement agree within 0.01
  - unmatched_transactions          : platform has row, bank has no settlement
  - unmatched_settlements           : bank has row, platform has no txn
  - duplicates                      : same settlement_id appears more than once
  - rounding_variance_row           : single-row |diff| > tolerance (not
                                      planted but useful in production)
  - rounding_drift_batch            : settlement-date group where every row
                                      matches within tolerance but the
                                      summed totals differ > tolerance
  - spillovers                      : settlement_date outside [month_start,
                                      month_end] while txn is inside
  - orphan_refunds                  : refund in transactions with no same-
                                      customer sale at or above the refund
                                      amount

# Generate synthetic test data yourself
Generate March 2026 data. 120 clean matched sales + 3 matched refunds.
Then plant, exactly once each:
  G1  txn on Mar 30 that settles Apr 2
  G2  a batch of ~7 txns that individually match within tolerance but sum
      to a 0.01+ drift because the bank rounds to 2dp and the platform
      stores 4dp
  G3  one duplicated settlement row (same settlement_id repeated)
  G4  a refund with no matching original sale from the same customer

# Tech constraints
- Python, pandas, decimal.Decimal for all money math. Never floats.
- Pure-function reconcile engine (no Streamlit imports in src/reconcile.py)
  so it's unit-testable.
- pytest tests: one per planted gap, one happy path, 3 edge cases, one
  end-to-end integration test that runs the generator and asserts all 4
  gaps are found.
- No fuzzy matching, no ML. Deterministic rules only.
- Use decimal.Decimal throughout. Don't do `.sum()` on a Decimal column in
  pandas — iterate instead.

# Project layout
onelab-recon/
  app.py                   (Streamlit UI)
  src/
    reconcile.py           (pure engine)
    generate_data.py       (synthetic CSV generator)
  tests/
    test_reconcile.py
  data/
    transactions.csv       (generated)
    settlements.csv        (generated)
  docs/
    ASSUMPTIONS.md
  README.md

# Assumptions to document in docs/ASSUMPTIONS.md
  - Join key is txn_id on both sides.
  - Refunds: negative on bank side, positive on platform side, flagged by
    type='refund'. Compare absolute amounts.
  - Month window is hard: a settlement on day month_end+1 is a spillover,
    not a match.
  - Duplicate = same settlement_id, strict. Doesn't conflate with
    "same-txn settled twice" which is a different bug.
  - Orphan refund = no sale from same customer_id at >= refund amount.
    Heuristic; document it clearly.
  - 0.01 tolerance is hardcoded at module level; a real system would pull
    this from config per currency.

# What NOT to do
  - Don't use floats for money.
  - Don't try to fuzzy-match txn_id.
  - Don't auto-deduplicate silently; duplicates must surface in their own
    bucket.
  - Don't hide the rounding drift by showing "everything matched" — the
    summed-only case must appear as its own bucket.
  - Don't add auth, DB, or any infra beyond Streamlit + pandas.

Ship the whole thing. Tests must be green.
```

---

*That's the prompt. The full Claude Code execution thread — including the
wrong turns — is in `3_claude_code_thread.md`.*
