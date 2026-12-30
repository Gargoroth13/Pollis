"""Subsídio setorial (11 §11.1; 09 §29): a União paga parte da compra no Varejo, dentro da lei e do caixa, sem beneficiar parte relacionada."""
from unittest import mock

from budget import debt
from catalog.services import get_product
from ledger import services as ledger
from ledger.models import Entry
from ledger.tests.base import fund_account
from legislation.tests.enact import enact
from market import subsidy
from market.audit import audit_market
from players import registry

from .test_offers import OfferBase


class SubsidyTests(OfferBase):
    PRICE = 500

    def setUp(self):
        super().setUp()
        self.capacity(100)
        self.audit_companies_at_end = False                                       # a capacidade de venda do teste é simulada
        self.buyer, self.keeper = self.worker, self.owner(self.shop)
        self.union = ledger.union_account()
        fund_account(self.union, 1_000_000)

    def cash(self, player):
        return ledger.balance_of(ledger.player_account(player.pk).pk)

    def buy(self, player, offer, quantity=2):
        return registry.execute_action(player.pk, "buy_offer", {"offer": offer, "quantity": quantity, "buyer": {"kind": "player", "id": player.pk}})

    def on_sale(self):
        self.give(self.shop, "bread", 10)
        return self.offer(self.shop, "bread", 10, self.PRICE)

    def law(self, percent):
        enact("sector_subsidy:food", {"percent": percent}, self.keeper.pk)

    def test_without_a_law_nobody_pays_for_anybody(self):
        offer = self.on_sale()
        self.assertTrue(self.buy(self.buyer, offer).ok)
        self.assertFalse(Entry.objects.filter(nature="subsidy").exists())

    def test_the_union_pays_its_share_and_the_shop_receives_the_full_price(self):
        offer, price = self.on_sale(), self.PRICE
        self.law(50)
        before, union = self.cash(self.buyer), ledger.balance_of(self.union.pk)
        res = self.buy(self.buyer, offer)
        self.assertTrue(res.ok, res)
        ref = subsidy.pricing.reference_of(get_product("bread"))
        paid = int(min(price, ref) * 2 / 2)
        self.assertEqual(res.detail["subsidy_cents"], paid)
        self.assertEqual(before - self.cash(self.buyer), 2 * price - paid)
        self.assertEqual(union - ledger.balance_of(self.union.pk), paid - res.detail["tax_cents"])
        self.assertEqual(res.detail["seller_received_cents"] + res.detail["tax_cents"], 2 * price)
        self.assertTrue(audit_market().ok, audit_market().findings)

    def test_who_only_affords_the_reduced_price_can_buy(self):
        offer, price = self.on_sale(), self.PRICE
        self.law(50)
        poor = self.new_player("pobre")
        fund_account(ledger.player_account(poor.pk), price * 6 // 10 + 1)
        self.assertTrue(self.buy(poor, offer, 1).ok)

    def test_the_owner_the_empty_treasury_and_the_government_in_default_get_nothing(self):
        self.on_sale()
        self.law(75)
        product = get_product("bread")
        self.assertIsNotNone(subsidy.quote(product, 1, self.PRICE, self.buyer.pk, self.shop))
        self.assertIsNone(subsidy.quote(product, 1, self.PRICE, self.keeper.pk, self.shop))                      # o Dono comprando de si mesmo
        with mock.patch.object(debt, "discretionary_refusal", return_value=object()):
            self.assertIsNone(subsidy.quote(product, 1, self.PRICE, self.buyer.pk, self.shop))
        with mock.patch.object(ledger, "available_of", return_value=0):
            self.assertIsNone(subsidy.quote(product, 1, self.PRICE, self.buyer.pk, self.shop))
        expensive = subsidy.quote(product, 1, self.PRICE * 1_000, self.buyer.pk, self.shop)
        self.assertLessEqual(expensive.value, subsidy.pricing.reference_of(product))                             # preço alto não rende mais subsídio


class ReachTests(SubsidyTests):
    """O caso da auditoria do GD (2026-12-30, 6.1): R$ 12 no bolso, produto de R$ 20, subsídio de 50% → sai por R$ 10 e cabe."""
    PRICE = 2_000

    def setUp(self):
        super().setUp()
        self.poor = self.new_player("doze reais")
        fund_account(ledger.player_account(self.poor.pk), 1_200)
        self.offer_id = self.on_sale()

    def seen(self, **q):
        from market import search
        return [r["offer"] for r in search.cheapest_per_product(search.Query(purpose="food", audience="player", **q))]

    def bot_targets(self):
        import random
        from bots import targets
        with mock.patch("companies.retail.selling_now", return_value={self.shop: 100}):
            return [t for t in targets.candidates(self.poor.pk, "buy_offer", random.Random(1)) if t["offer"] == self.offer_id]

    def test_the_bot_finds_and_buys_what_the_subsidy_puts_within_reach(self):
        self.assertEqual((self.seen(wallet=1_200), self.bot_targets()), ([], []))                    # sem a lei, não cabe
        self.law(50)
        self.assertEqual(self.seen(max_price=1_200), [])                                             # o filtro antigo, pelo preço anunciado, escondia a oferta
        self.assertEqual(self.seen(wallet=1_200), [self.offer_id])
        found = self.bot_targets()
        self.assertEqual([t["quantity"] for t in found], [1])                                         # uma cabe; duas custariam R$ 20
        self.assertTrue(registry.execute_action(self.poor.pk, "buy_offer", found[0]).ok)
        self.assertEqual(self.cash(self.poor), 200)

    def test_the_wallet_limit_agrees_with_the_purchase_at_every_price(self):
        self.law(50)
        bread = get_product("bread")
        ref = int(subsidy.pricing.reference_of(bread))
        for money in (0, 1, 999, 1_200, ref // 2, ref, ref * 2):
            top = subsidy.announced_limit(bread, money)
            self.assertLessEqual(subsidy.net_total(bread, 1, top, self.poor.pk, self.shop), money)
            self.assertGreater(subsidy.net_total(bread, 1, top + 1, self.poor.pk, self.shop), money)

    def test_a_treasury_that_runs_out_covers_only_part_of_the_units(self):
        self.law(50)
        bread = get_product("bread")
        self.assertEqual(subsidy.affordable_units(bread, 2_000, self.poor.pk, self.shop, 5_000, 10), 5)
        free = 1_500
        with mock.patch.object(ledger, "available_of", return_value=free):                                 # a União só cobre uma unidade e meia
            self.assertEqual(subsidy.affordable_units(bread, 2_000, self.poor.pk, self.shop, 5_000, 10), 3)       # 3 × 20 − 15 = 45
            self.assertEqual(subsidy.net_unit(bread, 2_000), 1_000)
        with mock.patch.object(ledger, "available_of", return_value=0):
            self.assertEqual(subsidy.announced_limit(bread, 1_200), 1_200)

    def test_the_owner_has_no_subsidy_and_his_reach_is_the_full_price(self):
        self.law(50)
        self.assertEqual(subsidy.affordable_units(get_product("bread"), 2_000, self.keeper.pk, self.shop, 5_000, 10), 2)

    def test_the_market_page_shows_what_the_player_pays(self):
        from market import search
        self.law(50)
        row = next(r for r in search.search(search.Query(audience="player"))["offers"] if r["offer"] == self.offer_id)
        self.assertEqual((row["unit_price_cents"], row["net_unit_price_cents"]), (2_000, 1_000))

    def test_the_food_indicators_name_the_product_and_separate_the_prices(self):
        from bots import circulation, indicators
        self.law(50)
        day = indicators.food_day()
        self.assertEqual((day["product"], day["unit_price_cents"], day["net_unit_price_cents"]), ("bread", 2_000, 1_000))
        self.assertEqual(day["day_cost_announced_cents"], 2 * day["day_cost_cents"])
        start = circulation.last_seq()
        self.assertIsNone(indicators.prices_of("bread", start, circulation.last_seq())["paid_cents"])            # ninguém comprou: não é preço zero
        self.buy(self.poor, self.offer_id, 1)
        got = indicators.prices_of("bread", start, circulation.last_seq())
        self.assertEqual((got["announced_cents"], got["paid_cents"], got["paid_after_subsidy_cents"], got["units_sold"]), (2_000, 2_000, 1_000, 1))

    def test_the_quick_food_cost_is_the_same_the_full_search_finds(self):
        from bots import purpose
        from catalog import services as catalog
        from inventory.basket import daily_nutrition_need
        from market import search
        for percent in (None, 50):
            if percent:
                self.law(percent)
            rows = search.cheapest_per_product(search.Query(purpose="food", audience="player"))
            slow = int(min(r["net_unit_price_cents"] / float(catalog.food_of(r["product"]).nutrition_amount) for r in rows) * float(daily_nutrition_need().value))
            self.assertEqual(purpose.day_of_food(), slow)
        self.assertGreater(slow, 0)
