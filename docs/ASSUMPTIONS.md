# Assumptions

Every assumption the reconciliation engine relies on, explicit. The spec
says "there are no wrong ones as long as you name them" — so I'm naming
them.

## Data model

**T1. Join key is `txn_id`.** The payments platform issues it, the bank
echoes it on the settlement. No fuzzy matching. If `txn_id` is missing on
either side, the row goes to the unmatched bucket — we don't try to rescue
it via amount + date + merchant matching.

**T2. Schemas are fixed.**
- `transactions.csv`: `txn_id, timestamp, amount, currency, type,
  customer_id, status`
- `settlements.csv`: `settlement_id, txn_id, settlement_date, amount,
  bank_ref`

Extra columns are ignored. Missing required columns raise a `ValueError`.

**T3. `type` is `"sale"` or `"refund"` on the transaction side.** Anything
else is accepted but not considered in the orphan-refund detector.

## Money

**M1. Amounts are `decimal.Decimal`.** Read from CSV as strings, coerced
via `Decimal(str(x))`. Never floats.

**M2. Refund sign convention.** Platform stores refund amounts as positive
numbers with `type='refund'`. The bank reports negative numbers for
refunds (money leaving the merchant account). All amount comparisons are
done on absolute values.

**M3. Tolerance is 0.01.** Hardcoded module-level constant. Intended to
cover sub-paisa/cent arithmetic noise from the bank's rounding. In
production this would be config, per currency.

## Time windows

**W1. Month boundary is hard.** A transaction with a `timestamp` inside
`[month_start, month_end]` but a `settlement_date` outside that window is
a **spillover**, not a match. This is the common "last day of the month
settled next week" failure mode.

**W2. Settlement is usually T+1 or T+2.** The sample generator follows
this but the engine doesn't require it. Any settlement date works as long
as it falls inside the configured month window.

**W3. Weekends and bank holidays are ignored.** The generator treats every
day as a settlement day. A real system would use a banking calendar for
the currency in question.

## Gap detectors

**D1. Duplicate = strict settlement_id.** If the same `settlement_id`
appears more than once, every instance goes to the `duplicates` bucket.
We do **not** conflate this with "same txn_id settled twice with the
same amount" — that's a different (and rarer) bug, easy to add later if
needed.

**D2. Orphan refund = no matching sale from same customer.** Specifically:
there is no row with `type='sale'`, the same `customer_id`, and an
`amount >= refund_amount`. This is a heuristic. In a production system
the platform would emit a `parent_txn_id` on the refund row, which makes
the check exact. Without it, the heuristic can misfire on:
  - refunds against sales made in a prior month not in the file
  - partial refunds (sum of refunds > sale)
  - split refunds across two original sales
  - same-customer guest-checkout or account-merge situations

**D3. Batch rounding drift is grouped by `settlement_date`.** The "batch"
is the day's worth of sales the bank settles together. If every row in a
day's group matches within tolerance but the summed platform total
differs from the summed bank total by more than tolerance, the whole
group is flagged.

**D4. Detectors are independent.** A duplicate settlement is only in the
duplicates bucket — it's also deduplicated before the matching step, so
it doesn't also inflate the matched count. An orphan refund may appear
*both* in `orphan_refunds` (platform-side view) and in `matched`
(settlement-side view) if the bank did post the refund — that's
intentional: both lenses are useful.

## Edge cases

**E1. Empty inputs produce an empty result**, not an error.

**E2. Bad decimal strings** (like `"not-a-number"`) become `None` and the
row flows into whichever bucket it lands in naturally. The engine doesn't
crash on malformed money.

**E3. Timezone is ignored.** Timestamps are parsed as naive. In production
you'd care about UTC vs. local settlement cutoffs.

## Out of scope

- Multi-currency reconciliation
- FX conversions
- Fee splitting (interchange, scheme fees)
- Chargebacks and reversals
- Partial settlements
- Cross-merchant payouts
- Real bank file formats (MT940, BAI2, CSV-per-acquirer)
- Authentication, auditing, access control
