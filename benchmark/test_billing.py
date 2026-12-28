import unittest
from decimal import Decimal, localcontext

from benchmark.billing import charge_usd


class BillingTests(unittest.TestCase):
    def setUp(self):
        # Synthetic quantities and prices for testing the calculation.
        self.buckets = dict(uncached=500_000, cached=125_000, cache_creation=80_000, output=200_000)
        self.rates = dict(uncached=Decimal("2.00"), cached=Decimal("0.20"),
                          cache_creation=Decimal("3.75"), output=Decimal("5.00"))

    def test_charges_four_disjoint_buckets_once(self):
        result = charge_usd(self.buckets, self.rates, currency="USD", homogeneous_cache_creation=True)
        self.assertIsInstance(result, Decimal)
        self.assertEqual(result, Decimal("2.325"))

    def test_precision_is_independent_of_active_decimal_context(self):
        buckets = dict(uncached=1, cached=0, cache_creation=0, output=1)
        rates = dict(uncached=Decimal("0.0012345"), output=Decimal("123456789.123456789"))
        with localcontext() as context:
            context.prec = 2
            result = charge_usd(buckets, rates, currency="USD")
        self.assertEqual(result, Decimal("123.456789124691289"))

    def test_explicit_zero_buckets_need_no_rates(self):
        buckets = dict(uncached=0, cached=0, cache_creation=0, output=0)
        self.assertEqual(charge_usd(buckets, {}, currency="USD"), Decimal(0))
        self.assertIsNone(charge_usd(buckets, None, currency="USD"))

    def test_positive_cache_writes_need_one_confirmed_rate(self):
        for confirmed in (False, None, "true"):
            with self.subTest(confirmed=confirmed):
                self.assertIsNone(charge_usd(self.buckets, self.rates, currency="USD",
                                             homogeneous_cache_creation=confirmed))
        rates = {name: rate for name, rate in self.rates.items() if name != "cache_creation"}
        self.assertIsNone(charge_usd(self.buckets, rates, currency="USD", homogeneous_cache_creation=True))

    def test_rejects_missing_ambiguous_or_overlapping_counts(self):
        for buckets in (dict(uncached=1, cached=0, output=1), self.buckets | {"reasoning": 1},
                        self.buckets | {"cached": None}, self.buckets | {"output": True},
                        self.buckets | {"output": -1}, self.buckets | {"output": 1.0}):
            with self.subTest(buckets=buckets):
                self.assertIsNone(charge_usd(buckets, self.rates, currency="USD", homogeneous_cache_creation=True))

    def test_rejects_unknown_currencies_tiers_and_invalid_rates(self):
        for currency in (None, "EUR", "usd"):
            with self.subTest(currency=currency):
                self.assertIsNone(charge_usd(self.buckets, self.rates, currency=currency,
                                             homogeneous_cache_creation=True))
        for rate in (None, True, 2.0, Decimal("-1"), Decimal("NaN"), Decimal("Infinity"),
                     {"short": Decimal("1"), "long": Decimal("2")}):
            with self.subTest(rate=rate):
                self.assertIsNone(charge_usd(self.buckets, self.rates | {"uncached": rate}, currency="USD",
                                             homogeneous_cache_creation=True))
        self.assertIsNone(charge_usd(self.buckets, self.rates | {"tier": "unknown"}, currency="USD",
                                     homogeneous_cache_creation=True))
