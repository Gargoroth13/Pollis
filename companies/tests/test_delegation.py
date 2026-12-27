"""Administradores com poderes e limites, profissões com diploma e arquitetos (mandato do GD de 2026-12-27, 4.5 e 4.7)."""
from decimal import Decimal

from companies import architects, capacity, construction, delegation, services, stock
from companies.audit import audit_companies
from companies.models import CompanyAdministrator, DelegatedAct, Position
from ledger import services as ledger
from ledger.constants import Nature
from ledger.models import Entry
from market.models import Offer
from players import registry
from schools import university
from skills.models import PlayerSkill

from .test_retail import RetailBase


class DelegationBase(RetailBase):
    def setUp(self):
        super().setUp()
        self.manager = self.new_player("gerente")
        university.grant_diploma(self.manager.pk, "administration", scenario="teste", at=0)
        self.fund(self.manager, 1_000)

    def do(self, who, action, **target):
        return registry.execute_action(who.pk, action, target)

    def employ(self, player, company, kind):
        position = self.do(self.boss, "open_position", company=company, kind=kind, salary_cents=1_000, requirements={}).detail["position"]
        application = self.do(player, "apply_position", position=position).detail["application"]
        res = self.do(self.boss, "approve_application", application=application)
        self.assertTrue(res.ok, res)
        return position

    def empower(self, *permissions, limit=10_000, company=None):
        return self.do(self.boss, "grant_administrator", company=company or self.shop, player=self.manager.pk, permissions=list(permissions), daily_limit_cents=limit)


class AdministratorTests(DelegationBase):
    def test_the_job_needs_a_diploma_and_the_powers_need_the_job(self):
        position = self.do(self.boss, "open_position", company=self.shop, kind="administrator", salary_cents=1_000, requirements={}).detail["position"]
        self.assertEqual(self.do(self.other, "apply_position", position=position).code, "DIPLOMA_REQUIRED")
        self.assertEqual(self.empower("offers").code, "NOT_AN_ADMINISTRATOR")
        self.do(self.boss, "approve_application", application=self.do(self.manager, "apply_position", position=position).detail["application"])
        self.assertEqual(self.empower("mandar em tudo").code, "INVALID_PERMISSIONS")
        self.assertEqual(self.do(self.manager, "grant_administrator", company=self.shop, player=self.manager.pk, permissions=["hire"], daily_limit_cents=1).code, "NOT_OWNER")
        self.assertTrue(self.empower("offers").ok)
        self.assertEqual(self.empower("offers").code, "NOTHING_CHANGES")

    def test_each_power_opens_only_its_own_door(self):
        self.employ(self.manager, self.shop, "administrator")
        offer = dict(company=self.shop, product="bread", quantity=5, unit_price_cents=1_000)
        self.assertEqual(self.do(self.manager, "create_offer", **offer).code, "NOT_OWNER")
        self.assertTrue(self.empower("offers").ok)
        res = self.do(self.manager, "create_offer", **offer)
        self.assertTrue(res.ok, res)
        self.assertEqual(self.do(self.manager, "open_position", company=self.shop, kind="salesperson", salary_cents=1, requirements={}).code, "PERMISSION_NOT_GRANTED")
        self.assertEqual(self.do(self.manager, "distribute_profit", company=self.shop, amount_cents=1).code, "NOT_OWNER")           # decisão patrimonial: nunca delegada
        self.assertEqual(self.do(self.manager, "upgrade_company", company=self.shop).code, "NOT_OWNER")
        act = DelegatedAct.objects.get()
        self.assertEqual((act.player_id, act.permission, act.action, act.reference), (self.manager.pk, "offers", "create_offer", str(res.detail["offer"])))
        self.assertTrue((res := self.do(self.boss, "cancel_offer", offer=res.detail["offer"])).ok, res)
        self.assertEqual(DelegatedAct.objects.count(), 1)                                                                              # o Dono não gera registro
        self.assertTrue(audit_companies().ok, audit_companies().findings)

    def test_hiring_and_dismissing(self):
        self.employ(self.manager, self.shop, "administrator")
        self.empower("hire", "salaries")
        position = self.do(self.manager, "open_position", company=self.shop, kind="salesperson", salary_cents=500, requirements={}).detail["position"]
        clerk = self.new_player("balconista")
        application = self.do(clerk, "apply_position", position=position).detail["application"]
        self.assertTrue((res := self.do(self.manager, "approve_application", application=application)).ok, res)
        self.assertEqual(self.do(self.manager, "dismiss_employee", position=position).code, "PERMISSION_NOT_GRANTED")
        self.empower("dismiss")
        self.assertTrue((res := self.do(self.manager, "dismiss_employee", position=position)).ok, res)
        self.assertEqual(CompanyAdministrator.objects.count(), 2)                                                                    # trocar poderes guarda os anteriores

    def test_the_daily_limit_covers_purchases_and_orders(self):
        self.employ(self.manager, self.shop, "administrator")
        self.empower("purchases", limit=2_500)
        self.assertTrue(stock.credit_stock(self.firm, "wheat", 1, origin="t", key="w", reference_kind="t", reference_id="1").ok)
        order = lambda q: self.do(self.manager, "create_order", buyer={"kind": "company", "id": self.shop}, product="bread", quantity=q, unit_price_cents=1_000)      # noqa: E731
        self.assertEqual(order(3).code, "ADMINISTRATOR_LIMIT")
        self.assertTrue(order(2).ok)
        self.assertEqual(order(1).code, "ADMINISTRATOR_LIMIT")                                                                          # já comprometeu 2.000 hoje
        self.clk.advance(days=1)
        self.assertTrue(order(1).ok)
        self.assertTrue(audit_companies().ok, audit_companies().findings)

    def test_losing_the_job_or_the_grant_ends_everything_at_once(self):
        position = self.employ(self.manager, self.shop, "administrator")
        self.empower("offers")
        self.assertEqual(delegation.companies_run_by(self.manager.pk), [self.shop])
        self.assertTrue((res := self.do(self.boss, "revoke_administrator", company=self.shop, player=self.manager.pk)).ok, res)
        self.assertEqual(delegation.refusal(self.manager.pk, self.shop, delegation.Permission.OFFERS).code, "NOT_OWNER")
        self.empower("offers")
        self.assertTrue((res := self.do(self.boss, "dismiss_employee", position=position)).ok, res)
        self.assertEqual(delegation.companies_run_by(self.manager.pk), [])
        self.assertFalse(Offer.objects.exists())


