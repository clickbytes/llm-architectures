# Calculate an optional USD token charge

Use `benchmark.billing.charge_usd` with one complete, reconciled usage record
and one frozen rate card that applies to all of its usage. The calculator
returns a `Decimal` in USD, or `None` when a charge is unavailable. It sums
each bucket's count times its rate and divides the total by one million.

Supply four disjoint measured counts as nonnegative integers. `uncached` is
ordinary input, `cached` is cached input read, `cache_creation` is input
written to cache, and `output` includes any reasoning already counted as
output. Give a known zero explicitly. The calculator accepts `Decimal` rates
in USD per million tokens and requires a rate for each positive count. Set
`homogeneous_cache_creation=True` only if all cache writes share the given
rate. Account for all the usage in the trial, including retries. See the
[benchmark data contract](README.md#data-contract) and [accounting sources](README.md#reconcile-a-captured-series).

This example uses fictitious usage counts and prices.

```python
from decimal import Decimal

from benchmark.billing import charge_usd

charge = charge_usd(
    {"uncached": 500_000, "cached": 125_000, "cache_creation": 80_000, "output": 200_000},
    {"uncached": Decimal("2.00"), "cached": Decimal("0.20"),
     "cache_creation": Decimal("3.75"), "output": Decimal("5.00")},
    currency="USD",
    homogeneous_cache_creation=True,
)
# This sample charge is Decimal("2.325").
```

Use `None` for an unavailable charge when usage is incomplete, when currencies
or rates are uncertain, or when the bill uses multiple tiers, other fees, or
unresolved discounts. Pass `rates=None` when there is no applicable flat rate
card. Preserve the reconciled counts and the approved rate card separately.
The calculator performs no per-event rounding. Compare the resulting charge
with the independent billing ledger before using it in a measured series.
Keep the exact decimal for reconciliation and follow the benchmark's numeric
or `null` contract when exporting trial data.
