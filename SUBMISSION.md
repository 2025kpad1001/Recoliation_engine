# Onelab AI Fitness Assessment — Submission Index

Everything the assessment asked for, in one place.

| # | Item | File |
|---|------|------|
| 1 | Brainstorming thread | [`submission/1_brainstorming_thread.md`](submission/1_brainstorming_thread.md) |
| 2 | Distilled prompt | [`submission/2_distilled_prompt.md`](submission/2_distilled_prompt.md) |
| 3 | Claude Code thread | [`submission/3_claude_code_thread.md`](submission/3_claude_code_thread.md) |
| 4 | Test cases | [`submission/4_test_cases.md`](submission/4_test_cases.md) + [`tests/test_reconcile.py`](tests/test_reconcile.py) |
| 5a | Working output — code | This repo |
| 5b | Working output — deployed link | See deployment steps in [`README.md`](README.md#deploy-to-streamlit-cloud) |
| 5c | Working output — demo video script | [`submission/5_demo_video_script.md`](submission/5_demo_video_script.md) |
| 5d | 3 sentences on what it gets wrong in production | [`submission/6_production_caveats.md`](submission/6_production_caveats.md) |

## Quick start

```bash
python3 -m pip install -r requirements.txt
python3 src/generate_data.py        # generates data/*.csv
PYTHONPATH=src python3 -m pytest tests/ -v   # 14 tests, all green
streamlit run app.py
```

## Assumptions

In [`docs/ASSUMPTIONS.md`](docs/ASSUMPTIONS.md). The important ones, in one sentence each:

- Join key is `txn_id`. Money is `decimal.Decimal`. Refunds are negative
  on bank side, positive on platform side, compare absolutes.
- Month window is hard — a settlement one day past month-end is a
  spillover, not a match.
- Duplicate detection is strict on `settlement_id`.
- Orphan refund is a heuristic: no same-customer sale at or above the
  refund amount.
- 0.01 tolerance is hardcoded; production would be per-currency config.
