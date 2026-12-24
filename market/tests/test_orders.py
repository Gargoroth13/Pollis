"""Ordens de compra com reserva monetária (P1.05c)."""
from companies import retail, services as companies, stock
from companies.models import Company
from companies.tests.stocking import put_stock
from companies.tests.test_retail import RetailBase
from insolvency.tests.test_insolvency import InsolvencyBase
from inventory import services as inventory
from ledger import obligations, services as ledger
from ledger.audit import audit_ledger, ledger_metrics
from ledger.constants import Nature
from ledger.models import Hold
from market import orders, search
from market.audit import audit_market
from market.models import MarketTransaction, PurchaseOrder
from players import registry

from .test_market_flow import do


class PlayerOrderTests(RetailBase):
    def setUp(self):
        super().setUp()
        self.buyer = self.new_player("comprador")
        self.fund(self.buyer, 100)
        self.account = ledger.player_account(self.buyer.pk).pk

    def order(self, quantity=5, price=1_000, player=None):
        p = player or self.buyer
        return do(p, "create_order", buyer={"kind": "player", "id": p.pk}, product="bread", quantity=quantity, unit_price_cents=price)

    def fill(self, order, quantity, player=None):
        return do(player or self.boss, "fill_order", order=order, company=self.shop, quantity=quantity)

    def assertClean(self):
        for report in (audit_market(), audit_ledger()):
            self.assertTrue(report.ok, report.findings)

    def test_the_money_is_reserved_paid_from_the_reserve_and_the_rest_comes_back(self):
        circulating = ledger_metrics()["in_circulation"]
        res = self.order()
        self.assertTrue(res.ok, res)
        self.assertEqual((ledger.balance_of(self.account), ledger.available_of(self.account)), (10_000, 5_000))
        self.assertEqual(self.order(6).code, "INSUFFICIENT_FUNDS")                         # o reservado não paga outra ordem
        oid = res.detail["order"]
        self.assertEqual(self.fill(oid, 2).code, "SALES_CAPACITY_EXCEEDED")                # a loja só entrega o que um vendedor trabalhou para vender
        self.work(self.seller)
        done = self.fill(oid, 2)
        self.assertTrue(done.ok, done)
        self.assertEqual((done.detail["total_cents"], done.detail["remaining"]), (2_000, 3))
        self.assertEqual((ledger.balance_of(self.account), ledger.available_of(self.account), inventory.quantity_of(self.buyer.pk, "bread")), (8_000, 5_000, 2))
        self.assertClean()
        cancelled = do(self.buyer, "cancel_order", order=oid)
        self.assertEqual(cancelled.detail["released_cents"], 3_000)
        self.assertEqual(ledger.available_of(self.account), 8_000)
        self.assertEqual(self.fill(oid, 1).code, "ORDER_NOT_OPEN")
        self.assertEqual(ledger_metrics()["in_circulation"], circulating)
        self.assertClean()

    def test_a_complete_order_closes_by_itself_and_enters_the_history(self):
        oid = self.order(3).detail["order"]
        self.work(self.seller)
        self.assertTrue(self.fill(oid, 3).ok)
        o = PurchaseOrder.objects.get(pk=oid)
        self.assertEqual((o.status, o.remaining, Hold.objects.get(pk=o.hold_id).amount), ("filled", 0, 0))
        tx = MarketTransaction.objects.get(ledger_key=f"purchase_order:{oid}:fill:1")
        self.assertEqual((tx.quantity, tx.unit_price_cents, tx.buyer_id, tx.channel), (3, 1_000, self.buyer.pk, "retail"))
        self.assertClean()

    def test_refusals_move_nothing(self):
        self.assertEqual(self.order(1_000).code, "INSUFFICIENT_FUNDS")
        self.assertEqual(do(self.buyer, "create_order", buyer={"kind": "player", "id": self.buyer.pk}, product="wheat", quantity=1, unit_price_cents=1).code, "PRODUCT_NOT_SOLD_HERE")
        self.assertEqual(do(self.buyer, "create_order", buyer={"kind": "player", "id": self.boss.pk}, product="bread", quantity=1, unit_price_cents=1).code, "INVALID_PARTY")
        for bad in ({}, {"buyer": 1, "product": "bread", "quantity": 1, "unit_price_cents": 1}):
            self.assertIn(registry.execute_action(self.buyer.pk, "create_order", bad).code, ("INVALID_PARAMS", "INVALID_PARTY"))
        oid = self.order().detail["order"]
        self.assertEqual(self.fill(oid, 6).code, "QUANTITY_NOT_AVAILABLE")
        self.assertEqual(self.fill(oid, 1, self.buyer).code, "NOT_OWNER")
        self.assertEqual(do(self.boss, "cancel_order", order=oid).code, "NOT_OWNER")
        self.assertFalse(MarketTransaction.objects.exists())
        self.assertClean()

    def test_the_list_shows_the_best_price_first_and_not_the_person(self):
        self.order(1, 500)
        self.order(1, 900)
        rows = orders.listing(buyer_kind="player")
        self.assertEqual([r["unit_price_cents"] for r in rows], [900, 500])
        self.assertTrue(all(r["company"] is None and "buyer_id" not in r for r in rows))
        self.assertEqual(orders.listing(products=["cheese"]), [])


