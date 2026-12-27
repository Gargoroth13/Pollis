"""Preço dinâmico, limites e leis de preço (P-03; mandato do GD de 2026-12-27, 2.4 e 2.5)."""
from decimal import Decimal

from django.test import SimpleTestCase

from catalog.services import get_product
from companies import finance
from core import ticks
from legislation import catalog as laws
from legislation.constants import LawStatus
from legislation.models import Law, Proposal
from market import params, pricing, rollup
from market.audit import audit_market
from market.constants import Channel
from market.models import ReferencePrice
from unittest import mock

from .test_offers import OfferBase

D = Decimal


class FormulaTests(SimpleTestCase):
    def test_circles_are_found_through_any_number_of_hands(self):
        loop = {("a", "b"), ("b", "c"), ("c", "a")}
        self.assertEqual(pricing.circular(loop | {("c", "d"), ("x", "a")}), loop)
        self.assertEqual(pricing.circular([("a", "b"), ("b", "c"), ("a", "c")]), set())

    def test_one_pair_never_decides_the_median(self):
        honest = [("s1", f"b{i}", 10, 1_000) for i in range(5)]
        self.assertEqual(pricing.weighted_median(honest + [("s2", "amigo", 10_000, 9_000)]), 1_000)
        self.assertIsNone(pricing.weighted_median([]))

    def test_the_daily_step_is_limited_both_ways_and_bounded_by_the_base(self):
        up = pricing.step(D(1000), D(1000), D(5000), D(1), D(1))
        self.assertEqual(up.value, D(1050))
        self.assertEqual(pricing.step(D(1000), D(1000), D(1), D(1), D(-1)).value, D(950))
        self.assertEqual(pricing.step(D(1000), D(4000), D(9000), D(1), D(1)).value, D(4000))
        self.assertEqual(pricing.step(D(1000), D(250), D(1), D(1), D(-1)).value, D(250))
        self.assertEqual(pricing.step(D(1000), D(1000), None, D(0), D(0)).value, D(1000))
        self.assertEqual(pricing.step(D(1000), D(2000), None, D(0), D(0)).value, D(1980))              # sem mercado, volta devagar ao preço-base

    def test_few_units_move_nothing_and_orders_need_three_people(self):
        s = pricing.signals([("s", "b", params.MIN_UNITS - 1, 100)], 0, 500, 2)
        self.assertEqual((s["confidence"], s["pressure"]), (0, 0))
        self.assertGreater(pricing.signals([], 0, 500, 3)["pressure"], 0)                              # falta de verdade: três pessoas com dinheiro parado
        full = [("s1", "a", 30, 1), ("s2", "b", 30, 1), ("s2", "c", 30, 1)]
        self.assertEqual(pricing.signals(full, 10 ** 9, 0, 0)["confidence"], 1)
        self.assertLess(pricing.signals(full, 10 ** 9, 0, 0)["pressure"], D("-0.99"))


class PricingBase(OfferBase):
    PROPOSAL = {"author_id": 1, "scope": "t", "kind": "create", "status": "enacted", "created_at": 0, "discussion_ends_at": 0}
    price_limits = True

    def setUp(self):
        super().setUp()
        self.bread, self.base = get_product("bread"), pricing.base_cents(get_product("bread"))

    def limits(self, key="bread"):
        return pricing.limits_of(get_product(key))

    def law(self, key, **values):
        Law.objects.filter(key=key).delete()
        p = Proposal.objects.create(**{**self.PROPOSAL, "law_key": key, "params": values})
        return Law.objects.create(key=key, params=values, status=LawStatus.IN_FORCE.value, in_force_since=0, proposal=p)

    def sell(self, buyer, seller, units, price, key="bread", channel=Channel.RETAIL.value):
        from market import recording
        lk = self.pay(units, price, buyer, seller)
        res = recording.record_sale(product_key=key, quantity=units, unit_price_cents=price, buyer_kind=buyer[0], buyer_id=buyer[1], seller_kind=seller[0], seller_id=seller[1], channel=channel, ledger_key=lk)
        self.assertTrue(res.ok, res)

    def close(self):
        self.clk.advance(days=1)
        ticks.advance_world()
        return ReferencePrice.objects.filter(product=self.bread).order_by("-day").first()


