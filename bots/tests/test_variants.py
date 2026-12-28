"""Variações de um ensaio: valem só dentro dele, e só o que a lei permitiria."""
from bots import variants
from companies import params
from django.test import TestCase
from legislation import laws


class VariantTests(TestCase):
    def test_laws_and_tables_change_only_inside_the_rehearsal(self):
        rate = lambda: laws.in_force_value("sales_tax", "percent", "10")                      # noqa: E731
        zero = {str(n): 0 for n in params.AUTOMATIC_SALES_PER_STAR}
        with variants.override({"sales_tax": {"percent": 5}}, {"automatic_sales_per_star": zero}):
            self.assertEqual((rate(), params.AUTOMATIC_SALES_PER_STAR[1]), ("5", 0))
        self.assertEqual((rate(), params.AUTOMATIC_SALES_PER_STAR[1]), ("10", 5))

    def test_a_single_number_is_restored_too(self):
        from market import params as market
        before = market.REFERENCE_CEILING
        with variants.override({}, {"reference_ceiling": 1.5}):
            self.assertEqual(str(market.REFERENCE_CEILING), "1.5")
        self.assertEqual(market.REFERENCE_CEILING, before)
        with self.assertRaises(ValueError), variants.override({}, {"reference_ceiling": 0}):
            pass

    def test_what_the_law_would_refuse_is_refused(self):
        for bad in ({"sales_tax": {"percent": 51}}, {"sales_tax": {"cents": 5}}, {"nothing": {"percent": 5}}, {"sales_tax": {}}, {"sales_tax": 5}):
            with self.assertRaises(ValueError), variants.override(bad, {}):
                pass
        for bad in ({"admin_capacity_per_star": {"1": 10}}, {"salary": {"1": 1}}):
            with self.assertRaises(ValueError), variants.override({}, bad):
                pass
