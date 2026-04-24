# Brainstorming thread — Onelab AI Fitness Assessment

> **What this is:** the raw LLM back-and-forth from the brainstorm session,
> before I distilled anything into a single prompt. Uncleaned, dead ends
> included, per the assignment instructions.

---

**Me:**
Onelab assessment. 2 hrs. Payments company's books don't balance. They have a
transactions file from their platform and a settlements file from the bank.
They should reconcile, they don't. Need to find and explain the gaps.

No data provided — I have to generate it. Four specific gap types to plant:
(1) a txn that settled the following month, (2) a rounding diff that only
shows when summed, (3) a duplicate in one dataset, (4) a refund with no
matching original transaction.

What's the shape of this problem?

**Assistant:**
Classic reconciliation. At its core it's: join two datasets on a key, find
what doesn't match, categorise the mismatches.

The trick is the four gap types are *different shapes of mismatch* — some
surface at row level, some only at aggregate level. A good tool has to
explicitly test for each, because a naive "full outer join, show the nulls"
approach will miss the rounding drift (every row "matches" individually) and
miscount duplicates (the duplicate just appears as two matched rows).

Questions before you code:
- What's the join key? txn_id on both sides, presumably?
- What's the amount comparison? Exact, or tolerance?
- Is the month boundary a hard window or soft?
- Are refunds negative on the bank side and positive on the platform side?

**Me:**
Yeah, txn_id on both. Amount has to have tolerance — the rounding gap would
never trigger otherwise. Month window is hard, given the problem is "books
don't balance at month end". Refunds — I'll make them negative on bank,
positive on platform with a `type='refund'` flag.

**Assistant:**
Good. That gives you a clean deterministic matcher. Don't overthink it —
resist the urge to reach for fuzzy matching or ML. Every fintech reconciler
I've seen that started with fuzzy matching eventually got rewritten with
deterministic rules because "it matched 92% of rows" is worse than "it
matched 100% of the rows it could and flagged the rest".

**Me:**
Agreed. So the plan is basically:
1. Full outer join on txn_id
2. Bucket the rows: matched, unmatched_txn, unmatched_stl
3. Run separate detectors for: duplicates, spillover, batch rounding, orphan refund
4. Surface each bucket with a count and the raw rows

Wait — should the rounding detector run on the full dataset or only on matched
rows? If two rows have wildly different amounts and settle on the same day,
summing them shouldn't flag as "rounding drift".

**Assistant:**
Only matched rows. If a row is unmatched you already know there's a bigger
problem than rounding — you don't want to hide it under a drift bucket.

Also: group by settlement_date when you look for batch drift. "Batch" in
payments usually means "one day's worth of sales settled together". That's
how the bank presents it anyway.

**Me:**
OK. What about duplicate detection — strict same settlement_id, or should I
also catch "same txn_id settled twice with same amount"?

**Assistant:**
Start with strict same settlement_id. That's the actual "SFTP replay"
failure mode the spec hints at. Broader duplicate detection
(same-txn_id-settled-twice) is a different bug — could also legitimately
happen if a payment is captured in halves. Don't conflate them.

**Me:**
What about the orphan refund? The spec says "no matching original
transaction". Matching how? Same amount? Same customer? Some refund_id
field?

**Assistant:**
In real systems the refund row usually has a `parent_txn_id` pointing at
the sale. The spec doesn't mandate one, so assume you don't have it. Then
"no matching original" is necessarily heuristic. I'd go with: no sale from
the same customer_id at or above the refund amount in the file. State the
assumption clearly — that's what the spec tells you to do.

**Me:**
OK tech stack. Streamlit? Flask? I'm comfortable with both.

**Assistant:**
Streamlit. Reasons:
- The deliverable is a dashboard of tables + counts + a chart — exactly
  Streamlit's sweet spot.
- Deploys to Streamlit Cloud free tier in ~2 minutes from a GitHub push.
- No frontend boilerplate.
- File upload comes for free.

Only reason to pick Flask: you want a polished UI or you're integrating
with something else. Not the case here.

**Me:**
How am I going to handle money? Floats will eat me alive on the rounding
check.

**Assistant:**
`decimal.Decimal`. Never floats for money. Read the CSV, `.apply(lambda x:
Decimal(str(x)))` into a `amount_dec` column, do all comparisons on that.
Keep a 2dp tolerance constant (`TOLERANCE = Decimal("0.01")`).

**Me:**
Wait — if I keep amounts as Decimal inside a pandas DataFrame, will groupby
sums still work? I remember pandas doing weird things with Decimal.

**Assistant:**
Sometimes. `groupby().sum()` on a Decimal column can silently fall back to
object dtype and give you floats back in older pandas versions. Safer to
iterate: `groupby -> for (k, g) in groups: sum(g['amount_dec'], Decimal("0"))`.
It's slightly slower but you know what you're getting. At 10k rows it's
fine. At 10M rows you'd swap in a different approach.

**Me:**
Good call. OK, actually let me sanity check my rounding scenario. Say the
bank truncates to 2dp and the platform stores 4dp. If I plant:
  120.125, 85.334, 212.675, 49.996, 310.118, 75.557, 199.999
Bank stores rounded-up-at-half: 120.13, 85.33, 212.68, 50.00, 310.12,
75.56, 200.00.
Each row diff: 0.005, 0.004, 0.005, 0.004, 0.002, 0.003, 0.001.
All under my 0.01 tolerance, good.
Sum platform: 120.125 + 85.334 + 212.675 + 49.996 + 310.118 + 75.557 + 199.999 = 1053.804
Sum bank: 120.13 + 85.33 + 212.68 + 50.00 + 310.12 + 75.56 + 200.00 = 1053.82
Drift: 0.016. Yes, over tolerance. Good.

**Assistant:**
Nice. That's a clean plant — every row individually passes, only the sum
fails. Exactly what the spec asked for.

**Me:**
One thing I'm going back and forth on. Should the orphan refund be
*settlement side* (refund settled without a corresponding original sale
settlement) or *platform side* (refund recorded in transactions without a
corresponding sale)?

**Assistant:**
Spec says "a refund with no matching original transaction". That's the
platform side. The settlement may or may not exist — irrelevant to whether
the refund is orphan. I'd keep the detector purely platform-side and
document the choice.

**Me:**
Right. If I did it settlement-side I'd be mixing concerns. OK.

What about testing? pytest obviously. What's the minimum set?

**Assistant:**
One test per planted gap, one happy-path test, a couple of edge cases
(empty frames, missing column, bad decimal), and one integration test that
runs the generator and asserts all 4 gaps are detected end-to-end. That's
enough to prove the thing works without being a test-for-every-permutation
time sink.

**Me:**
One more question. "Time: 2 hours." How much polish matters?

**Assistant:**
Per the spec — "Right answer: There isn't one." They're assessing how you
think, not whether you ship a SaaS product. Polish the README and the
assumptions doc more than the pixel-perfection of the UI. Make sure the
gaps are named clearly, explained in plain English, and each has a
download-as-CSV so someone can actually act on it.

**Me:**
OK, enough brainstorming. Let me write the distilled prompt and start
building.

---

*End of brainstorming thread.*
