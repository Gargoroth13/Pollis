"""Obra pública do começo ao fim (09 §14-15; 10 §18-20) e leilão de terreno pelo Prefeito (D-06)."""
from budget import authority, fiscal
from budget.constants import Level
from budget.govs import account_of
from companies import construction
from companies.models import Company, ConstructionJob
from core import experimental
from geography.balance import get_scenario
from geography.generator import generate_world
from geography.models import Lot
from geography.tests.base import SMALL
from ledger import services as ledger
from ledger.audit import audit_ledger, ledger_metrics
from ledger.constants import Nature
from ledger.models import Entry
from ledger.tests.base import fund_account
from players import registry
from players.tests.base import PlayerTestCase
from properties import public_land, valuation
from properties.audit import audit_properties
from properties.models import Auction, Building, PublicAuction
from properties.tests.base import PropertiesBase
from works import services
from works.audit import audit_works
from works.models import PublicWork

WORLD = {**SMALL, "lot_capacity": {**SMALL["lot_capacity"], "institutional": 4}}


class GovernmentBase(PropertiesBase):
    @classmethod
    def setUpTestData(cls):
        generate_world(get_scenario(**WORLD))
        from catalog.loader import sync_catalog
        sync_catalog()

    def setUp(self):
        super().setUp()
        self.mayor = self.new_player("prefeita")
        self.city = Lot.objects.filter(category="institutional").order_by("pk").first().neighborhood.city_id
        self.addCleanup(authority.clear_office_providers)
        providers = dict(authority._providers)
        authority.clear_office_providers()
        self.addCleanup(authority._providers.update, providers)
        authority.register_office_provider("t", lambda level, t: self.mayor.pk if (level, t) == (Level.MUNICIPALITY, self.city) else None)
        self.treasury = account_of(Level.MUNICIPALITY, self.city)
        fund_account(self.treasury, 10_000_000)

    def do(self, player, action, **target):
        return registry.execute_action(player.pk, action, target)


