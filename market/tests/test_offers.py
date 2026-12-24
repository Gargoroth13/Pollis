"""Ofertas do Mercado (P1.05b; mecanismo da proposta D-02): anunciar, reservar, comprar, retirar."""
from unittest import mock

from companies import services as companies, stock
from companies.constants import StockOperation
from companies.models import StockItem
from inventory import services as inventory
from ledger import services as ledger
from ledger.models import Entry
from market import offers, rollup, search
from market.models import MarketTransaction, Offer
from players import registry

from .base import MarketBase


class OfferBase(MarketBase):
    def setUp(self):
        super().setUp()
        stock.unregister_reservation_provider(offers.PROVIDER)
        rollup.unregister_supply_provider(offers.PROVIDER)
        offers.register()
        self.shop = self.new_company(self.third, "retail", "Mercearia")
        gate = mock.patch("companies.gates.operation_refusal", return_value=None)          # localização da loja é assunto de Imóveis
        gate.start()
        self.addCleanup(gate.stop)

    def new_company(self, owner, kind, name):
        res = companies.found_company(owner.pk, kind, name, 0)
        self.assertTrue(res.ok, res)
        self.assertTrue(companies.fund_company(owner.pk, res.detail["company"], 100_000_00).ok)
        return res.detail["company"]

    def give(self, company, product, qty):
        self._n = getattr(self, "_n", 0) + 1
        from catalog.services import get_product
        from companies.models import Company
        from django.db import transaction
        with transaction.atomic():
            res = stock.apply_locked(Company.objects.get(pk=company), get_product(product), qty, StockOperation.PURCHASE, origin="test", destination=f"company:{company}",
                                     key=f"give:{self._n}", reference_kind="test", reference_id=self._n, at=self.clk.now())
        self.assertTrue(res.ok, res)

    def do(self, player, action, **target):
        return registry.execute_action(player.pk, action, target)

    def owner(self, company):
        from players.models import Player
        return Player.objects.get(pk=companies.owner_of(company))

    def offer(self, company, product, qty, price):
        res = self.do(self.owner(company), "create_offer", company=company, product=product, quantity=qty, unit_price_cents=price)
        self.assertTrue(res.ok, res)
        return res.detail["offer"]

    def capacity(self, units):
        real = {"day": self.day0, "available": units, "produced": units, "used": 0, "explained": mock.Mock(to_dict=dict)}
        patch = mock.patch("companies.retail.capacity_status", return_value=real)
        patch.start()
        self.addCleanup(patch.stop)


