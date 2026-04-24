# What this tool would get wrong in production

The three-sentence summary required by the assessment, plus a longer
read.

## The three sentences

1. **It assumes `txn_id` is the join key on both sides.** Real bank feeds
   drop, truncate, or rename the platform's id (especially through
   intermediaries like card networks or acquirer gateways), so a production
   tool needs a secondary matcher on amount + date-window + merchant-id with
   configurable confidence thresholds.

2. **The orphan-refund heuristic is wrong at the margins.** It flags any
   refund without a same-customer sale greater than or equal to the refund
   amount, but real merchants run partial refunds, split refunds, and
   refunds against sales made through different customer ids (guest
   checkout, account merges); a production tool needs the parent txn id
   propagated through the refund record or an explicit exceptions workflow.

3. **It doesn't know about fees, FX, or chargebacks.** The bank settles
   net of interchange, scheme fees, and FX spreads, and chargebacks arrive
   as their own settlement rows weeks after the original sale, so
   "platform amount == bank amount" within 0.01 tolerance will throw false
   positives in any market where the merchant processes in a currency
   other than its settlement currency or accepts cards at all.

## The longer read

### What it would silently get wrong

- **Clock drift between systems.** The platform timestamp is the
  payment-gateway clock; the bank's settlement date is from a different
  clock. Near-midnight payments can end up on the "wrong" day from the
  bank's perspective and look like spillovers when they're not.

- **Partial settlements.** A single txn can be split across multiple
  settlement rows (common for high-value merchants whose daily volume
  exceeds bank batch ceilings). The current matcher would flag both
  settlement rows as duplicates.

- **Dispute reversals.** A sale settles, later disputes, and the bank
  posts a reversal settlement. The reversal has a different id and a
  negative amount. The matcher would treat it as an unmatched settlement.

- **Test-mode transactions.** Many platforms mix live and test data in
  the same feed. Test transactions never hit the bank. The matcher
  treats them as unmatched txns.

### What it explicitly can't do yet

- Multi-currency reconciliation
- Fee breakouts (the bank's net amount vs. the platform's gross)
- Banking calendar awareness (weekends, holidays per currency)
- Authorisation vs. capture semantics
- Real bank file formats — we only consume a CSV we designed ourselves.
  Real formats are MT940, BAI2, or a different CSV per acquirer.
- Authorisation hold reconciliation

### What would break first at scale

- `decimal.Decimal` sums in a Python loop are fine at 100k rows,
  questionable at 1M, and awful at 10M. The natural upgrade is to move
  the matching step to DuckDB or Polars and keep Decimal only at the
  edges.
- The orphan-refund detector is O(refunds × customers). Groupby helps
  but eventually you want an index.
- Streamlit's file upload widget holds the whole file in memory. For a
  5 GB bank file, that's a non-starter — you'd need streaming ingest.

### What would be merely annoying

- The 0.01 tolerance is hardcoded. A multi-currency system needs
  per-currency config (JPY has no minor unit, BHD has three minor units).
- No audit log. In a regulated environment, every decision the matcher
  makes needs to be reproducible and signed off.
- The "gap" buckets are presented flat. In a real ops workflow you'd
  want to triage them — age them, assign them, track resolution.
