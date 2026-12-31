"""Variações de um ensaio: valem só dentro dele, e só o que a lei permitiria."""
from unittest import mock

from bots import variants
from companies import params
from django.test import TestCase
from legislation import laws
from market import params as market


class VariantTests(TestCase):
    def test_laws_and_tables_change_only_inside_the_rehearsal(self):
        rate = lambda: laws.in_force_value("sales_tax", "percent", "10")                      # noqa: E731
        zero = {str(n): 0 for n in params.AUTOMATIC_SALES_PER_STAR}
        with variants.override({"sales_tax": {"percent": 5}}, {"automatic_sales_per_star": zero}):
            self.assertEqual((rate(), params.AUTOMATIC_SALES_PER_STAR[1]), ("5", 0))
        self.assertEqual((rate(), params.AUTOMATIC_SALES_PER_STAR[1]), ("10", 5))

    def test_a_law_can_start_end_or_depend_on_the_treasury(self):
        from bots.session import START
        from core import clock
        from ledger import services as ledger
        percent = lambda: str(laws.in_force_value("sector_subsidy:food", "percent", 0))                                                                     # noqa: E731
        with variants.override({"sector_subsidy:food": {"percent": 50, "_from_day": 10, "_until_day": 20}}, {}):
            for day, expected in ((9, "0"), (10, "50"), (19.9, "50"), (20, "0")):
                with clock.use_clock(clock.ManualClock(START + int(day * 86_400))):
                    self.assertEqual(percent(), expected, day)
        ledger.union_account()
        with variants.override({"sector_subsidy:food": {"percent": 50, "_while_union_reais": 1}}, {}):
            self.assertEqual(percent(), "0")                                                             # União sem caixa
        self.assertTrue(variants.problems({"sector_subsidy:food": {"percent": 50, "_until_day": "x"}}, {}))

    def test_each_category_has_its_own_market_rules_only_while_the_rehearsal_runs(self):
        from decimal import Decimal as D
        from market import pricing
        up = lambda category: pricing.step(D(100), D(300), D(1_000), D(1), D(0), category).value                                                    # noqa: E731
        self.assertEqual((up("food"), up("material")), (315, 315))
        with variants.override({}, {"market": {"food": {"reference_ceiling": 2.5, "max_daily_move": 0.02, "window_days": 14, "pressure_strength": 0}}}):
            self.assertEqual((up("food"), up("material")), (250, 315))                                 # o teto novo vale na hora, e só para alimento
            self.assertEqual((market.rule("food", "window_days"), market.rule("material", "window_days")), (14, market.WINDOW_DAYS))
        self.assertEqual((up("food"), market.CATEGORY_RULES["food"]), (315, {}))
        for bad in ({"food": {"reference_ceiling": 5}}, {"food": {"reference_floor": 0.1}}, {"pets": {"window_days": 7}}, {"food": {"color": 1}}, {"food": 3}, {"food": {"window_days": True}}):
            self.assertTrue(variants.problems({}, {"market": bad}), bad)

    def test_a_single_number_is_restored_too(self):
        from market import params as market
        before = market.REFERENCE_CEILING
        with variants.override({}, {"reference_ceiling": 1.5}):
            self.assertEqual(str(market.REFERENCE_CEILING), "1.5")
        self.assertEqual(market.REFERENCE_CEILING, before)
        with self.assertRaises(ValueError), variants.override({}, {"reference_ceiling": 0}):
            pass

    def test_a_pinned_law_is_the_one_measured_even_if_the_chamber_votes_another(self):
        from core import clock
        key = "sector_subsidy:food"
        voted = lambda k: [({"percent": "2"},)] if k == key else []                                      # noqa: E731

        def read(**when):
            with mock.patch.object(laws, "_params_in_force", voted), clock.use_clock(clock.ManualClock(1_750_000_000)), variants.override({key: {"percent": 50, **when}}, {}):
                return str(laws.in_force_value(key, "percent", "0"))
        self.assertEqual([read(), read(_pinned=1), read(_pinned=1, _from_day=5)], ["2", "50", "0"])

    def test_productivity_can_be_tried_without_touching_the_game(self):
        from decimal import Decimal
        from companies import params, production
        before = production.skill_factor(Decimal(300)).value
        with variants.override({}, {"skill_production_per_level": 0.005, "specialization_production_per_point": 0.0025}):
            self.assertEqual(production.skill_factor(Decimal(300)).value, Decimal("2.5"))
            self.assertEqual(params.SPECIALIZATION_PRODUCTION_PER_POINT, Decimal("0.0025"))
        self.assertEqual(production.skill_factor(Decimal(300)).value, before)

    def test_what_the_law_would_refuse_is_refused(self):
        for bad in ({"sales_tax": {"percent": 51}}, {"sales_tax": {"cents": 5}}, {"nothing": {"percent": 5}}, {"sales_tax": {}}, {"sales_tax": 5}):
            with self.assertRaises(ValueError), variants.override(bad, {}):
                pass
        for bad in ({"admin_capacity_per_star": {"1": 10}}, {"salary": {"1": 1}}):
            with self.assertRaises(ValueError), variants.override({}, bad):
                pass