class OfferTests(OfferBase):
    def test_a_player_buys_food_and_everything_moves_at_once(self):
        self.capacity(10)
        self.audit_companies_at_end = False                                               # a capacidade de venda do teste é simulada
        self.give(self.shop, "bread", 10)
        offer = self.offer(self.shop, "bread", 8, 500)
        buyer, shop = ledger.player_account(self.worker.pk).pk, companies.company_account(self.shop).pk
        before = ledger.balance_of(buyer), ledger.balance_of(shop), ledger.balance_of(ledger.union_account().pk)
        res = self.do(self.worker, "buy_offer", offer=offer, quantity=3, buyer={"kind": "player", "id": self.worker.pk})
        self.assertTrue(res.ok, res)
        after = ledger.balance_of(buyer), ledger.balance_of(shop), ledger.balance_of(ledger.union_account().pk)
        self.assertEqual(before[0] - after[0], 1_500)
        self.assertEqual((after[1] - before[1]) + (after[2] - before[2]), 1_500)          # líquido ao vendedor + imposto à União: nada nasce nem some
        self.assertEqual(after[2] - before[2], res.detail["tax_cents"])
        self.assertEqual((inventory.quantity_of(self.worker.pk, "bread"), stock.quantity_of(self.shop, "bread"), Offer.objects.get().remaining), (3, 7, 5))
        tx = MarketTransaction.objects.get()
        self.assertEqual((tx.channel, tx.quantity, tx.unit_price_cents), ("retail", 3, 500))

    def test_a_company_buys_an_input_it_can_use_and_only_that(self):
        farm = self.new_company(self.third, "matrix", "Fazenda")
        self.give_raw(farm, "wheat", 50)
        offer = self.offer(farm, "wheat", 50, 100)
        res = self.do(self.owner(self.firm), "buy_offer", offer=offer, quantity=20, buyer={"kind": "company", "id": self.firm})
        self.assertTrue(res.ok, res)
        self.assertEqual((stock.quantity_of(farm, "wheat"), Offer.objects.get(pk=offer).remaining), (30, 30))
        me = {"kind": "player", "id": self.worker.pk}
        self.assertEqual(self.do(self.worker, "buy_offer", offer=offer, quantity=1, buyer=me).code, "BUYER_MUST_BE_OWN_COMPANY")
        self.assertEqual(self.do(self.third, "buy_offer", offer=offer, quantity=1, buyer={"kind": "company", "id": self.shop}).code, "NO_VALID_USE")

    def give_raw(self, company, product, qty):
        self.give(company, product, qty)

    def test_offered_units_are_reserved_against_every_other_use(self):
        self.give(self.shop, "bread", 10)
        offer = self.offer(self.shop, "bread", 8, 500)
        again = self.do(self.third, "create_offer", company=self.shop, product="bread", quantity=3, unit_price_cents=1)
        self.assertEqual((again.code, again.detail["available"]), ("INSUFFICIENT_STOCK", 2))
        out = stock.debit_stock(self.shop, "bread", 3, operation=StockOperation.SALE, destination="x", key="k", reference_kind="t", reference_id=1)
        self.assertEqual((out.code, out.detail["reserved"]), ("INSUFFICIENT_STOCK", 8))
        self.assertTrue(self.do(self.third, "cancel_offer", offer=offer).ok)
        self.assertTrue(stock.debit_stock(self.shop, "bread", 3, operation=StockOperation.SALE, destination="x", key="k", reference_kind="t", reference_id=1).ok)

    def test_refusals_change_nothing(self):
        self.capacity(2)
        self.give(self.shop, "bread", 10)
        offer = self.offer(self.shop, "bread", 5, 500)
        me = {"kind": "player", "id": self.worker.pk}
        entries = Entry.objects.count()
        for quantity, code in ((6, "QUANTITY_NOT_AVAILABLE"), (3, "SALES_CAPACITY_EXCEEDED"), (0, "INVALID_PARAMS")):
            self.assertEqual(self.do(self.worker, "buy_offer", offer=offer, quantity=quantity, buyer=me).code, code)
        self.assertEqual(self.do(self.worker, "buy_offer", offer=offer, quantity=1, buyer={"kind": "player", "id": self.third.pk}).code, "RETAIL_SELLS_TO_PLAYERS")
        self.assertEqual(self.do(self.worker, "cancel_offer", offer=offer).code, "NOT_OWNER")
        self.assertEqual(self.do(self.worker, "create_offer", company=self.shop, product="bread", quantity=1, unit_price_cents=1).code, "NOT_OWNER")
        self.assertEqual(self.do(self.third, "create_offer", company=self.shop, product="steel", quantity=1, unit_price_cents=1).code, "PRODUCT_NOT_SOLD_HERE")
        self.assertEqual((Entry.objects.count(), Offer.objects.get().remaining, StockItem.objects.get(company_id=self.shop).quantity), (entries, 5, 10))

    def test_a_failure_in_the_middle_undoes_the_payment(self):
        farm = self.new_company(self.third, "matrix", "Fazenda")
        self.give(farm, "wheat", 5)
        offer = self.offer(farm, "wheat", 5, 100)
        entries = Entry.objects.count()
        with mock.patch("market.offers.recording.record_sale", return_value=offers.refuse("BOOM")):
            res = self.do(self.owner(self.firm), "buy_offer", offer=offer, quantity=5, buyer={"kind": "company", "id": self.firm})
        self.assertEqual((res.ok, res.code), (False, "BOOM"))
        self.assertEqual((Entry.objects.count(), stock.quantity_of(farm, "wheat"), Offer.objects.get(pk=offer).status), (entries, 5, "open"))

    def test_the_supply_is_the_sum_of_open_offers_and_the_shelf_goes_from_the_cheapest(self):
        self.give(self.shop, "bread", 10)
        self.offer(self.shop, "bread", 4, 700)
        self.offer(self.shop, "bread", 3, 600)
        self.assertEqual(list(rollup.supply_now().values()), [7])
        self.assertEqual([r["unit_price_cents"] for r in search.search(search.Query(product="bread"))["offers"]], [600, 700])