class CapacityTests(DelegationBase):
    def crowd(self, n):
        for i in range(n):
            Position.objects.create(company_id=self.shop, kind="salesperson", salary=1, status="filled", holder=self.new_player(f"v{i}"), created_at=0, hired_at=0)
        self.audit_companies_at_end = False

    def test_the_diploma_of_the_owner_and_the_administrators_raise_the_capacity(self):
        self.employ(self.manager, self.shop, "administrator")
        self.crowd(18)                                                                              # 20 com o vendedor e o gerente; a capacidade de 1★ é 10
        plain = capacity.efficiency_of(self.shop).value
        self.assertEqual(plain, capacity.efficiency_for(10, 20))
        university.grant_diploma(self.boss.pk, "administration", scenario="teste", at=0)
        self.assertEqual(capacity.efficiency_of(self.shop).value, capacity.efficiency_for(Decimal("12.5"), 20))
        self.assertTrue(registry.execute_action(self.manager.pk, "work").ok)
        self.assertGreater(capacity.efficiency_of(self.shop).value, capacity.efficiency_for(Decimal("12.5"), 20))
        self.assertIn("administrator_works_today", str(capacity.efficiency_of(self.shop).to_dict()))


class ArchitectTests(DelegationBase):
    PROJECT = "low_density_luxury"

    def setUp(self):
        super().setUp()
        self.fund(self.boss, 200_000)
        self.builder = self.found(self.boss, "construction", "Obras", 0)
        services.fund_company(self.boss.pk, self.builder, 1_000_000)
        from companies.models import Company
        Company.objects.filter(pk=self.builder).update(stars=3)
        self.audit_companies_at_end = False
        self.architect = self.new_player("arquiteta")

    def test_a_luxury_work_needs_an_architect_hired_or_freelance(self):
        self.assertIsNone(construction.start_refusal(self.boss.pk, self.builder, "low_density_simple"))
        self.assertEqual(construction.start_refusal(self.boss.pk, self.builder, self.PROJECT).code, "ARCHITECT_REQUIRED")
        self.assertEqual(self.do(self.boss, "offer_architect_project", company=self.builder, player=self.architect.pk, project=self.PROJECT, fee_cents=10_000).code, "DIPLOMA_REQUIRED")
        university.grant_diploma(self.architect.pk, "architecture", scenario="teste", at=0)
        proposal = self.do(self.boss, "offer_architect_project", company=self.builder, player=self.architect.pk, project=self.PROJECT, fee_cents=10_000).detail["proposal"]
        self.assertEqual(self.do(self.other, "accept_architect_project", proposal=proposal).code, "PROPOSAL_NOT_FOUND")
        self.assertTrue((res := self.do(self.architect, "accept_architect_project", proposal=proposal)).ok, res)
        account = services.company_account(self.builder).pk
        self.assertEqual(ledger.reserved_of(account), 10_000)
        self.assertTrue(construction.start_construction(self.boss.pk, self.builder, self.PROJECT).ok)
        mine = ledger.balance_of(ledger.player_account(self.architect.pk).pk)
        self.assertEqual((ledger.reserved_of(account), mine), (0, 9_500))                                   # 5% de imposto de renda
        self.assertEqual(Entry.objects.filter(nature=Nature.PROFESSIONAL_FEE.value).count(), 1)
        self.assertIsNone(architects.ready(self.builder, self.PROJECT))                                      # vale para uma obra só
        report = type("R", (), {"findings": [], "add": lambda self, *a, **k: self.findings.append((a, k))})()
        architects.audit(report)
        self.assertEqual(report.findings, [])

    def test_an_employed_architect_signs_every_work_and_works_on_it(self):
        university.grant_diploma(self.architect.pk, "architecture", scenario="teste", at=0)
        self.employ(self.architect, self.builder, "architect")
        self.assertTrue(construction.start_construction(self.boss.pk, self.builder, self.PROJECT).ok)
        PlayerSkill.objects.filter(player=self.architect).update(level=10)
        self.assertTrue(registry.execute_action(self.architect.pk, "work").ok)
        self.assertGreater(construction.active_job(self.builder).progress, 0)

    def test_giving_up_returns_the_money(self):
        university.grant_diploma(self.architect.pk, "architecture", scenario="teste", at=0)
        proposal = self.do(self.boss, "offer_architect_project", company=self.builder, player=self.architect.pk, project=self.PROJECT, fee_cents=10_000).detail["proposal"]
        self.do(self.architect, "accept_architect_project", proposal=proposal)
        self.assertTrue((res := self.do(self.architect, "end_architect_project", proposal=proposal)).ok, res)
        self.assertEqual(ledger.reserved_of(services.company_account(self.builder).pk), 0)
        self.assertEqual(construction.start_refusal(self.boss.pk, self.builder, self.PROJECT).code, "ARCHITECT_REQUIRED")
