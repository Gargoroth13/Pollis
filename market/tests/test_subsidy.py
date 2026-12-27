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