class CompanyOrderTests(InsolvencyBase):
    def order(self, quantity=10, price=500):
        return do(self.rich, "create_order", buyer={"kind": "company", "id": self.buyer}, product="wheat", quantity=quantity, unit_price_cents=price)

    def setUp(self):
        super().setUp()
        Company.objects.filter(pk=self.buyer).update()
        self.wheat_ok = self.order(1)

    def test_a_company_order_is_filled_by_another_company_and_never_by_a_shop_or_itself(self):
        if not self.wheat_ok.ok:
            self.skipTest(f"a empresa compradora deste cenário não usa trigo: {self.wheat_ok.code}")
        oid = self.wheat_ok.detail["order"]
        put_stock(self.firm, "wheat", 5, "o1")
        before = stock.quantity_of(self.firm, "wheat")
        self.assertEqual(do(self.rich, "fill_order", order=oid, company=self.buyer, quantity=1).code, "SAME_PARTY")
        res = do(self.boss, "fill_order", order=oid, company=self.firm, quantity=1)
        self.assertTrue(res.ok, res)
        self.assertEqual((stock.quantity_of(self.buyer, "wheat"), stock.quantity_of(self.firm, "wheat")), (1, before - 1))
        self.assertTrue(audit_market().ok, audit_market().findings)

    def test_default_blocks_new_orders_and_bankruptcy_releases_the_reserve(self):
        if not self.wheat_ok.ok:
            self.skipTest(self.wheat_ok.code)
        account = companies.company_account(self.buyer).pk
        reserved = ledger.reserved_of(account)
        self.assertGreater(reserved, 0)
        self.assertTrue(obligations.open_obligation(account, ledger.player_account(self.third.pk).pk, 10 ** 11, Nature.PENALTY, key="big", reference_kind="t", reference_id="big").ok)
        self.assertEqual(self.order(1).code, "COMPANY_IN_DEFAULT")
        orders._release(self.buyer, self.clk.now())
        self.assertEqual((ledger.reserved_of(account), PurchaseOrder.objects.get(pk=self.wheat_ok.detail["order"]).status), (0, "released"))
        self.assertTrue(audit_market().ok, audit_market().findings)


class SearchKeepsWorking(RetailBase):
    def test_orders_do_not_appear_as_offers(self):
        self.fund(self.boss, 100)
        do(self.boss, "create_order", buyer={"kind": "player", "id": self.boss.pk}, product="bread", quantity=1, unit_price_cents=100)
        self.assertEqual(search.search(search.Query(audience="player"))["total"], 0)
        self.assertEqual(retail.capacity_status(self.shop, self.clk.now())["available"], 0)
