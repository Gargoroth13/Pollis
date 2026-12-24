"""Corridas com dinheiro público (PostgreSQL garante a ordem das travas; em SQLite as escritas são serializadas): uma obra tem uma Construtora, uma reserva não passa do caixa, o estoque público não fica
negativo e o diploma é um só."""
from accounts.models import Usuario
from budget import authority
from budget.constants import Level
from budget.govs import account_of
from catalog.loader import sync_catalog
from companies import services as companies
from companies.tests.stocking import put_stock
from contracts import services as contracts
from contracts.audit import audit_contracts
from core import clock as game_clock
from core.models import WorldClock
from django.test import TransactionTestCase
from geography.balance import get_scenario
from geography.generator import generate_world
from geography.models import Lot
from geography.tests.base import SMALL
from ledger import services as ledger
from ledger.audit import audit_ledger
from ledger.money import competence_day_of
from ledger.tests.base import fund_account, install_test_role
from ledger.tests.test_scenario_concurrency import run_together
from players import registry
from players.services import create_player
from procurement import services
from procurement.audit import audit_procurement
from procurement.constants import PublicStockOperation
from schools import university
from schools.models import CourseEnrollment, Diploma, School
from skills.models import PlayerSkill
from works import services as works
from works.audit import audit_works
from works.models import PublicWork

WORLD = {**SMALL, "lot_capacity": {**SMALL["lot_capacity"], "institutional": 4}}


class PublicMoneyRaces(TransactionTestCase):
    def setUp(self):
        install_test_role(self)
        generate_world(get_scenario(**WORLD))
        sync_catalog()
        WorldClock.load()
        self.mayor, self.boss, self.rival = (create_player(Usuario.objects.create_user(n)) for n in ("prefeita", "dona", "rival"))
        for p in (self.boss, self.rival):
            fund_account(ledger.player_account(p.pk), 50_000_000)
        self.builders = [companies.found_company(p.pk, "construction", f"Obras {i}", 0).detail["company"] for i, p in enumerate((self.boss, self.rival))]
        self.lot = Lot.objects.select_related("neighborhood").filter(category="institutional", occupation="empty").order_by("pk").first()
        self.city = self.lot.neighborhood.city_id
        self.treasury = account_of(Level.MUNICIPALITY, self.city)
        before = dict(authority._providers)
        authority.clear_office_providers()
        self.addCleanup(authority._providers.update, before)
        self.addCleanup(authority.clear_office_providers)
        authority.register_office_provider("t", lambda level, t: self.mayor.pk if (level, t) == (Level.MUNICIPALITY, self.city) else None)
        self.today = competence_day_of(game_clock.now())

    def assertClean(self):
        for report in (audit_works(), audit_contracts(), audit_procurement(), audit_ledger()):
            self.assertTrue(report.ok, report.findings)

    @staticmethod
    def oks(jobs):
        for j in jobs:
            assert j.error is None, j.error
        return [j.result for j in jobs if j.result.ok]

    def test_two_builders_race_for_the_same_public_work(self):
        fund_account(self.treasury, 10_000_000)
        price = int(works.price_ceiling("public_office").value)
        work = registry.execute_action(self.mayor.pk, "create_public_work", {"government": {"level": "municipality", "id": self.city}, "kind": "public_office", "lot": self.lot.pk, "price_cents": price,
                                                                              "goal": "Prefeitura nova"}).detail["work"]
        jobs = run_together(*[lambda p=p, c=c: registry.execute_action(p.pk, "take_public_work", {"work": work, "company": c}) for p, c in zip((self.boss, self.rival), self.builders)])
        self.assertEqual(len(self.oks(jobs)), 1)
        self.assertIn(PublicWork.objects.get(pk=work).company_id, self.builders)
        self.assertClean()

    def test_contracts_accepted_together_never_reserve_more_than_the_treasury_has(self):
        fund_account(self.treasury, 1_000_000)
        gov = {"kind": "government", "id": self.treasury.pk}
        shops = [(p, companies.found_company(p.pk, "industrial", f"Papelaria {i}", 0).detail["company"]) for i, p in enumerate((self.boss, self.rival))]
        for i, (_, c) in enumerate(shops):
            put_stock(c, "school_supplies", 100, f"s{i}")
        ids = []
        for _, c in shops:                                                        # cada um cabe sozinho (R$ 8.000 de R$ 10.000); os dois juntos, não
            res = contracts.propose(self.mayor.pk, {"type": "government", "role": "buyer", "proposer": gov, "counterparty": {"kind": "company", "id": c}, "frequency": "once", "starts_on": self.today + 1,
                                                    "terms": {"product": "school_supplies", "quantity": 50, "unit_price_cents": 16_000}})
            self.assertTrue(res.ok, res)
            ids.append(res.detail["contract"])
        jobs = run_together(*[lambda p=p, c=c, n=n: contracts.accept(p.pk, n, {"kind": "company", "id": c}) for (p, c), n in zip(shops, ids)])
        self.assertEqual(len(self.oks(jobs)), 1)
        self.assertEqual(ledger.reserved_of(self.treasury.pk), 800_000)
        self.assertClean()

    def test_the_public_stock_is_never_taken_twice(self):
        school = School.objects.filter(kind="public", neighborhood__city_id=self.city).order_by("pk").first()
        if school is None:
            school = School.objects.create(neighborhood=self.lot.neighborhood, kind="public", name="Escola", stars=1, created_at=game_clock.now())
        services.move_stock(self.treasury.pk, "school_supplies", 100, PublicStockOperation.SCENARIO, key="seed", reference_kind="scenario", reference_id="t")
        jobs = run_together(*[lambda: registry.execute_action(self.mayor.pk, "supply_school", {"school": school.pk, "quantity": 60}) for _ in range(4)])
        self.assertEqual(len(self.oks(jobs)), 1)
        self.assertEqual((services.stock_of(self.treasury.pk, "school_supplies"), School.objects.get(pk=school.pk).materials), (40, 60))
        self.assertClean()

    def test_one_course_at_a_time_and_one_diploma_even_in_a_race(self):
        PlayerSkill.objects.filter(player=self.boss).update(level=100)
        jobs = run_together(*[lambda k=k: registry.execute_action(self.boss.pk, "enroll_course", {"course": k}) for k in ("law", "medicine", "engineering")])
        self.assertEqual(len(self.oks(jobs)), 1)
        self.assertEqual(CourseEnrollment.objects.filter(player=self.boss, active_since__isnull=False).count(), 1)
        end = game_clock.now() + 31 * 86_400
        run_together(*[lambda: university.graduate(end) for _ in range(3)])
        self.assertEqual(Diploma.objects.filter(player=self.boss).count(), 1)