class PublicWorkTests(GovernmentBase):
    def setUp(self):
        super().setUp()
        self.site_lot = Lot.objects.filter(category="institutional", neighborhood__city_id=self.city, occupation="empty").order_by("pk").first()
        self.ceiling = int(services.price_ceiling("public_school").value)

    def publish(self, player=None, **changes):
        return self.do(player or self.mayor, "create_public_work", **{"government": {"level": "municipality", "id": self.city}, "kind": "public_school", "lot": self.site_lot.pk,
                                                                   "price_cents": self.ceiling, "goal": "Escola do bairro", **changes})

    def take(self, work, player=None):
        return self.do(player or self.boss, "take_public_work", work=work, company=self.build)

    def finish(self):
        """A obra anda pelo Trabalho; aqui ela já está a um passo do fim."""
        ConstructionJob.objects.filter(company_id=self.build, status="active").update(progress="99.9")
        ConstructionJob.objects.get(company_id=self.build, status="active")

    def assertClean(self):
        for report in (audit_works(), audit_ledger(), audit_properties()):
            self.assertTrue(report.ok, report.findings)

    def test_from_the_project_to_a_public_building_paid_from_the_reserve(self):
        res = self.publish()
        self.assertTrue(res.ok, res)
        work = res.detail["work"]
        self.assertEqual((ledger.balance_of(self.treasury.pk), ledger.available_of(self.treasury.pk)), (10_000_000, 10_000_000 - self.ceiling))
        self.assertEqual(fiscal.fiscal_view(Level.MUNICIPALITY, self.city)["position"]["committed"], self.ceiling)
        taken = self.take(work)
        self.assertTrue(taken.ok, taken)
        self.assertFalse(taken.detail["related_to_ruler"])
        self.assertEqual(self.take(work).code, "WORK_NOT_OPEN")                                             # uma Construtora só
        self.assertClean()
        self.audit_companies_at_end = False                                                                  # a obra é concluída à mão: sem os Trabalhos que a auditoria das empresas cobra
        circulating = ledger_metrics()["in_circulation"]
        ConstructionJob.objects.filter(company_id=self.build, status="active").update(progress=100, status="completed", completed_at=self.clk.now())
        job = ConstructionJob.objects.get(company_id=self.build)
        for name in sorted(construction._completion_hooks):
            construction._completion_hooks[name](job)
        self.assertEqual(PublicWork.objects.get(pk=work).status, "completed")
        self.assertEqual(Entry.objects.get(nature=Nature.PUBLIC_WORKS_PAYMENT.value).amount, self.ceiling)
        self.assertEqual((ledger.balance_of(self.treasury.pk), ledger.reserved_of(self.treasury.pk)), (10_000_000 - self.ceiling, 0))
        self.assertEqual(ledger_metrics()["in_circulation"], circulating)
        b = Building.objects.get(lot=self.site_lot)
        self.assertEqual((b.kind, b.family), ("public_school", "institutional"))
        self.assertEqual(fiscal.fiscal_view(Level.MUNICIPALITY, self.city)["rolling_30_days"]["expense_by_category"].get("education"), self.ceiling)

    def test_only_the_ruler_opens_within_the_ceiling_on_a_free_public_lot_of_the_territory(self):
        self.assertEqual(self.publish(self.boss).code, "NOT_OFFICE_HOLDER")
        self.assertEqual(self.publish(price_cents=self.ceiling + 1).code, "PRICE_ABOVE_CEILING")
        self.assertEqual(self.publish(kind="low_density_simple").code, "UNKNOWN_PROJECT")
        self.assertEqual(self.publish(lot=self.lot("residential").pk).code, "LOT_USE_NOT_ALLOWED")
        elsewhere = Lot.objects.filter(category="institutional").exclude(neighborhood__city_id=self.city).first()
        self.assertEqual(self.publish(lot=elsewhere.pk).code, "LOT_OUTSIDE_TERRITORY")
        self.assertTrue(self.publish().ok)
        self.assertEqual(self.publish().code, "LOT_RESERVED")
        self.assertClean()

    def test_the_treasury_must_have_the_whole_price(self):
        ledger.transfer(self.treasury.pk, ledger.union_account().pk, ledger.balance_of(self.treasury.pk) - 100, Nature.GOV_TRANSFER, key="x", reference_kind="t", reference_id="1")
        self.assertEqual(self.publish().code, "INSUFFICIENT_FUNDS")
        self.assertFalse(PublicWork.objects.exists())

    def test_cancelling_returns_the_reserve_but_a_contract_in_force_holds_until_the_deadline(self):
        first = self.publish().detail["work"]
        self.assertEqual(self.do(self.mayor, "cancel_public_work", work=first).detail["released_cents"], self.ceiling)
        work = self.publish().detail["work"]
        self.assertTrue(self.take(work).ok)
        self.assertEqual(self.do(self.mayor, "cancel_public_work", work=work).code, "CONTRACT_IN_FORCE")
        self.clk.advance(days=61)
        self.assertTrue(self.do(self.mayor, "cancel_public_work", work=work).ok)
        self.assertEqual((ledger.reserved_of(self.treasury.pk), ConstructionJob.objects.get(company_id=self.build).status), (0, "cancelled"))
        self.assertFalse(Entry.objects.filter(nature=Nature.PUBLIC_WORKS_PAYMENT.value).exists())
        self.assertClean()

    def test_the_builder_of_the_ruler_is_marked_in_public(self):
        self.mayor = self.boss
        work = self.publish(self.boss).detail["work"]
        self.assertTrue(self.take(work).detail["related_to_ruler"])
        self.assertTrue(services.listing()[0]["related_to_ruler"])

    def test_a_bankrupt_builder_frees_the_reserve(self):
        work = self.publish().detail["work"]
        self.assertTrue(self.take(work).ok)
        services._builder_failed(self.build, self.clk.now())
        self.assertEqual((PublicWork.objects.get(pk=work).status, ledger.reserved_of(self.treasury.pk)), ("failed", 0))

    def test_a_public_building_cannot_be_built_outside_a_public_work(self):
        res = self.do(self.boss, "start_construction", company=self.build, project="public_school")
        self.assertEqual(res.code, "PUBLIC_WORK_REQUIRED")
        self.assertEqual(construction.start_construction(self.boss.pk, self.build, "public_school", self.site_lot.pk).code, "LOT_NOT_OWNED_BY_BUILDER")

    def test_only_a_builder_with_the_stars_takes_it(self):
        work = self.publish(kind="public_hospital", price_cents=1_000).detail["work"]
        self.assertEqual(self.take(work).code, "STARS_TOO_LOW")
        self.assertEqual(self.do(self.boss, "take_public_work", work=work, company=Company.objects.exclude(type="construction").first().pk).code, "COMPANY_TYPE_CANNOT_BUILD")


