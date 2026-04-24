# Onelab Payments Reconciliation

A small Streamlit app that reconciles a payments platform's transaction feed
against a bank's settlement feed and surfaces the gaps that break month-end
books.

Built for the Onelab AI Fitness Assessment. See `submission/` for the full
brainstorming thread, distilled prompt, Claude Code execution thread, demo
script, and the "what it gets wrong in production" note.

## What it does

Given two CSVs — one from the payments platform, one from the bank — it
finds and categorises every reason the two sides don't line up:

| Bucket                     | What it means                                                                     |
|---------------------------|------------------------------------------------------------------------------------|
| **Matched**                | `txn_id` joins both sides and amounts agree within 0.01 tolerance.                |
| **Spillover**              | Txn is in the month window, settlement date isn't (usually next month).           |
| **Duplicate**              | Same `settlement_id` appears more than once in the settlement file.               |
| **Rounding drift (batch)** | Every row in a settlement-date group matches, but the summed totals differ.       |
| **Rounding variance (row)**| A single row's platform/bank amount diff exceeds tolerance.                       |
| **Orphan refund**          | Refund recorded with no sale from the same customer at or above the refund value. |
| **Unmatched txn**          | Platform has a row, bank has no settlement.                                       |
| **Unmatched settlement**   | Bank has a row, platform has no transaction.                                      |

The sample data ships with one of each of the four assessment-spec gaps
planted: a March 30 txn settling on April 2, a 7-row batch whose sums drift
by 0.016, a duplicated settlement row, and a refund with no parent sale.

## Quickstart

```bash
# 1. Install
python3 -m pip install -r requirements.txt

# 2. Generate sample data (rewrites data/*.csv, deterministic seed)
python3 src/generate_data.py

# 3. Run the tests
PYTHONPATH=src python3 -m pytest tests/ -v

# 4. Run the app
streamlit run app.py
```

Open http://localhost:8501, pick **Use bundled sample data**, click
**Run reconciliation**. You should see: 131 matched rows, 1 spillover, 2
duplicate rows, 1 batch rounding drift group, 1 orphan refund.

## Deploy to Streamlit Cloud

1. Push this folder to a new GitHub repo (public or private).
2. Go to https://share.streamlit.io and sign in with GitHub.
3. **New app** → select the repo → entry point `app.py` → **Deploy**.
4. First boot takes ~90 seconds while dependencies install. After that it's
   live at `https://<your-username>-<repo>.streamlit.app`.

No environment variables are required. The sample CSVs are bundled in the
repo so the deployed app works out of the box.

## Project layout

```
onelab-recon/
├── app.py                    Streamlit UI
├── requirements.txt
├── README.md
├── .streamlit/
│   └── config.toml
├── src/
│   ├── __init__.py
│   ├── reconcile.py          pure reconciliation engine (no Streamlit deps)
│   └── generate_data.py      synthetic CSV generator, deterministic seed
├── tests/
│   ├── conftest.py
│   └── test_reconcile.py     14 tests, all green
├── data/
│   ├── transactions.csv      generated
│   └── settlements.csv       generated
├── docs/
│   └── ASSUMPTIONS.md        every assumption I'm relying on
└── submission/
    ├── 1_brainstorming_thread.md
    ├── 2_distilled_prompt.md
    ├── 3_claude_code_thread.md
    ├── 4_test_cases.md
    ├── 5_demo_video_script.md
    └── 6_production_caveats.md    the "what it gets wrong in production" note
```

## Assumptions

Full list in `docs/ASSUMPTIONS.md`. Headlines:

- Join key is `txn_id`. The platform owns it; the bank echoes it.
- Money is handled as `decimal.Decimal` throughout. No floats.
- Refunds are negative on the bank side, positive on the platform side
  (flagged by `type='refund'`). Absolute values are compared.
- The month window is hard. A settlement one day past month-end is a
  spillover, not a match.
- "Orphan refund" is a heuristic (no same-customer sale at or above the
  refund amount). In a production system the platform would tag the parent
  txn id; we don't have that here.
- Tolerance is a module-level constant (`Decimal("0.01")`). A real
  multi-currency system would pull this from config per currency.

## What it gets wrong in production

Three sentences per the assessment:

1. **It assumes txn_id is the join key on both sides** — real bank feeds
   often drop, truncate or rename the platform's id (especially through
   intermediaries like card networks or acquirer gateways), so a production
   tool needs a secondary matcher on amount + date-window + merchant-id with
   configurable confidence thresholds.
2. **The orphan-refund heuristic is wrong at the margins** — it flags any
   refund without a same-customer sale >= the refund amount, but real
   merchants run partial refunds, split refunds, and refunds against sales
   made through different customer ids (guest checkout, account merges); a
   production tool needs the parent txn id propagated through the refund
   record or an explicit exceptions workflow.
3. **It doesn't know about fees, FX, or chargebacks** — the bank settles net
   of interchange, scheme fees, and FX spreads, and chargebacks arrive as
   their own settlement rows weeks after the original sale, so "platform
   amount == bank amount" within 0.01 tolerance will throw false positives
   in any market where the merchant processes in a currency other than its
   settlement currency or accepts cards at all.

## Running the tests

```bash
PYTHONPATH=src python3 -m pytest tests/ -v
```

14 tests cover: the 4 planted gap types, unmatched sides, happy path,
missing columns, empty frames, bad decimal strings, and an end-to-end
integration test that runs the generator and asserts all 4 gaps are found.
