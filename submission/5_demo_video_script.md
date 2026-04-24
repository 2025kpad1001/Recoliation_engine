# Demo video — 75-second script + storyboard

Record with Loom / QuickTime / OBS. Target length: **60-90 seconds**.
Recording resolution: 1920×1080 or 1440×900. Pick your native desktop resolution
and don't scale.

## Setup checklist (do this before hitting record)

- [ ] `streamlit run app.py` running on `http://localhost:8501`
- [ ] Browser zoomed so the KPI row fits the fold
- [ ] Sidebar on "Use bundled sample data", `month_start=2026-03-01`,
      `month_end=2026-03-31`
- [ ] Second terminal open with `tests/` already cd'd into (for the test run shot)
- [ ] Close Slack, email, notifications. Full screen the browser.

## Script

Each beat is 8-12 seconds. Read the narration in one natural breath.
Italics are the screen action.

---

**Beat 1 — 0:00 to 0:10 · Problem framing**
*[Hero shot: app sidebar visible, main area on the "Pick a data source" empty state.]*

> "The books for a payments company aren't balancing at month end. They
> know every transaction they processed. They know what the bank says
> arrived. The two should line up, but they don't. This tool finds out
> why."

---

**Beat 2 — 0:10 to 0:20 · Kick it off**
*[Click **Run reconciliation** in the sidebar. KPI tiles animate in.]*

> "Point it at the platform's transactions and the bank's settlements.
> 132 transactions, 133 settlements, 131 matched, net gap of one and a
> half paise. So most of it reconciles — we're hunting for the exceptions."

---

**Beat 3 — 0:20 to 0:32 · Spillover**
*[Click to expand "Spillover" bucket. Table shows TXN99001, amount 1499, settlement_date 2026-04-02.]*

> "First gap: a transaction dated March 30 that only settled on April 2.
> Within the bank's normal T+2 window, but it crosses the month boundary —
> so at March-end close, the transaction is on the platform's books and
> the settlement isn't. Not a bug, just a timing break. Accounting knows
> how to handle these once they're surfaced."

---

**Beat 4 — 0:32 to 0:44 · Duplicate**
*[Expand "Duplicate settlements". Two rows of STL00011, identical.]*

> "Second: the exact same settlement row twice. Same settlement id, same
> transaction, same amount, same bank reference. This is an SFTP replay —
> the bank's file transfer retried and the ingestor took it twice. The
> tool surfaces both rows and deduplicates before matching so the
> duplicate doesn't inflate the matched count."

---

**Beat 5 — 0:44 to 0:56 · Rounding drift**
*[Expand "Rounding drift (batch level)". One row: 2026-03-16, 13 rows, drift 0.016.]*

> "Third: this one is sneaky. Every row in the March 16 batch matches
> within tolerance. But when you sum the platform's total versus the
> bank's total for that day, they're off by one and a half paise. The
> platform stores amounts to 4 decimals, the bank rounds at 2. No single
> row looks wrong — only the sum does. These are the ones naive
> reconcilers miss."

---

**Beat 6 — 0:56 to 1:08 · Orphan refund**
*[Expand "Orphan refunds". One row: RFN99999, 2750.00, customer CUST9001.]*

> "Last one: a refund for 2750 to customer 9001, with no sale from that
> customer anywhere in the file. Probably a legit refund against a
> February sale that wasn't uploaded. Can't auto-resolve, but now the
> operations team knows exactly which record to chase."

---

**Beat 7 — 1:08 to 1:15 · Close**
*[Cut to terminal. Run: `PYTHONPATH=src pytest tests/ -v` — 14 green.]*

> "14 tests, all green. Full source, test cases, assumptions doc, and
> the 'what it gets wrong in production' note are in the submission
> folder."

---

## Post-production

- Trim dead air at start and end.
- No music. No intro card. No outro card.
- Upload to Loom (easiest share), or export MP4 at 1080p H.264 for a
  static link.
- Name the file `onelab-recon-demo.mp4`.

## If you're recording a GIF instead

Use Kap or CleanShot. Crop to the main content area (hide OS chrome).
Record the same 7 beats, minus the closing terminal shot. Target under
10 MB and 60 fps downsampled to 15 fps.