class LimitTests(PricingBase):
    def announce(self, price, company=None, product="bread"):
        return self.do(self.owner(company or self.shop), "create_offer", company=company or self.shop, product=product, quantity=5, unit_price_cents=price)

    def test_offers_and_orders_stay_inside_the_margins_and_the_refusal_explains(self):
        self.give(self.shop, "bread", 100)
        lim = self.limits()
        self.assertEqual((lim.reference, lim.lowest, lim.highest, lim.margin_from), (self.base, int(self.base / 2), int(self.base * D("1.8")), "category"))
        for price, ok in ((lim.lowest, True), (lim.lowest - 1, False), (lim.highest, True), (lim.highest + 1, False)):
            res = self.announce(price)
            self.assertEqual(res.ok, ok, res)
        self.assertEqual((res.code, res.detail["highest"]), ("PRICE_OUTSIDE_LIMITS", lim.highest))
        self.assertIn("upper_margin", {s["key"] for s in res.detail["explained"]["steps"]})
        order = self.do(self.third, "create_order", buyer={"kind": "player", "id": self.third.pk}, product="bread", quantity=1, unit_price_cents=lim.highest + 1)
        self.assertEqual(order.code, "PRICE_OUTSIDE_LIMITS")

    def test_the_law_of_the_product_beats_the_category_and_a_ceiling_cuts_the_top(self):
        self.law("price_margin_category:food", lower_percent="20", upper_percent="30")
        self.assertEqual((self.limits().lowest, self.limits().highest), (int(self.base * D("0.8")), int(self.base * D("1.3"))))
        self.law("price_margin_product:bread", lower_percent=None, upper_percent="10")                 # assimétrica: só a de cima é do produto
        self.assertEqual((self.limits().lowest, self.limits().highest, self.limits().margin_from), (int(self.base * D("0.8")), int(self.base * D("1.1")), "product"))
        self.law("price_ceiling:bread", cents=int(self.base) // 2)
        self.assertEqual((self.limits().lowest, self.limits().highest), (int(self.base) // 2, int(self.base) // 2))      # o teto manda, e ainda dá para vender por ele

    def test_every_product_has_its_own_laws_within_constitutional_ranges(self):
        spec = laws.get("price_margin_product:bread")
        self.assertEqual((spec.name, spec.defaults()), ("Margens de preço: Pão", {"lower_percent": None, "upper_percent": None}))
        self.assertIsNone(laws.get("price_margin_product:nada"))
        self.assertIsNone(laws.get("outra:bread"))
        self.assertEqual(laws.to_decimal(spec.param("lower_percent").maximum), 90)                    # nunca 100%: a lei não acaba com o limite
        self.assertEqual(laws.get("price_ceiling:bread").param("cents").minimum, int(self.base) // 4)
        self.assertIn("price_ceiling:bread", laws.family_keys("price_ceiling"))

    def test_what_was_announced_legally_still_sells_after_the_limits_move(self):
        self.give(self.shop, "bread", 10)
        self.capacity(100)
        offer = self.announce(self.limits().highest).detail["offer"]
        self.law("price_margin_category:food", lower_percent="10", upper_percent="10")
        res = self.do(self.third, "buy_offer", offer=offer, quantity=1, buyer={"kind": "player", "id": self.third.pk})
        self.assertTrue(res.ok, res)

    def test_a_company_in_default_cannot_sell_cheaply_to_itself(self):
        other = self.new_company(self.boss, "industrial", "Irmã")
        args = (get_product("flour"), 1, ("company", self.firm), ("company", other))
        self.assertIsNone(pricing.stripping_refusal(*args))
        with mock.patch.object(finance, "default_since", return_value=1):
            self.assertEqual(pricing.stripping_refusal(*args).code, "RELATED_SALE_BELOW_REFERENCE")
            self.assertIsNone(pricing.stripping_refusal(get_product("flour"), 10 ** 9, *args[2:]))
            self.assertIsNone(pricing.stripping_refusal(*args[:3], ("company", self.shop)))


class ReferenceTests(PricingBase):
    def crowd(self, n=4):
        return [self.new_player(f"cliente{i}") for i in range(n)]

    def rich(self, players):
        for p in players:
            self.fund(p, 100_000)
        return players

    def test_real_sales_move_the_reference_a_little_each_day_and_the_base_stays(self):
        price = int(self.base * 2)
        for p in self.rich(self.crowd()):
            self.sell(("player", p.pk), ("company", self.shop), 20, price)
        row = self.close()
        self.assertEqual((row.units, row.buyers, row.sellers, row.market_cents, row.confidence), (80, 4, 1, price, D("0.5")))
        self.assertEqual(row.price_cents, (self.base * D("1.05")).quantize(D("0.0001")))
        self.assertGreater(self.close().price_cents, row.price_cents)                                   # a janela é de 7 dias
        self.assertEqual(pricing.base_cents(get_product("bread")), self.base)
        self.assertEqual(self.limits().reference, ReferencePrice.objects.filter(product=self.bread).latest("day").price_cents)
        shown = pricing.view(self.bread)
        self.assertEqual(len(shown["history"]), 2)
        self.assertGreater(shown["trend_percent"], 0)
        self.assertTrue(audit_market().ok, audit_market().findings)

    def test_related_and_circular_sales_have_no_influence(self):
        twin = self.new_company(self.third, "industrial", "Outra do mesmo dono")
        self.fund(self.boss, 100_000)
        self.sell(("company", twin), ("company", self.shop), 500, int(self.base * 4), channel=Channel.INTER_COMPANY.value)
        mill = self.new_company(self.worker, "industrial", "Terceira")
        self.sell(("company", mill), ("company", self.shop), 50, int(self.base * 4), channel=Channel.INTER_COMPANY.value)
        self.sell(("company", self.shop), ("company", mill), 50, int(self.base * 4), channel=Channel.INTER_COMPANY.value)
        row = self.close()
        self.assertEqual((row.units, row.excluded_related, row.excluded_circular, row.market_cents), (0, 500, 100, None))
        self.assertLessEqual(row.price_cents, self.base)

    def test_announcements_and_cancelled_orders_change_nothing(self):
        self.give(self.firm, "flour", 5)
        self.assertTrue(self.do(self.boss, "create_offer", company=self.firm, product="flour", quantity=5, unit_price_cents=pricing.limits_of(get_product("flour")).highest).ok)
        for p in self.rich(self.crowd()):
            order = self.do(p, "create_order", buyer={"kind": "player", "id": p.pk}, product="bread", quantity=30, unit_price_cents=self.limits().highest).detail["order"]
            self.assertTrue(self.do(p, "cancel_order", order=order).ok)
        self.assertEqual(self.close().price_cents, self.base)
        self.assertEqual(ReferencePrice.objects.get(product__key="flour").price_cents, pricing.base_cents(get_product("flour")))

    def test_funded_orders_of_three_people_raise_a_scarce_product(self):
        for p in self.rich(self.crowd(3)):
            self.assertTrue(self.do(p, "create_order", buyer={"kind": "player", "id": p.pk}, product="bread", quantity=30, unit_price_cents=int(self.base)).ok)
        self.assertEqual(self.close().ordered, 0)                                                        # precisa ficar um dia inteiro aberta
        row = self.close()
        self.assertEqual((row.ordered, row.pressure), (90, 1))
        self.assertGreater(row.price_cents, self.base)

    def test_a_closed_day_is_never_recomputed(self):
        self.close()
        day = ReferencePrice.objects.latest("day").day
        self.assertEqual(pricing.close_day(day, self.clk.now()), 0)
        ReferencePrice.objects.filter(product=self.bread).update(price_cents=self.base * 3)
        self.assertIn("REFERENCE_MOVED_TOO_MUCH", {f["code"] for f in audit_market().findings})
        self.audit_market_at_end = False
