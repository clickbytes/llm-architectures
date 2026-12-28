"""Calculate an optional USD token charge from a frozen single-rate card."""

from collections.abc import Mapping
from decimal import Context, Decimal, DecimalException, Inexact, InvalidOperation, MAX_EMAX, MIN_EMIN, localcontext


BUCKETS = frozenset(("uncached", "cached", "cache_creation", "output"))


def charge_usd(buckets, rates, *, currency=None, homogeneous_cache_creation=False):
    """Return the exact token charge, or None when usage or applicable rates are unavailable."""
    if currency != "USD" or not isinstance(buckets, Mapping) or not isinstance(rates, Mapping):
        return None
    if buckets.keys() != BUCKETS or rates.keys() - BUCKETS:
        return None
    if any(type(count) is not int or count < 0 for count in buckets.values()):
        return None
    if any(not isinstance(rate, Decimal) or not rate.is_finite() or rate < 0 for rate in rates.values()):
        return None
    if buckets["cache_creation"] and homogeneous_cache_creation is not True:
        return None

    active = {name: count for name, count in buckets.items() if count}
    if active.keys() - rates.keys():
        return None
    terms = [(Decimal(count), rates[name]) for name, count in active.items() if rates[name]]
    if not terms:
        return Decimal(0)

    # Preserve the span from each rate's lowest place through the largest
    # possible product, with room for a carry when summing four buckets.
    lowest = min(rate.as_tuple().exponent for _, rate in terms)
    highest = max(count.adjusted() + rate.adjusted() + 1 for count, rate in terms)
    try:
        exact = Context(prec=highest - lowest + 2, Emax=MAX_EMAX, Emin=MIN_EMIN, traps=[Inexact, InvalidOperation])
        with localcontext(exact):
            return sum(count * rate for count, rate in terms).scaleb(-6)
    except (DecimalException, ValueError, OverflowError):
        return None
