"""Streamlit UI for the Onelab payments reconciliation tool."""

from __future__ import annotations

import io
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from reconcile import reconcile, ReconResult  # noqa: E402

st.set_page_config(
    page_title="Onelab Reconciliation",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Sidebar — inputs
# ---------------------------------------------------------------------------

st.sidebar.title("Onelab · Recon")
st.sidebar.caption("Payments reconciliation for the books that won't balance.")

mode = st.sidebar.radio(
    "Data source",
    ["Use bundled sample data", "Upload my own CSVs"],
    index=0,
)

if mode == "Upload my own CSVs":
    t_file = st.sidebar.file_uploader("transactions.csv", type=["csv"])
    s_file = st.sidebar.file_uploader("settlements.csv", type=["csv"])
else:
    t_file = ROOT / "data" / "transactions.csv"
    s_file = ROOT / "data" / "settlements.csv"

col1, col2 = st.sidebar.columns(2)
month_start = col1.date_input("Month start", value=date(2026, 3, 1))
month_end = col2.date_input("Month end", value=date(2026, 3, 31))

run = st.sidebar.button("Run reconciliation", type="primary", use_container_width=True)

with st.sidebar.expander("Assumptions"):
    st.markdown(
        """
        * Join key is `txn_id`. The platform owns it; the bank echoes it.
        * Amounts compared as `Decimal` with a 2dp tolerance.
        * Refunds are negative on the bank side, positive on the platform
          side (flagged by `type='refund'`). Absolute amounts are compared.
        * A **spillover** is a settlement dated outside the month window.
        * A **duplicate** is the same `settlement_id` appearing more than once.
        * A **batch rounding drift** is a settlement-date group where each row
          matches within tolerance but the sum differs by more than tolerance.
        * An **orphan refund** is a refund with no same-customer sale of at
          least the refund amount in the file.
        """
    )

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

st.title("Payments reconciliation")
st.caption(
    "Compare platform transactions against bank settlements. "
    "Surface every gap, categorised."
)

if not run:
    st.info("Pick a data source on the left, then click **Run reconciliation**.")
    st.stop()


def _read(source) -> pd.DataFrame:
    if isinstance(source, Path):
        return pd.read_csv(source)
    return pd.read_csv(source)


if t_file is None or s_file is None:
    st.error("Upload both transactions.csv and settlements.csv to proceed.")
    st.stop()

try:
    transactions = _read(t_file)
    settlements = _read(s_file)
except Exception as e:
    st.error(f"Failed to parse CSV: {e}")
    st.stop()

try:
    result: ReconResult = reconcile(transactions, settlements, month_start, month_end)
except Exception as e:
    st.error(f"Reconciliation failed: {e}")
    st.stop()

# ---------------------------------------------------------------------------
# Summary KPIs
# ---------------------------------------------------------------------------

s = result.summary

k1, k2, k3, k4 = st.columns(4)
k1.metric("Transactions", f"{s['transactions_total']:,}")
k2.metric("Settlements", f"{s['settlements_total']:,}")
k3.metric("Matched", f"{s['matched_rows']:,}")
net = s["net_gap_amount"]
k4.metric("Net gap (₹)", f"{float(net):,.4f}", delta=None)

g1, g2, g3, g4 = st.columns(4)
g1.metric("Spillovers", s["spillovers"])
g2.metric("Duplicates", s["duplicates"])
g3.metric("Rounding drift (batch)", s["rounding_drift_batch"])
g4.metric("Orphan refunds", s["orphan_refunds"])

st.divider()

# ---------------------------------------------------------------------------
# Waterfall
# ---------------------------------------------------------------------------

def waterfall_df(summary: dict) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "bucket": [
                "Transactions",
                "Matched",
                "Spillover next month",
                "Duplicate settlements",
                "Rounding drift (batch)",
                "Orphan refunds",
                "Unmatched txn",
                "Unmatched settlement",
            ],
            "count": [
                summary["transactions_total"],
                summary["matched_rows"],
                summary["spillovers"],
                summary["duplicates"],
                summary["rounding_drift_batch"],
                summary["orphan_refunds"],
                summary["unmatched_transactions"],
                summary["unmatched_settlements"],
            ],
        }
    )


st.subheader("Reconciliation breakdown")
wf = waterfall_df(s).set_index("bucket")
st.bar_chart(wf, height=280)

# ---------------------------------------------------------------------------
# Gap tables
# ---------------------------------------------------------------------------

def _section(title: str, explainer: str, df: pd.DataFrame, filename: str) -> None:
    with st.expander(f"{title}   ({len(df)})", expanded=len(df) > 0):
        st.caption(explainer)
        if df.empty:
            st.success("No rows in this bucket — nothing to investigate.")
            return
        # Drop the internal decimal columns from display
        display = df.drop(columns=[c for c in df.columns if c.startswith("amount_dec")], errors="ignore")
        st.dataframe(display, use_container_width=True, hide_index=True)
        csv = display.to_csv(index=False).encode()
        st.download_button(
            f"Download {filename}",
            data=csv,
            file_name=filename,
            mime="text/csv",
            key=filename,
        )


st.subheader("Gap buckets")

_section(
    "Spillover — settled outside the month window",
    "Transaction is in-month but the bank posted the settlement outside "
    "[month_start, month_end]. Usually late-month sales settling the next month.",
    result.spillovers,
    "spillovers.csv",
)

_section(
    "Duplicate settlements",
    "Same settlement_id appears more than once in the settlement file. "
    "Common cause: SFTP replay or a retried batch upload.",
    result.duplicates,
    "duplicates.csv",
)

_section(
    "Rounding drift (batch level)",
    "Every row in this settlement-date group matches within tolerance, but "
    "the summed platform total differs from the summed bank total. Typical cause: "
    "platform stores higher-precision amounts; bank rounds to 2dp.",
    result.rounding_drift_batch,
    "rounding_drift_batch.csv",
)

_section(
    "Orphan refunds",
    "Refund recorded on the platform with no sale from the same customer at or "
    "above the refund amount. Usually means the original sale happened in a "
    "prior month that wasn't included in the feed.",
    result.orphan_refunds,
    "orphan_refunds.csv",
)

_section(
    "Rounding variance — single row",
    "Individual row where |platform_amount - bank_amount| exceeds tolerance. "
    "Not planted in the sample data but worth keeping in production.",
    result.rounding_variance_row,
    "rounding_variance_row.csv",
)

_section(
    "Unmatched transactions (platform only)",
    "Platform recorded the transaction but the bank file has no settlement. "
    "Could be genuinely missing, a failed capture, or a timing issue.",
    result.unmatched_transactions,
    "unmatched_transactions.csv",
)

_section(
    "Unmatched settlements (bank only)",
    "Bank posted a settlement but the platform has no matching transaction. "
    "Could be a payout to the wrong merchant id or a cross-account transfer.",
    result.unmatched_settlements,
    "unmatched_settlements.csv",
)

st.divider()
st.caption(
    "Made for the Onelab AI Fitness Assessment · "
    "See README.md for assumptions and what this gets wrong in production."
)
