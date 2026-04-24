"""
Tests for the reconciliation engine.

Strategy:
  * For the four planted gap types we build small, hand-crafted frames so the
    expectations are unambiguous. No reliance on the synthetic generator's
    exact output shape.
  * For the generator we also run one integration test that asserts the 4
    planted gaps are all present with the expected counts.
  * Edge cases: empty frames, missing columns, bad decimals.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pandas as pd
import pytest

from reconcile import reconcile, normalize, ReconResult

MONTH_START = date(2026, 3, 1)
MONTH_END = date(2026, 3, 31)

TXN_COLS = ["txn_id", "timestamp", "amount", "currency", "type", "customer_id", "status"]
STL_COLS = ["settlement_id", "txn_id", "settlement_date", "amount", "bank_ref"]


def _txn(txn_id, amount, type_="sale", customer_id="CUST1", ts="2026-03-10T10:00:00"):
    return {
        "txn_id": txn_id,
        "timestamp": ts,
        "amount": str(amount),
        "currency": "INR",
        "type": type_,
        "customer_id": customer_id,
        "status": "captured",
    }


def _stl(settlement_id, txn_id, amount, settlement_date="2026-03-11", bank_ref="B1"):
    return {
        "settlement_id": settlement_id,
        "txn_id": txn_id,
        "settlement_date": settlement_date,
        "amount": str(amount),
        "bank_ref": bank_ref,
    }


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------

def test_all_matched_clean():
    t = pd.DataFrame([_txn("T1", "100.00"), _txn("T2", "250.50")])
    s = pd.DataFrame([_stl("S1", "T1", "100.00"), _stl("S2", "T2", "250.50")])
    r = reconcile(t, s, MONTH_START, MONTH_END)
    assert r.summary["matched_rows"] == 2
    assert r.summary["duplicates"] == 0
    assert r.summary["spillovers"] == 0
    assert r.summary["rounding_drift_batch"] == 0
    assert r.summary["orphan_refunds"] == 0
    assert r.summary["unmatched_transactions"] == 0
    assert r.summary["unmatched_settlements"] == 0


# ---------------------------------------------------------------------------
# G1  Spillover
# ---------------------------------------------------------------------------

def test_spillover_detected():
    t = pd.DataFrame([
        _txn("T1", "100.00", ts="2026-03-31T23:00:00"),
        _txn("T2", "200.00"),
    ])
    s = pd.DataFrame([
        _stl("S1", "T1", "100.00", settlement_date="2026-04-02"),
        _stl("S2", "T2", "200.00", settlement_date="2026-03-11"),
    ])
    r = reconcile(t, s, MONTH_START, MONTH_END)
    assert r.summary["spillovers"] == 1
    assert r.summary["matched_rows"] == 1
    assert list(r.spillovers["txn_id"]) == ["T1"]


def test_spillover_before_month_start_also_flagged():
    t = pd.DataFrame([_txn("T1", "50.00", ts="2026-03-01T00:10:00")])
    s = pd.DataFrame([_stl("S1", "T1", "50.00", settlement_date="2026-02-28")])
    r = reconcile(t, s, MONTH_START, MONTH_END)
    assert r.summary["spillovers"] == 1


# ---------------------------------------------------------------------------
# G2  Rounding drift — only shows when summed
# ---------------------------------------------------------------------------

def test_rounding_drift_surfaces_on_sum():
    # 3 rows that each match within 0.01 tolerance but whose sum drifts by 0.015.
    t = pd.DataFrame([
        _txn("T1", "10.115"),
        _txn("T2", "10.115"),
        _txn("T3", "10.115"),
    ])
    s = pd.DataFrame([
        _stl("S1", "T1", "10.12"),
        _stl("S2", "T2", "10.12"),
        _stl("S3", "T3", "10.12"),
    ])
    r = reconcile(t, s, MONTH_START, MONTH_END)
    assert r.summary["rounding_drift_batch"] == 1
    assert r.summary["rounding_variance_row"] == 0
    drift_row = r.rounding_drift_batch.iloc[0]
    assert drift_row["row_count"] == 3


def test_rounding_single_row_exceeds_tolerance_flags_row_not_batch():
    t = pd.DataFrame([_txn("T1", "100.00")])
    s = pd.DataFrame([_stl("S1", "T1", "150.00")])
    r = reconcile(t, s, MONTH_START, MONTH_END)
    assert r.summary["rounding_variance_row"] == 1
    assert r.summary["matched_rows"] == 0


# ---------------------------------------------------------------------------
# G3  Duplicate
# ---------------------------------------------------------------------------

def test_duplicate_settlement_detected_and_not_double_counted():
    t = pd.DataFrame([_txn("T1", "100.00")])
    s = pd.DataFrame([
        _stl("S1", "T1", "100.00"),
        _stl("S1", "T1", "100.00"),   # exact duplicate SFTP replay
    ])
    r = reconcile(t, s, MONTH_START, MONTH_END)
    assert r.summary["duplicates"] == 2
    # After dedup there is exactly one matched row — the duplicate doesn't
    # inflate the matched count.
    assert r.summary["matched_rows"] == 1


# ---------------------------------------------------------------------------
# G4  Orphan refund
# ---------------------------------------------------------------------------

def test_orphan_refund_detected():
    t = pd.DataFrame([
        _txn("R1", "500.00", type_="refund", customer_id="C_NEW"),
        _txn("T1", "1000.00", type_="sale", customer_id="C_OLD"),
    ])
    s = pd.DataFrame([_stl("S1", "T1", "1000.00")])
    r = reconcile(t, s, MONTH_START, MONTH_END)
    assert r.summary["orphan_refunds"] == 1
    assert r.orphan_refunds.iloc[0]["txn_id"] == "R1"


def test_refund_with_matching_sale_is_not_orphan():
    t = pd.DataFrame([
        _txn("T1", "500.00", type_="sale", customer_id="C1"),
        _txn("R1", "500.00", type_="refund", customer_id="C1", ts="2026-03-15T10:00:00"),
    ])
    s = pd.DataFrame([
        _stl("S1", "T1", "500.00"),
        _stl("SR1", "R1", "-500.00"),
    ])
    r = reconcile(t, s, MONTH_START, MONTH_END)
    assert r.summary["orphan_refunds"] == 0


# ---------------------------------------------------------------------------
# Unmatched sides
# ---------------------------------------------------------------------------

def test_unmatched_transaction_when_bank_has_nothing():
    t = pd.DataFrame([_txn("T1", "100.00")])
    s = pd.DataFrame(columns=STL_COLS)
    r = reconcile(t, s, MONTH_START, MONTH_END)
    assert r.summary["unmatched_transactions"] == 1


def test_unmatched_settlement_when_platform_has_nothing():
    t = pd.DataFrame(columns=TXN_COLS)
    s = pd.DataFrame([_stl("S1", "GHOST", "100.00")])
    r = reconcile(t, s, MONTH_START, MONTH_END)
    assert r.summary["unmatched_settlements"] == 1


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

def test_empty_inputs():
    t = pd.DataFrame(columns=TXN_COLS)
    s = pd.DataFrame(columns=STL_COLS)
    r = reconcile(t, s, MONTH_START, MONTH_END)
    assert all(v == 0 for k, v in r.summary.items() if k.endswith(("_rows", "transactions", "settlements", "duplicates", "spillovers", "orphan_refunds", "_row", "_batch")))


def test_missing_required_column_raises():
    t = pd.DataFrame([{"txn_id": "T1"}])  # missing columns
    s = pd.DataFrame(columns=STL_COLS)
    with pytest.raises(ValueError, match="missing required columns"):
        reconcile(t, s, MONTH_START, MONTH_END)


def test_bad_decimal_string_does_not_crash():
    t = pd.DataFrame([_txn("T1", "not-a-number")])
    s = pd.DataFrame([_stl("S1", "T1", "100.00")])
    # Should not raise; bad amount becomes None/zero and row flows into the
    # appropriate bucket.
    r = reconcile(t, s, MONTH_START, MONTH_END)
    assert r.summary["transactions_total"] == 1


# ---------------------------------------------------------------------------
# Integration with the synthetic generator
# ---------------------------------------------------------------------------

def test_generator_output_has_all_four_planted_gaps():
    from pathlib import Path
    import generate_data

    # Run the generator in-memory (no file writes).
    txns, setts = generate_data.build()

    t_df = pd.DataFrame([vars(x) for x in txns])
    s_df = pd.DataFrame([vars(x) for x in setts])

    r = reconcile(t_df, s_df, MONTH_START, MONTH_END)
    assert r.summary["spillovers"] >= 1, "expected a spillover gap"
    assert r.summary["duplicates"] >= 2, "expected a duplicate settlement"
    assert r.summary["rounding_drift_batch"] >= 1, "expected a batch rounding drift"
    assert r.summary["orphan_refunds"] >= 1, "expected an orphan refund"
