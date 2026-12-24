"""Alimentação hospitalar (D-20): subsistência, paga de verdade, sem vantagem; e desligada enquanto ninguém definiu quem paga."""
from decimal import Decimal

from budget.constants import Level
from budget.govs import account_of
from companies import services as companies
from companies.tests.test_retail import RetailBase
from core import experimental
from hospital import services
from hospital.audit import audit_hospital
from hospital.models import FED, NOT_NEEDED, UNSERVED, WAITING, HospitalStay
from inventory import basket, services as inventory
from inventory.audit import audit_inventory
from inventory.models import InventoryItem
from ledger import services as ledger
from ledger.audit import audit_ledger, ledger_metrics
from ledger.models import Entry
from market import offers
from market.audit import audit_market
from players import registry
from players.balance import get_balance
from players.models import Player
from players.services import sync_player
from travel.models import PlayerLocation

FREE = {services.PARAM: {"payer": "municipality", "patient_share": "0"}}
SHARED = {services.PARAM: {"payer": "municipality", "patient_share": "1"}}


class LevelTests(RetailBase):
    def test_the_level_is_the_smallest_that_leaves_critical_health(self):
        bal = get_balance()
        level = services.subsistence_level(Decimal(0), 6 * 3600, bal).value
        self.assertEqual(level, 57)
        self.assertGreater(services._health_after(level, Decimal(0), 36, bal), bal.health_critical_exit)
        self.assertLessEqual(services._health_after(level - 1, Decimal(0), 36, bal), bal.health_critical_exit)
        self.assertEqual(services.subsistence_level(Decimal(100), 6 * 3600, bal).value, 22)          # Saúde cheia e fome: ainda precisa de um pouco
        self.assertEqual(services.subsistence_level(Decimal(0), 600, bal).value, 100)          # não dá tempo: o máximo, nunca acima


class FeedingTests(RetailBase):
    def setUp(self):
        super().setUp()
        self.patient = self.new_player("paciente")
        self.city = PlayerLocation.objects.get(player=self.patient).lot.neighborhood.city
        self.treasury = account_of(Level.MUNICIPALITY, self.city.pk)
        self.offer = registry.execute_action(self.boss.pk, "create_offer", {"company": self.shop, "product": "bread", "quantity": 100, "unit_price_cents": 700}).detail["offer"]
        self.work(self.seller)

    def starve(self):
        Player.objects.filter(pk=self.patient.pk).update(nutrition=0, health=0, processed_until=self.clk.now())
        self.clk.advance(seconds=600)
        return sync_player(self.patient.pk)

    def rich_city(self):
        from ledger.tests.base import fund_account
        fund_account(self.treasury, 1_000_000)

    def assertAuditsClean(self):
        for report in (audit_hospital(), audit_market(), audit_inventory(), audit_ledger()):
            self.assertTrue(report.ok, report.findings)

    def test_without_an_approved_payer_the_stay_is_recorded_and_nothing_is_served(self):
        self.rich_city()
        p = self.starve()
        self.assertTrue(p.is_hospitalized(self.clk.now()))
        before = ledger_metrics()
        self.assertEqual(services.feeding_round(self.clk.now()), [])
        stay = HospitalStay.objects.get(player=self.patient)
        self.assertEqual((stay.feeding, stay.reason, stay.malnutrition, stay.cost_cents), (WAITING, "FINANCING_UNDEFINED", True, 0))
        self.assertEqual(ledger_metrics(), before)
        self.assertAuditsClean()

    def test_the_city_buys_real_food_and_the_patient_goes_back_to_work(self):
        self.rich_city()
        self.starve()
        shop, stock_before = companies.company_account(self.shop).pk, 300
        money, union = ledger.balance_of(shop), ledger.balance_of(ledger.union_account().pk)
        circulating = ledger_metrics()["in_circulation"]
        with experimental.experiment(FREE):
            self.assertEqual(len(services.feeding_round(self.clk.now())), 1)
            self.assertEqual(services.feeding_round(self.clk.now()), [])                       # uma refeição por internação
        stay = HospitalStay.objects.get(player=self.patient)
        self.assertEqual((stay.feeding, stay.units, stay.cost_cents, stay.patient_paid_cents), (FED, 2, 1400, 0))
        p = sync_player(self.patient.pk)
        self.assertEqual(p.nutrition, Decimal(57))
        self.assertFalse(InventoryItem.objects.filter(player=self.patient).exists())
        self.assertEqual(basket.remaining(self.patient.pk), 8)
        self.assertFalse(p.qol_effects.exists() if hasattr(p, "qol_effects") else False)
        from companies import stock
        self.assertEqual(stock.quantity_of(self.shop, "bread"), stock_before - 2)
        self.assertEqual(1_000_000 - ledger.balance_of(self.treasury.pk), 1400)
        self.assertEqual(ledger.balance_of(shop) - money + ledger.balance_of(ledger.union_account().pk) - union, 1400)
        self.assertEqual(ledger_metrics()["in_circulation"], circulating)
        self.assertEqual(registry.execute_action(self.patient.pk, "leisure").code, "HOSPITALIZED")            # as penalidades continuam
        self.clk.set(stay.until)
        p = sync_player(self.patient.pk)
        self.assertFalse(p.is_hospitalized(self.clk.now()))
        self.assertFalse(p.health_critical)
        self.assertAuditsClean()

    def test_the_patient_share_takes_only_what_there_is(self):
        self.rich_city()
        self.fund(self.patient, 5)
        self.starve()
        with experimental.experiment(SHARED):
            services.feeding_round(self.clk.now())
        stay = HospitalStay.objects.get(player=self.patient)
        self.assertEqual((stay.cost_cents, stay.patient_paid_cents, ledger.balance_of(ledger.player_account(self.patient.pk).pk)), (1400, 500, 0))
        self.assertAuditsClean()

    def test_an_empty_treasury_or_an_empty_shelf_serves_nobody(self):
        self.starve()
        with experimental.experiment(FREE):
            services.feeding_round(self.clk.now())
            self.assertEqual(HospitalStay.objects.get().reason, "NO_FOOD_WITHIN_BUDGET")
            self.rich_city()
            registry.execute_action(self.boss.pk, "cancel_offer", {"offer": self.offer})
            services.feeding_round(self.clk.now())
            self.assertEqual(HospitalStay.objects.get().reason, "NO_FOOD_WITHIN_BUDGET")
            self.clk.advance(days=1)
            services.feeding_round(self.clk.now())
        self.assertEqual(HospitalStay.objects.order_by("id").first().feeding, UNSERVED)
        self.assertFalse(Entry.objects.filter(from_account=self.treasury).exists())
        self.assertAuditsClean()

    def test_someone_hospitalized_but_well_fed_is_not_fed(self):
        Player.objects.filter(pk=self.patient.pk).update(nutrition=90, health=0, hospitalized_until=self.clk.now() + 6 * 3600, processed_until=self.clk.now())
        sync_player(self.patient.pk)
        self.assertEqual(HospitalStay.objects.get().feeding, NOT_NEEDED)


class ParameterTests(RetailBase):
    def test_only_declared_and_valid_experiments_run_and_nothing_leaks(self):
        self.assertIsNone(experimental.value(services.PARAM))
        with self.assertRaises(ValueError):
            with experimental.experiment({"x.y": 1}):
                pass
        with self.assertRaises(ValueError):
            with experimental.experiment({services.PARAM: {"payer": "quem quiser", "patient_share": 0}}):
                pass
        with experimental.experiment(FREE):
            self.assertEqual(experimental.value(services.PARAM)["payer"], "municipality")
        self.assertIsNone(experimental.value(services.PARAM))
