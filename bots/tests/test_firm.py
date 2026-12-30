"""O Dono que administra (GD 2026-12-30): gente, salário e preço pelo que a empresa mostra. O caso que motivou: lojas com vendedores para oito vezes o que vendiam, e o pão subindo atrás da folha."""
import random
from decimal import Decimal
from unittest import mock

from bots import firm, targets, tuning
from bots.firm import Books
from catalog.models import Product
from companies.models import Company, Position, ProductionLine
from ledger import services as ledger
from ledger.tests.base import fund_account
from market import pricing
from market.models import Offer
from market.tests.test_offers import OfferBase

BASE = Books(sold=30, made=0, wages=3_000, works=6, capacity=60, essential=1, room=0.3)


class FirmTests(OfferBase):
    def setUp(self):
        super().setUp()
        self.store = Company.objects.get(pk=self.shop)
        fund_account(ledger.get_or_create_account(ledger.AccountKind.COMPANY, self.shop), 10_000_000)
        self.bread = Product.objects.get(key="bread")

    def books(self, **changes):
        return BASE._replace(**changes)

    def test_nobody_is_hired_while_there_are_hands_to_spare(self):
        self.give(self.shop, "bread", 50)
        self.assertFalse(firm.needs_staff(self.store, self.books()))                                      # metade da capacidade parada
        self.assertTrue(firm.needs_staff(self.store, self.books(sold=50)))
        self.assertTrue(firm.needs_staff(self.store, self.books(essential=0, capacity=0, sold=0)))
        self.assertFalse(firm.overstaffed(self.store, self.books(essential=3, capacity=300)))             # a primeira semana não mede a procura
        self.clk.advance(seconds=8 * 86_400)
        self.assertTrue(firm.overstaffed(self.store, self.books(essential=3, capacity=300)))
        self.assertFalse(firm.overstaffed(self.store, self.books(essential=1, capacity=300)))             # o último vendedor fica
        self.assertFalse(any(firm.needs_staff(self.store, b) and firm.overstaffed(self.store, b) for s in range(0, 100, 5) for b in [self.books(sold=s, capacity=100, essential=3)]))        # nunca contrata e dispensa ao mesmo tempo

    def test_flour_in_the_bakery_is_not_bread_to_sell(self):
        """O colapso do ensaio de 100 Bots: armazém cheio de INSUMO no dia zero, seis de sete padeiros dispensados e nenhum contratado depois, com o país sem pão."""
        self.audit_companies_at_end = False
        bakery = Company.objects.get(pk=self.new_company(self.owner(self.shop), "industrial", "Padaria"))
        ProductionLine.objects.update_or_create(company=bakery, defaults={"product": self.bread})
        self.give(bakery.pk, "flour", 480)
        self.clk.advance(seconds=8 * 86_400)
        b = firm.books(bakery, self.clk.now())
        self.assertEqual((b.room, b.shelf), (0, 0))
        self.assertFalse(firm.overstaffed(bakery, b._replace(essential=7)))
        self.assertTrue(firm.wanted(bakery))
        self.assertTrue(firm.needs_staff(bakery, b._replace(essential=1)))
        self.assertEqual(len(firm.vacancies([bakery], self.clk.now())), 1)
        for _ in range(3):
            Position.objects.create(company=bakery, kind="worker", salary=500, status="open", created_at=self.clk.now())
        self.assertEqual(firm.vacancies([bakery], self.clk.now()), [])                                      # até três vagas de cada vez
        with mock.patch("bots.business.in_short_supply", return_value=frozenset()):
            self.assertFalse(firm.needs_staff(bakery, b._replace(essential=1)))                          # sem falta e sem venda, ninguém a mais
            self.assertTrue(firm.needs_staff(bakery, b._replace(essential=1, sold=40, shelf=1.0)))       # o que está pronto acaba amanhã
            self.assertTrue(firm.overstaffed(bakery, b._replace(essential=3, sold=10, shelf=12.0)))
            gone = Position.objects.create(company=bakery, kind="worker", salary=500, status="closed", created_at=0, hired_at=1, closed_at=self.clk.now())
            self.assertFalse(firm.overstaffed(bakery, b._replace(essential=3, sold=10, shelf=12.0)))      # uma pessoa de cada vez
            gone.delete()

    def test_the_shelf_is_filled_for_three_days_of_sales(self):
        now = self.clk.now()
        with mock.patch.object(firm, "books", return_value=self.books(sold=360)):
            self.assertEqual(firm.reorder(self.store, now), (180, 360))                                     # 120 por dia
            self.assertEqual(firm.purchase(self.store, "bread", now), 360)
            self.give(self.shop, "bread", 200)
            self.assertEqual(firm.purchase(self.store, "bread", now), 160)
            self.give(self.shop, "bread", 200)
            self.assertEqual(firm.purchase(self.store, "bread", now), 0)
        with mock.patch.object(firm, "books", return_value=self.books(sold=900)):
            self.assertEqual(firm.purchase(self.store, "bread", now), 100)                                   # não passa do armazém de uma estrela
        with mock.patch.object(firm, "books", return_value=self.books(sold=0)):
            self.assertEqual(firm.reorder(self.store, now), (20, 50))

    def test_the_offer_starts_low_and_rises_when_nobody_comes(self):
        self.audit_companies_at_end = False                                                              # vagas fechadas à mão, sem a trilha de eventos
        Position.objects.exclude(kind="owner").update(status="closed", holder=None, closed_at=0)
        now, first = self.clk.now(), firm.first_wage()
        with mock.patch.object(firm, "worth_of_a_work", return_value=None):
            self.assertEqual(firm.wage_offer(self.store, "salesperson", self.books(), now), first)
            Position.objects.create(company=self.store, kind="salesperson", salary=1_000, status="closed", created_at=now, closed_at=now)
            self.assertEqual(firm.wage_offer(self.store, "salesperson", self.books(), now), 1_250)
        with mock.patch.object(firm, "worth_of_a_work", return_value=Decimal(700)):
            self.assertEqual(firm.wage_offer(self.store, "salesperson", self.books(), now), 700)                # ninguém paga mais do que o trabalho rende

    def test_idle_hands_do_not_raise_the_price(self):
        """A mesma folha com metade das vendas: o custo da unidade não dobra."""
        busy, slow = self.books(sold=60, capacity=60), self.books(sold=10, capacity=60)
        with mock.patch.object(firm, "material_cost", return_value=Decimal(1_000)):
            a, b = firm.costs(self.store, "bread", busy), firm.costs(self.store, "bread", slow)
        self.assertEqual(a["variable"], b["variable"])
        self.assertLess(b["full"] - b["variable"], 2 * (a["full"] - a["variable"]))

    def price(self, before, days, **changes):
        Offer.objects.filter(company=self.store).delete()
        if before:
            Offer.objects.create(company=self.store, product=self.bread, unit_price_cents=before, quantity=1, remaining=1, status="cancelled", created_by=1, created_at=0, closed_at=1)
        with mock.patch.object(firm, "stock_days", return_value=days), mock.patch.object(firm, "material_cost", return_value=Decimal(1_000)):
            return firm.asking_price(self.store, self.bread, self.books(**changes), self.clk.now())

    def test_the_shelf_sets_the_price(self):
        ref = int(pricing.reference_of(self.bread))
        self.assertEqual(self.price(ref, 3), ref)
        self.assertEqual(self.price(ref, 1), int(ref * Decimal("1.05")))
        self.assertLess(self.price(ref, 20), ref)
        limits = pricing.limits_of(self.bread)
        floor = firm.Decimal(1_000) / (1 - firm.legal.sales_tax_rate())
        cheap = ref
        for _ in range(60):
            cheap = self.price(cheap, 20)
        self.assertGreaterEqual(cheap, max(limits.lowest, int(floor)))                                               # encalhado baixa até o custo do material, não abaixo
        self.assertLessEqual(self.price(limits.highest, 0.5), limits.highest)

    def test_the_owner_sees_only_useful_options(self):
        now = self.clk.now()
        view = targets.View(self.owner(self.shop).pk, random.Random(1), now)
        with mock.patch.object(firm, "books", return_value=self.books(sold=60, capacity=60)):
            self.give(self.shop, "bread", 20)
            self.audit_companies_at_end = False
            Position.objects.filter(company=self.store, status="open").delete()
            found = targets.ENUMERATORS["open_position"](view)
            self.assertEqual([(t["kind"], t["company"]) for t in found], [("salesperson", self.shop)])
        with mock.patch.object(firm, "books", return_value=self.books()):
            self.assertEqual(targets.ENUMERATORS["open_position"](view), [])
        with tuning.override({"management": 0}):
            self.assertTrue(targets.ENUMERATORS["open_position"](view))
