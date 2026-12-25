"""Contratos governamentais de fornecimento, estoque público e materiais da escola (09 §17; 18 §18.14 Fluxo B; 19 §19.6; 06 §06.23)."""
from unittest import mock

from budget import authority, fiscal
from budget.constants import Level
from budget.govs import account_of
from companies import stock
from companies.tests.stocking import put_stock
from contracts import services as contracts
from contracts.audit import audit_contracts
from contracts.tests.base import ContractBase
from ledger import services as ledger
from ledger.audit import audit_ledger
from ledger.models import Entry
from ledger.tests.base import fund_account, install_test_role
from players import registry
from politics import rules as politics
from procurement import services
from procurement.audit import audit_procurement
from procurement.models import PublicStockMovement
from schools.audit import audit_schools
from schools.models import School


class ProcurementTests(ContractBase):
    def setUp(self):
        super().setUp()
        install_test_role(self)
        self.mayor, self.president = self.new_player("prefeita"), self.new_player("presidenta")
        self.school = School.objects.select_related("neighborhood").filter(kind="public").order_by("pk").first()
        self.city = self.school.neighborhood.city_id
        self.treasury, self.union = account_of(Level.MUNICIPALITY, self.city), account_of(Level.UNION, 0)
        fund_account(self.treasury, 10_000_000)
        fund_account(self.union, 10_000_000)
        before = dict(authority._providers)
        authority.clear_office_providers()
        self.addCleanup(authority._providers.update, before)
        self.addCleanup(authority.clear_office_providers)
        authority.register_office_provider("t", lambda level, t: {(Level.MUNICIPALITY, self.city): self.mayor.pk, (Level.UNION, 0): self.president.pk}.get((level, t)))
        stock.debit_stock(self.firm, "wheat", stock.quantity_of(self.firm, "wheat"), destination="t", key="clear", reference_kind="t", reference_id="1")
        for product in ("school_supplies", "military_weapons"):
            put_stock(self.firm, product, 100, f"seed-{product}")
        self.gov = {"kind": "government", "id": self.treasury.pk}

    def propose(self, actor, gov=None, product="school_supplies", price=16_000, quantity=10, days=3, role="buyer", **over):
        gov = gov or self.gov
        mine, other = (gov, self.seller_ref) if role == "buyer" else (self.seller_ref, gov)
        return registry.execute_action(actor.pk, "propose_contract", {"type": "government", "role": role, "proposer": mine, "counterparty": other, "frequency": "daily", "starts_on": self.day0 + 1,
                                                                       "ends_on": self.day0 + days, "terms": {"product": product, "quantity": quantity, "unit_price_cents": price}, **over})

    def assertClean(self):
        for report in (audit_contracts(), audit_procurement(), audit_ledger(), audit_schools()):
            self.assertTrue(report.ok, report.findings)

    def test_the_city_reserves_buys_and_takes_the_material_to_the_school(self):
        before = ledger.available_of(self.treasury.pk)
        cid = self.propose(self.mayor).detail["contract"]
        self.assertTrue(contracts.accept(self.boss.pk, cid, self.seller_ref).detail["activated"])
        self.assertEqual(before - ledger.available_of(self.treasury.pk), 480_000)                      # o contrato inteiro está reservado
        self.tick(1)
        self.assertEqual(services.stock_of(self.treasury.pk, "school_supplies"), 10)
        self.assertEqual(fiscal.flows(self.treasury.pk, self.day0 + 1, self.day0 + 1).expense_by_category, {"education": 160_000})
        self.tick(3)
        self.assertEqual((self.c(cid).status, ledger.reserved_of(self.treasury.pk), services.stock_of(self.treasury.pk, "school_supplies")), ("closed", 0, 30))
        res = registry.execute_action(self.mayor.pk, "supply_school", {"school": self.school.pk, "quantity": 25})
        self.assertTrue(res.ok, res)
        self.assertEqual((School.objects.get(pk=self.school.pk).materials, services.stock_of(self.treasury.pk, "school_supplies")), (25, 5))
        self.assertEqual(registry.execute_action(self.mayor.pk, "supply_school", {"school": self.school.pk, "quantity": 6}).code, "INSUFFICIENT_PUBLIC_STOCK")
        self.assertEqual(registry.execute_action(self.boss.pk, "supply_school", {"school": self.school.pk, "quantity": 1}).code, "NOT_OFFICE_HOLDER")
        self.assertClean()

    def test_the_company_offers_and_only_the_office_holder_accepts(self):
        cid = self.propose(self.boss, role="seller").detail["contract"]
        self.assertEqual(contracts.accept(self.boss.pk, cid, self.gov).code, "NOT_OFFICE_HOLDER")
        self.assertTrue(contracts.accept(self.mayor.pk, cid, self.gov).detail["activated"])
        self.assertClean()

    def test_the_army_is_supplied_only_by_the_union(self):
        self.assertEqual(self.propose(self.mayor, product="military_weapons", price=7_000).code, "NO_VALID_USE")
        gov = {"kind": "government", "id": self.union.pk}
        cid = self.propose(self.president, gov, "military_weapons", 7_000, days=1).detail["contract"]
        self.assertTrue(contracts.accept(self.boss.pk, cid, self.seller_ref).ok)
        self.tick(1)
        self.assertEqual((self.c(cid).status, ledger.reserved_of(self.union.pk)), ("closed", 0))
        self.assertEqual(services.holdings(), [{"level": "union", "territory": 0, "product": "Armas Militares", "quantity": 10}])
        self.assertEqual(Entry.objects.get(transaction__key=f"contract:{cid}:exec:0", nature="sale").category, "military")
        self.assertClean()

    def test_price_and_penalty_have_an_objective_ceiling(self):
        res = self.propose(self.mayor, price=19_201)
        self.assertEqual((res.code, res.detail["ceiling"]), ("PRICE_ABOVE_CEILING", 19_200))            # 160 × 1,2
        self.assertEqual(self.propose(self.mayor, penalty_cents=100_000).code, "INVALID_PENALTY")
        self.assertTrue(self.propose(self.mayor, penalty_cents=96_000).ok)
        self.assertEqual(self.propose(self.mayor, quantity=1_000).code, "INSUFFICIENT_FUNDS")

    def test_the_company_of_a_politician_gets_no_public_contract(self):
        cid = self.propose(self.mayor).detail["contract"]
        holder = mock.Mock(office="mayor")
        with mock.patch.object(politics, "mandate_of", side_effect=lambda pk: holder if pk == self.boss.pk else None):
            self.assertEqual(self.propose(self.mayor).code, "CONFLICT_OF_INTEREST")
            self.assertEqual(contracts.accept(self.boss.pk, cid, self.seller_ref).code, "CONFLICT_OF_INTEREST")

    def test_a_missed_delivery_pays_nothing_and_breaking_releases_the_reserve(self):
        cid = self.propose(self.mayor, quantity=60).detail["contract"]
        contracts.accept(self.boss.pk, cid, self.seller_ref)
        self.tick(2)
        c = self.c(cid)
        self.assertEqual((c.failures, services.stock_of(self.treasury.pk, "school_supplies")), (1, 60))
        self.assertEqual(ledger.reserved_of(self.treasury.pk), 2 * 960_000)
        self.assertClean()
        self.assertTrue(contracts.break_contract(self.mayor.pk, cid, self.gov).ok)
        self.assertEqual(ledger.reserved_of(self.treasury.pk), 0)
        self.assertClean()

    def test_the_scenario_can_endow_the_army_with_items(self):
        self.assertTrue(services.grant_stock(Level.UNION, 0, "military_armor", 50, scenario="s1").ok)
        services.grant_stock(Level.UNION, 0, "military_armor", 50, scenario="s1")
        self.assertEqual((services.stock_of(self.union.pk, "military_armor"), PublicStockMovement.objects.count()), (50, 1))
        self.assertEqual(services.grant_stock(Level.MUNICIPALITY, self.city, "military_armor", 50, scenario="s1").code, "INVALID_PARAMS")
