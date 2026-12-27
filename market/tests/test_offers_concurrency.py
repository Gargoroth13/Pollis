"""Corridas no Mercado (D-02): dinheiro e produto conservados sob disputa. As ordens entre linhas só o PostgreSQL garante; em SQLite as escritas são serializadas."""
from collections import Counter
from unittest import mock

from companies import services as companies, stock
from companies.constants import StockOperation
from companies.tests.stocking import put_stock
from core.clock import ManualClock, use_clock
from core.models import WorldClock
from catalog.loader import sync_catalog
from django.test import TransactionTestCase
from geography.balance import get_scenario
from geography.generator import generate_world
from geography.tests.base import SMALL
from ledger import services as ledger
from ledger.constants import Nature
from ledger.audit import audit_ledger, ledger_metrics
from ledger.tests.test_scenario_concurrency import run_together
from market import offers, rollup
from market.audit import audit_market
from market.models import Offer
from players import registry
from accounts.models import Usuario
from players.services import create_player
from players.tests.base import T0

ROUNDS = 6


def new_player(name):
    return create_player(Usuario.objects.create_user(username=name, password="x"))


class OfferRaces(TransactionTestCase):
    def setUp(self):
        free = mock.patch("market.pricing.price_refusal", return_value=None)      # aqui se testam as corridas, não os limites de preço
        free.start()
        self.addCleanup(free.stop)
        generate_world(get_scenario(**SMALL))
        sync_catalog()
        self.clk = ManualClock(T0)
        cm = use_clock(self.clk)
        cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        WorldClock.load()
        WorldClock.objects.update(anchor_game=T0, world_processed_until=T0)
        for name in ("companies.params.MAX_COMPANIES_OF_TYPE",):
            p = mock.patch(name, 100)
            p.start()
            self.addCleanup(p.stop)
        ledger.create_scenario("mercado", {"player": 100_000_000})
        self.assertTrue(ledger.activate_scenario("mercado", ("player",)).ok)
        stock.unregister_reservation_provider(offers.PROVIDER)
        rollup.unregister_supply_provider(offers.PROVIDER)
        offers.register()
        self.seller, self.a, self.b = (self.rich(n) for n in ("vend", "ca", "cb"))
        self.farm = self.company(self.seller, "matrix", "Fazenda")
        self.mill_a, self.mill_b = self.company(self.a, "industrial", "Moinho A"), self.company(self.b, "industrial", "Moinho B")
        self.keys = 0

    def rich(self, name):
        p = new_player(name)
        return p

    def company(self, owner, kind, name):
        res = companies.found_company(owner.pk, kind, name, 0)
        self.assertTrue(res.ok, res)
        self.assertTrue(companies.fund_company(owner.pk, res.detail["company"], 10_000_000).ok)
        return res.detail["company"]

    def refill(self, qty):
        self.keys += 1
        have = stock.quantity_of(self.farm, "wheat")
        if have:
            self.assertTrue(stock.debit_stock(self.farm, "wheat", have, operation=StockOperation.SALE, destination="x", key=f"z{self.keys}", reference_kind="t", reference_id=1).ok)
        put_stock(self.farm, "wheat", qty, f"r{self.keys}")

    def at(self, player, action, **target):
        def run():
            with use_clock(self.clk):
                return registry.execute_action(player.pk, action, target)
        return run

    def announce(self, qty):
        res = self.at(self.seller, "create_offer", company=self.farm, product="wheat", quantity=qty, unit_price_cents=100)()
        self.assertTrue(res.ok, res)
        return res.detail["offer"]

    def buy(self, player, mill, offer, qty):
        return self.at(player, "buy_offer", offer=offer, quantity=qty, buyer={"kind": "company", "id": mill})

    def clean(self, circulating):
        self.assertEqual(ledger_metrics()["in_circulation"], circulating)
        for report in (audit_ledger(), audit_market()):
            self.assertTrue(report.ok, report.findings)

    def test_two_buyers_never_take_more_than_there_is(self):
        circulating = ledger_metrics()["in_circulation"]
        for _ in range(ROUNDS):
            self.refill(10)
            before = stock.quantity_of(self.mill_a, "wheat") + stock.quantity_of(self.mill_b, "wheat")
            offer = self.announce(10)
            jobs = run_together(self.buy(self.a, self.mill_a, offer, 7), self.buy(self.b, self.mill_b, offer, 7))
            self.assertEqual(Counter(j.result.code for j in jobs), Counter({"OK": 1, "QUANTITY_NOT_AVAILABLE": 1}))
            self.assertEqual(stock.quantity_of(self.mill_a, "wheat") + stock.quantity_of(self.mill_b, "wheat") - before, 7)
            self.assertEqual((stock.quantity_of(self.farm, "wheat"), Offer.objects.get(pk=offer).remaining), (3, 3))
            self.assertTrue(self.at(self.seller, "cancel_offer", offer=offer)().ok)
        self.clean(circulating)

    def test_two_announcements_cannot_promise_the_same_units(self):
        for _ in range(ROUNDS):
            self.refill(10)
            make = self.at(self.seller, "create_offer", company=self.farm, product="wheat", quantity=7, unit_price_cents=100)
            jobs = run_together(make, make)
            self.assertEqual(Counter(j.result.code for j in jobs), Counter({"OK": 1, "INSUFFICIENT_STOCK": 1}))
            self.assertTrue(self.at(self.seller, "cancel_offer", offer=Offer.objects.get(status="open").pk)().ok)

    def test_cancelling_during_a_purchase_ends_in_one_of_the_two_orders(self):
        circulating, seen = ledger_metrics()["in_circulation"], Counter()
        for _ in range(ROUNDS):
            self.refill(10)
            offer = self.announce(10)
            bought, cancelled = (j.result for j in run_together(self.buy(self.a, self.mill_a, offer, 4), self.at(self.seller, "cancel_offer", offer=offer)))
            self.assertTrue(cancelled.ok, cancelled)
            self.assertIn(bought.code, ("OK", "OFFER_NOT_OPEN"))
            seen[bought.code] += 1
            self.assertEqual(stock.quantity_of(self.farm, "wheat"), 6 if bought.ok else 10)
            self.assertEqual(cancelled.detail["released"], 6 if bought.ok else 10)
        self.clean(circulating)

    def test_a_decree_during_a_purchase_either_sells_before_or_refuses(self):
        """Falência × compra: a mesma ordem de travas (empresa antes da oferta) impede venda depois do decreto e estoque prometido na liquidação."""
        from django.db import transaction
        from companies.models import Company
        circulating = ledger_metrics()["in_circulation"]

        def decree():
            with use_clock(self.clk), transaction.atomic():
                Company.objects.select_for_update().get(pk=self.farm)
                offers._release(self.farm, self.clk.now())
                Company.objects.filter(pk=self.farm).update(status="liquidating")
        for _ in range(ROUNDS):
            self.refill(10)
            offer = self.announce(10)
            bought, _none = (j.result for j in run_together(self.buy(self.a, self.mill_a, offer, 4), decree))
            self.assertIn(bought.code, ("OK", "OFFER_NOT_OPEN"))
            row = Offer.objects.get(pk=offer)
            self.assertEqual((row.status, stock.quantity_of(self.farm, "wheat")), ("released", 6 if bought.ok else 10))
            Company.objects.filter(pk=self.farm).update(status="operating")
        self.clean(circulating)

    def test_crossed_purchases_between_two_companies_never_deadlock(self):
        """A compra de B e B compra de A ao mesmo tempo: as empresas são travadas em ordem crescente, não na ordem comprador → vendedor."""
        farm_b = self.company(self.b, "matrix", "Fazenda B")
        both = mock.patch("companies.trade.purchase_refusal", return_value=None)
        both.start()
        self.addCleanup(both.stop)
        for _ in range(ROUNDS):
            self.refill(5)
            self.keys += 1
            put_stock(farm_b, "wheat", 5, f"b{self.keys}")
            mine = self.announce(5)
            other = self.at(self.b, "create_offer", company=farm_b, product="wheat", quantity=5, unit_price_cents=100)().detail["offer"]
            jobs = run_together(self.buy(self.b, farm_b, mine, 1), self.buy(self.seller, self.farm, other, 1))
            self.assertEqual([j.result.code for j in jobs], ["OK", "OK"])
            for p, o in ((self.seller, mine), (self.b, other)):
                self.assertTrue(self.at(p, "cancel_offer", offer=o)().ok)

    def test_the_same_money_does_not_pay_two_purchases(self):
        poor = new_player("pobre")
        mill = self.company(poor, "industrial", "Moinho Pobre")
        cash = companies.company_account(mill).pk
        ledger.transfer(cash, ledger.union_account().pk, ledger.balance_of(cash) - 500, Nature.PENALTY, key="empobrece", reference_kind="t", reference_id=1)
        self.refill(20)
        offer = self.announce(20)
        jobs = run_together(self.buy(poor, mill, offer, 4), self.buy(poor, mill, offer, 4))
        self.assertEqual(Counter(j.result.code for j in jobs), Counter({"OK": 1, "INSUFFICIENT_FUNDS": 1}))
        self.assertEqual(ledger.balance_of(cash), 100)
