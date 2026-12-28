"""Materiais da obra (D-04, design/10b; GD 2026-12-27): na proporção do progresso, com soma exata, sem ciclo e com trilha de estoque."""
from decimal import Decimal
from unittest import mock

from companies import construction, params, stock, trade
from companies.audit import audit_companies
from companies.constants import StockOperation
from companies.models import ConstructionJob, ConstructionWork, StockItem, StockMovement, WorkWage
from players import registry

from .test_construction import ConstructionBase

D = Decimal


class MaterialsTests(ConstructionBase):
    construction_materials = True
    _given = 0

    def give(self, **products):
        for product, quantity in products.items():
            type(self)._given += 1
            res = stock.credit_stock(self.build, product, quantity, origin="test", key=f"mat{self._given}", reference_kind="test", reference_id=str(self._given))
            self.assertTrue(res.ok, res)

    def have(self, product):
        return StockItem.objects.filter(company_id=self.build, product__key=product).values_list("quantity", flat=True).first() or 0

    def used(self, product):
        return -sum(StockMovement.objects.filter(reference_kind="construction_work", product__key=product).values_list("delta", flat=True))

    def finish(self, limit=400):
        for _ in range(limit):
            self.set_state(self.mason, energy=D(100), nutrition=D(100), health=D(100), burnout=D(0))
            self.assertTrue((res := self.builder_work()).ok, res)
            if ConstructionJob.objects.latest("pk").status == "completed":
                return
        self.fail("a obra não terminou")

    def test_the_bill_is_one_unit_per_ten_works_and_is_frozen_when_the_work_starts(self):
        self.assertEqual(construction.bill_of("low_density_simple"), {"cement": 5, "wood": 5})
        self.assertEqual(construction.bill_of("commercial_5"), {"construction_materials": 80})
        self.assertEqual(set(params.CONSTRUCTION_MATERIALS_PER_10_WORKS), set(params.CONSTRUCTION_PROJECTS))             # nenhuma obra esquecida
        self.start()
        with mock.patch.object(params, "CONSTRUCTION_MATERIALS_PER_10_WORKS", {}):
            self.assertEqual(construction.active_job(self.build).materials, {"cement": 5, "wood": 5})

    def test_without_stock_the_work_is_blocked_before_spending_energy_and_pays_nothing(self):
        self.start()
        self.set_state(self.mason, energy=D(100))
        self.assertIn("CONSTRUCTION_NO_MATERIALS", registry.check_action(self.mason.pk, "work", None).blocked_by)
        self.give(cement=2)                                                                                             # falta a madeira
        res = self.builder_work()
        self.assertEqual((res.ok, res.code), (False, "CONSTRUCTION_NO_MATERIALS"))
        self.assertEqual((WorkWage.objects.filter(player=self.mason).count(), ConstructionWork.objects.count(), self.have("cement")), (0, 0, 2))
        self.assertEqual(self.state(self.mason).energy, D(100))

    def test_what_is_reserved_for_a_sale_is_not_available_to_the_work(self):
        """Achado num ensaio (2026-12-27): com o cimento todo anunciado, a obra tentava usá-lo e o Trabalhar quebrava em vez de ser recusado."""
        self.give(cement=5, wood=5)
        self.start()
        stock.register_reservation_provider("teste", lambda company_id, product_id: 5)
        self.addCleanup(stock.unregister_reservation_provider, "teste")
        res = self.builder_work()
        self.assertEqual((res.ok, res.code), (False, "CONSTRUCTION_NO_MATERIALS"))
        self.assertEqual(self.have("cement"), 5)

    def test_two_builders_with_the_same_wage_number_do_not_confuse_the_audit(self):
        """O nº do salário é por jogador: a auditoria juntava o material de dois operários e acusava obra em ordem (ensaio de 2026-12-27)."""
        second = self.new_player("pedreira")
        self.hire(second, company=self.build, salary=1_000)
        self.give(cement=5, wood=5)
        self.start()
        with mock.patch.object(construction, "progress_per_work", self._pace(D(10))):
            for who in (self.mason, second, self.mason, second):
                self.assertTrue((res := self.builder_work(who)).ok, res)
        self.assertEqual(ConstructionWork.objects.values("sequence").distinct().count(), 2)
        self.assertEqual((self.used("cement"), self.codes()), (4, set()))

    def test_the_whole_work_takes_exactly_its_bill_whatever_the_pace(self):
        for pace in (1, D("0.37"), D("7.3")):
            with self.subTest(pace=pace), mock.patch.object(construction, "progress_per_work", self._pace(pace)):
                before = self.used("cement"), self.used("wood")
                self.give(cement=7, wood=5)
                self.start()
                self.finish()
                self.assertEqual((self.used("cement") - before[0], self.used("wood") - before[1]), (5, 5))
                self.assertEqual(self.codes(), set())
        self.assertEqual((self.have("cement"), self.have("wood")), (6, 0))                                                # o que sobra continua na empresa

    @staticmethod
    def _pace(pace):
        from core.breakdown import Calc
        return lambda *a, **k: Calc("progress_base_per_work", D(2) * pace).result()

    def test_the_work_goes_only_as_far_as_the_stock_covers_and_resumes_after_restocking(self):
        self.give(cement=1, wood=9)
        self.start()
        with mock.patch.object(construction, "progress_per_work", self._pace(D(8))):                                    # 16 pontos por trabalho; 1 de cimento cobre 20
            first, second = self.builder_work(), self.builder_work()
            self.assertEqual(first.detail["hooks"][construction.ACTION_HOOK]["progress"], D(16))
            self.assertEqual((second.detail["hooks"][construction.ACTION_HOOK]["progress"], second.detail["hooks"][construction.ACTION_HOOK]["limited_by"]), (D(20), ["CONSTRUCTION_NO_MATERIALS"]))
            self.assertEqual(self.builder_work().code, "CONSTRUCTION_NO_MATERIALS")
            self.assertEqual(construction.status_of(self.build)["active"]["materials"]["cement"], {"total": 5, "used": 1, "stock": 0, "missing": 4})
            self.give(cement=4)
            self.assertEqual(self.builder_work().detail["hooks"][construction.ACTION_HOOK]["progress"], D(36))
        self.assertEqual((self.used("cement"), self.used("wood")), (2, 2))
        self.assertEqual({m.operation for m in StockMovement.objects.filter(reference_kind="construction_work")}, {StockOperation.INPUT_CONSUMPTION.value})

    def test_a_cancelled_work_does_not_give_materials_back(self):
        self.give(cement=5, wood=5)
        self.start()
        self.builder_work()
        construction.cancel_job(construction.active_job(self.build).pk)
        self.assertEqual((self.have("cement"), self.have("wood")), (4, 4))
        self.assertEqual(self.codes(), set())

    def test_the_company_buys_only_what_its_stars_can_use(self):
        self.assertIsNone(trade.purchase_refusal(self.build, "cement"))
        self.assertEqual(trade.purchase_refusal(self.build, "construction_materials").code, "NO_VALID_USE")
        self.assertEqual(trade.purchase_refusal(self.build, "wheat").code, "NO_VALID_USE")

    def test_the_audit_flags_tampered_materials(self):
        from django.db import connection
        self.give(cement=5, wood=5)
        self.start()
        self.builder_work()
        self.assertEqual(self.codes(), set())
        with connection.cursor() as cur:
            cur.execute("UPDATE companies_stockmovement SET delta = -2 WHERE reference_kind = %s", ["construction_work"])
        self.assertLessEqual({"CONSTRUCTION_MATERIALS_MISMATCH", "CONSTRUCTION_MATERIALS_TOTAL"}, {f["code"] for f in audit_companies().findings})
        self.audit_companies_at_end = False

    def test_turned_off_nothing_is_consumed(self):
        with mock.patch.object(params, "CONSTRUCTION_CONSUMES_MATERIALS", False):
            self.start()
        self.assertTrue(self.builder_work().ok)
        self.assertEqual(self.used("cement"), 0)