class PublicAuctionTests(GovernmentBase):
    def setUp(self):
        super().setUp()
        self.land = Lot.objects.filter(category="residential", neighborhood__city_id=self.city, occupation="empty").order_by("pk").first()

    def publish(self, player=None, lot=None):
        return self.do(player or self.mayor, "open_public_auction", lot=lot or self.land.pk)

    def test_the_minimum_bid_is_the_valuation_and_nobody_chooses_it(self):
        self.assertEqual(self.publish(self.boss).code, "NOT_OFFICE_HOLDER")
        other = Lot.objects.filter(category="residential").exclude(neighborhood__city_id=self.city).first()
        self.assertIn(self.publish(lot=other.pk).code, ("NO_OFFICE_HOLDER", "NOT_OFFICE_HOLDER"))
        res = self.publish()
        self.assertTrue(res.ok, res)
        value = valuation.value_of(self.land.pk, self.clk.now())[0]
        self.assertEqual((res.detail["min_bid_cents"], PublicAuction.objects.get().valuation_cents), (value, value))

    def finish(self):
        from properties import services as properties
        self.clk.advance(days=2)
        properties.close_due()
        return public_land.listing()[0]["winner_linked"]

    def test_the_ruler_cannot_bid_and_who_works_for_them_is_disclosed(self):
        from companies import jobs, services as companies
        self.fund(self.mayor, 100_000)
        shop = companies.found_company(self.mayor.pk, "retail", "Loja da Prefeita", 0).detail["company"]
        self.assertTrue(companies.fund_company(self.mayor.pk, shop, 1_000_000).ok)
        auction = self.publish().detail["auction"]
        for bidder in ({"kind": "player", "id": self.mayor.pk}, {"kind": "company", "id": shop}):
            self.assertEqual(self.do(self.mayor, "bid_auction", auction=auction, bidder=bidder, amount=200_000).code, "BIDDER_LINKED_TO_RULER")
        clerk = self.new_player("balconista")
        self.fund(clerk, 10_000)
        position = jobs.open_position(self.mayor.pk, shop, "salesperson", 1_000, {}).detail["position"]
        self.assertTrue(jobs.approve_application(self.mayor.pk, jobs.apply_to_position(clerk.pk, position).detail["application"]).ok)
        self.assertTrue(self.do(clerk, "bid_auction", auction=auction, bidder={"kind": "player", "id": clerk.pk}, amount=200_000).ok)
        self.assertTrue(self.finish())

    def test_an_unrelated_winner_is_recorded_as_such(self):
        self.fund(self.boss, 10_000)
        auction = self.publish().detail["auction"]
        self.assertTrue(self.do(self.boss, "bid_auction", auction=auction, bidder={"kind": "player", "id": self.boss.pk}, amount=200_000).ok)
        self.assertFalse(self.finish())


class Untouched(PlayerTestCase):
    def test_no_work_means_a_clean_audit(self):
        self.assertTrue(audit_works().ok)
