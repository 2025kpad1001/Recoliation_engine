"""
Synthetic data generator for the Onelab reconciliation assessment.

Produces two CSVs for March 2026:
  - transactions.csv    (what the payments platform recorded)
  - settlements.csv     (what the bank says arrived)

Both should "match" at month end. They don't. Four gaps are planted:

  G1  Spillover        A txn on Mar 30 that only settles on Apr 2.
  G2  Rounding drift   A batch of txns where individual rows line up but
                       the summed settlement is 0.03 off (bank truncates
                       at 2dp, platform keeps 4dp internally).
  G3  Duplicate        A single settlement row accidentally ingested twice
                       by the bank's SFTP replay.
  G4  Orphan refund    A refund in transactions with no prior sale row.

Running this file rewrites ../data/transactions.csv and ../data/settlements.csv.
Seed is fixed so the planted gaps are deterministic.
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass, asdict
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

SEED = 42
MONTH_START = date(2026, 3, 1)
MONTH_END = date(2026, 3, 31)
DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@dataclass
class Transaction:
    txn_id: str
    timestamp: str
    amount: str
    currency: str
    type: str
    customer_id: str
    status: str


@dataclass
class Settlement:
    settlement_id: str
    txn_id: str
    settlement_date: str
    amount: str
    bank_ref: str


def _q2(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _random_amount(rng: random.Random) -> Decimal:
    cents = rng.randint(1_00, 50_000_00)
    return Decimal(cents) / Decimal(100)


def _random_time_on(d: date, rng: random.Random) -> datetime:
    return datetime(
        d.year, d.month, d.day,
        rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59),
    )


def _settlement_date(txn_date: date, rng: random.Random) -> date:
    return txn_date + timedelta(days=rng.choice([1, 1, 2]))


def build() -> tuple[list[Transaction], list[Settlement]]:
    rng = random.Random(SEED)
    txns: list[Transaction] = []
    setts: list[Settlement] = []

    # ---------- clean matched pairs ----------
    for i in range(1, 121):
        txn_date = MONTH_START + timedelta(days=rng.randint(0, 28))
        ts = _random_time_on(txn_date, rng)
        amount = _q2(_random_amount(rng))
        txn = Transaction(
            txn_id=f"TXN{i:05d}",
            timestamp=ts.isoformat(),
            amount=str(amount),
            currency="INR",
            type="sale",
            customer_id=f"CUST{rng.randint(1000, 9999)}",
            status="captured",
        )
        txns.append(txn)

        s_date = _settlement_date(txn_date, rng)
        setts.append(Settlement(
            settlement_id=f"STL{i:05d}",
            txn_id=txn.txn_id,
            settlement_date=s_date.isoformat(),
            amount=str(amount),
            bank_ref=f"BANKREF{rng.randint(100000, 999999)}",
        ))

    # ---------- a few legitimate refunds (matched) ----------
    for i, src in enumerate(rng.sample(txns[:120], 3), start=1):
        ts = datetime.fromisoformat(src.timestamp) + timedelta(days=1)
        amt = Decimal(src.amount)
        r_id = f"RFN{i:05d}"
        txns.append(Transaction(
            txn_id=r_id,
            timestamp=ts.isoformat(),
            amount=str(amt),
            currency="INR",
            type="refund",
            customer_id=src.customer_id,
            status="captured",
        ))
        setts.append(Settlement(
            settlement_id=f"STLR{i:05d}",
            txn_id=r_id,
            settlement_date=(ts.date() + timedelta(days=1)).isoformat(),
            amount=str(-amt),
            bank_ref=f"BANKREF{rng.randint(100000, 999999)}",
        ))

    # G1 Spillover
    spill_ts = datetime(2026, 3, 30, 18, 42, 11)
    spill_amt = Decimal("1499.00")
    txns.append(Transaction(
        txn_id="TXN99001",
        timestamp=spill_ts.isoformat(),
        amount=str(spill_amt),
        currency="INR",
        type="sale",
        customer_id="CUST7777",
        status="captured",
    ))
    setts.append(Settlement(
        settlement_id="STL99001",
        txn_id="TXN99001",
        settlement_date="2026-04-02",
        amount=str(spill_amt),
        bank_ref="BANKREF777001",
    ))

    # G2 Rounding drift
    batch_raw = [
        Decimal("120.125"),
        Decimal("85.334"),
        Decimal("212.675"),
        Decimal("49.996"),
        Decimal("310.118"),
        Decimal("75.557"),
        Decimal("199.999"),
    ]
    for j, raw in enumerate(batch_raw, start=1):
        tx_id = f"TXN98{j:03d}"
        t_date = date(2026, 3, 15)
        ts = _random_time_on(t_date, rng)
        plat_amount = raw.quantize(Decimal("0.0001"))
        bank_amount = _q2(raw)
        txns.append(Transaction(
            txn_id=tx_id,
            timestamp=ts.isoformat(),
            amount=str(plat_amount),
            currency="INR",
            type="sale",
            customer_id=f"CUST{rng.randint(1000, 9999)}",
            status="captured",
        ))
        setts.append(Settlement(
            settlement_id=f"STL98{j:03d}",
            txn_id=tx_id,
            settlement_date=(t_date + timedelta(days=1)).isoformat(),
            amount=str(bank_amount),
            bank_ref=f"BANKREF98{j:03d}",
        ))

    # G3 Duplicate
    dup_src = setts[10]
    setts.append(Settlement(
        settlement_id=dup_src.settlement_id,
        txn_id=dup_src.txn_id,
        settlement_date=dup_src.settlement_date,
        amount=dup_src.amount,
        bank_ref=dup_src.bank_ref,
    ))

    # G4 Orphan refund
    orphan_ts = datetime(2026, 3, 12, 9, 15, 0)
    orphan_amt = Decimal("2750.00")
    txns.append(Transaction(
        txn_id="RFN99999",
        timestamp=orphan_ts.isoformat(),
        amount=str(orphan_amt),
        currency="INR",
        type="refund",
        customer_id="CUST9001",
        status="captured",
    ))
    setts.append(Settlement(
        settlement_id="STLR99999",
        txn_id="RFN99999",
        settlement_date="2026-03-13",
        amount=str(-orphan_amt),
        bank_ref="BANKREF999999",
    ))

    rng.shuffle(txns)
    rng.shuffle(setts)
    return txns, setts


def _write_csv(path: Path, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    fieldnames = list(asdict(rows[0]).keys())
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(asdict(r))


def main() -> None:
    txns, setts = build()
    _write_csv(DATA_DIR / "transactions.csv", txns)
    _write_csv(DATA_DIR / "settlements.csv", setts)
    print(f"Wrote {len(txns)} transactions and {len(setts)} settlements to {DATA_DIR}")


if __name__ == "__main__":
    main()
