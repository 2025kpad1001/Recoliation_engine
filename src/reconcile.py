"""
Reconciliation engine for the Onelab assessment.

Inputs:  a DataFrame of transactions and a DataFrame of settlements.
Output:  a ReconResult holding matched rows and seven gap buckets.

Design choices (see docs/ASSUMPTIONS.md for the full list):
  * Join key is `txn_id`. No fuzzy matching — the platform owns the id and
    the bank echoes it. If the bank lost the id we'd need amount+date windowing,
    but that isn't one of the planted failure modes.
  * Amounts are compared as Decimal with a 2dp tolerance for the "matched"
    bucket; anything outside tolerance goes to rounding_variance_row.
  * A separate detector catches *batch* rounding drift — rows all within
    tolerance individually but whose sum differs from the bank's sum by
    more than tolerance. This is the "only shows when summed" gap.
  * Month boundary is treated as a parameter; spillovers are settlements whose
    date falls outside [month_start, month_end] even though the txn is inside.
  * Duplicate detection is strict: same settlement_id appearing more than once.
  * Orphan refund = transactions.type == "refund" with no sale by the same
    customer at or above the refund amount.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Optional

import pandas as pd

TOLERANCE = Decimal("0.01")


@dataclass
class ReconResult:
    matched: pd.DataFrame
    unmatched_transactions: pd.DataFrame
    unmatched_settlements: pd.DataFrame
    duplicates: pd.DataFrame
    rounding_variance_row: pd.DataFrame      # single-row diffs > tolerance
    rounding_drift_batch: pd.DataFrame       # group-level drift when summed
    spillovers: pd.DataFrame
    orphan_refunds: pd.DataFrame
    summary: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "matched": self.matched,
            "unmatched_transactions": self.unmatched_transactions,
            "unmatched_settlements": self.unmatched_settlements,
            "duplicates": self.duplicates,
            "rounding_variance_row": self.rounding_variance_row,
            "rounding_drift_batch": self.rounding_drift_batch,
            "spillovers": self.spillovers,
            "orphan_refunds": self.orphan_refunds,
        }


REQUIRED_TXN_COLS = {
    "txn_id", "timestamp", "amount", "currency", "type", "customer_id", "status",
}
REQUIRED_STL_COLS = {
    "settlement_id", "txn_id", "settlement_date", "amount", "bank_ref",
}


def _ensure_columns(df: pd.DataFrame, required: set[str], name: str) -> None:
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"{name} is missing required columns: {sorted(missing)}")


def _to_decimal(x) -> Optional[Decimal]:
    if pd.isna(x):
        return None
    try:
        return Decimal(str(x))
    except (InvalidOperation, ValueError):
        return None


def _abs_amt(x) -> Decimal:
    return abs(x) if isinstance(x, Decimal) else Decimal("0")


def _sum_abs(series: pd.Series) -> Decimal:
    total = Decimal("0")
    for v in series:
        if isinstance(v, Decimal):
            total += abs(v)
    return total


def normalize(
    transactions: pd.DataFrame,
    settlements: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    _ensure_columns(transactions, REQUIRED_TXN_COLS, "transactions")
    _ensure_columns(settlements, REQUIRED_STL_COLS, "settlements")

    t = transactions.copy()
    s = settlements.copy()

    t["txn_id"] = t["txn_id"].astype(str).str.strip()
    s["txn_id"] = s["txn_id"].astype(str).str.strip()
    s["settlement_id"] = s["settlement_id"].astype(str).str.strip()

    t["timestamp"] = pd.to_datetime(t["timestamp"], errors="coerce")
    s["settlement_date"] = pd.to_datetime(s["settlement_date"], errors="coerce").dt.date

    t["amount_dec"] = t["amount"].apply(_to_decimal)
    s["amount_dec"] = s["amount"].apply(_to_decimal)

    t["type"] = t["type"].astype(str).str.lower().str.strip()

    return t, s


def _find_duplicates(s: pd.DataFrame) -> pd.DataFrame:
    if s.empty:
        return s.iloc[0:0]
    dup_mask = s["settlement_id"].duplicated(keep=False)
    return s.loc[dup_mask].sort_values("settlement_id").reset_index(drop=True)


def _find_orphan_refunds(t: pd.DataFrame) -> pd.DataFrame:
    if t.empty:
        return t.iloc[0:0]
    refunds = t[t["type"] == "refund"]
    if refunds.empty:
        return refunds
    sales_by_cust = t[t["type"] == "sale"].groupby("customer_id")["amount_dec"].max()

    def is_orphan(row) -> bool:
        max_sale = sales_by_cust.get(row["customer_id"])
        if max_sale is None:
            return True
        return (row["amount_dec"] or Decimal("0")) > max_sale

    mask = refunds.apply(is_orphan, axis=1)
    return refunds.loc[mask].reset_index(drop=True)


def _find_batch_rounding(matched: pd.DataFrame) -> pd.DataFrame:
    """Group matched rows by settlement_date; flag groups where the summed
    platform total differs from the summed bank total by more than tolerance
    even though every individual row was within tolerance."""
    if matched.empty:
        return pd.DataFrame(columns=[
            "settlement_date", "row_count",
            "platform_total", "bank_total", "drift",
        ])

    groups = matched.groupby("settlement_date")
    rows = []
    for sdate, grp in groups:
        # Compare absolute amounts so refunds (negative on bank side) don't
        # manufacture drift out of thin air.
        p_total = sum((abs(v) for v in grp["amount_dec_txn"] if isinstance(v, Decimal)), Decimal("0"))
        b_total = sum((abs(v) for v in grp["amount_dec_stl"] if isinstance(v, Decimal)), Decimal("0"))
        drift = p_total - b_total
        if abs(drift) > TOLERANCE:
            rows.append({
                "settlement_date": sdate,
                "row_count": len(grp),
                "platform_total": str(p_total),
                "bank_total": str(b_total),
                "drift": str(drift),
            })
    return pd.DataFrame(rows)


def reconcile(
    transactions: pd.DataFrame,
    settlements: pd.DataFrame,
    month_start: date,
    month_end: date,
) -> ReconResult:
    t, s = normalize(transactions, settlements)

    dup_df = _find_duplicates(s)
    s_dedup = s.drop_duplicates(subset=["settlement_id"], keep="first")

    merged = t.merge(
        s_dedup,
        on="txn_id",
        how="outer",
        suffixes=("_txn", "_stl"),
        indicator=True,
    )

    unmatched_txn = merged[merged["_merge"] == "left_only"].copy()
    unmatched_stl = merged[merged["_merge"] == "right_only"].copy()
    both = merged[merged["_merge"] == "both"].copy()

    both["amt_diff"] = both.apply(
        lambda r: _abs_amt(r["amount_dec_txn"]) - _abs_amt(r["amount_dec_stl"]),
        axis=1,
    )
    both["abs_amt_diff"] = both["amt_diff"].apply(
        lambda d: abs(d) if isinstance(d, Decimal) else Decimal("0")
    )

    rounding_row = both[both["abs_amt_diff"] > TOLERANCE].copy()
    matched_exact = both[both["abs_amt_diff"] <= TOLERANCE].copy()

    def is_spill(d) -> bool:
        if d is None or pd.isna(d):
            return False
        return d < month_start or d > month_end

    matched_exact["is_spill"] = matched_exact["settlement_date"].apply(is_spill)
    spillovers = matched_exact[matched_exact["is_spill"]].copy()
    matched = matched_exact[~matched_exact["is_spill"]].copy()

    # Batch-level rounding drift — computed on the matched-and-in-window rows.
    rounding_batch = _find_batch_rounding(matched)

    orphan_refunds = _find_orphan_refunds(t)

    for df in (matched, unmatched_txn, unmatched_stl, rounding_row, spillovers):
        for col in ("_merge", "is_spill"):
            if col in df.columns:
                df.drop(columns=[col], inplace=True)

    summary = {
        "transactions_total": len(t),
        "settlements_total": len(s),
        "matched_rows": len(matched),
        "unmatched_transactions": len(unmatched_txn),
        "unmatched_settlements": len(unmatched_stl),
        "duplicates": len(dup_df),
        "rounding_variance_row": len(rounding_row),
        "rounding_drift_batch": len(rounding_batch),
        "spillovers": len(spillovers),
        "orphan_refunds": len(orphan_refunds),
        "txn_total_amount": _sum_abs(t["amount_dec"]),
        "stl_total_amount": _sum_abs(s_dedup["amount_dec"]),
        "net_gap_amount": _sum_abs(t["amount_dec"]) - _sum_abs(s_dedup["amount_dec"]),
    }

    return ReconResult(
        matched=matched.reset_index(drop=True),
        unmatched_transactions=unmatched_txn.reset_index(drop=True),
        unmatched_settlements=unmatched_stl.reset_index(drop=True),
        duplicates=dup_df.reset_index(drop=True),
        rounding_variance_row=rounding_row.reset_index(drop=True),
        rounding_drift_batch=rounding_batch.reset_index(drop=True),
        spillovers=spillovers.reset_index(drop=True),
        orphan_refunds=orphan_refunds.reset_index(drop=True),
        summary=summary,
    )
