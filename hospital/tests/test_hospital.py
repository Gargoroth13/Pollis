"""Alimentação hospitalar (D-20): subsistência, paga de verdade, sem vantagem; e desligada enquanto ninguém definiu quem paga."""
from decimal import Decimal
from unittest import mock

from budget import authority
from budget.constants import Level
from budget.govs import account_of
from catalog.models import Product
from catalog.services import food_of
from companies import services as companies
from companies.tests.test_retail import RetailBase
from hospital import params, policy, services
from hospital.audit import audit_hospital
from hospital.models import FED, NOT_NEEDED, UNSERVED, HospitalPolicy, HospitalStay
from inventory import basket, services as inventory
from inventory.audit import audit_inventory
from inventory.models import InventoryItem
from ledger import services as ledger
from ledger.audit import audit_ledger, ledger_metrics
from ledger.constants import Nature
from ledger.models import Entry, Obligation
from market.audit import audit_market
from players import registry
from players.balance import get_balance
from players.models import Player
from players.services import sync_player
from procurement import services as procurement
from procurement.constants import PublicStockOperation
from procurement.models import PublicStock
from travel.models import PlayerLocation

class LevelTests(RetailBase):
    def test_the_level_is_the_smallest_that_leaves_critical_health(self):
        bal = get_balance()
        level = services.subsistence_level(Decimal(0), 6 * 3600, bal).value
        self.assertEqual(level, 57)
        self.assertGreater(services._health_after(level, Decimal(0), 36, bal), bal.health_critical_exit)
        self.assertLessEqual(services._health_after(level - 1, Decimal(0), 36, bal), bal.health_critical_exit)
        self.assertEqual(services.subsistence_level(Decimal(100), 6 * 3600, bal).value, 22)          # Saúde cheia e fome: ainda precisa de um pouco
        self.assertEqual(services.subsistence_level(Decimal(0), 600, bal).value, 100)          # não dá tempo: o máximo, nunca acima


class HospitalBase(RetailBase):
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

    def rule(self, copay, days=3):
        HospitalPolicy.objects.create(city=self.city, copay_percent=copay, reserve_days=days, decided_by=self.boss, at=self.clk.now())

    def assertAuditsClean(self):
        for report in (audit_hospital(), audit_market(), audit_inventory(), audit_ledger()):
            self.assertTrue(report.ok, report.findings)


class FeedingTests(HospitalBase):
    def test_the_city_buys_real_food_and_the_patient_goes_back_to_work(self):
        self.rich_city()
        self.starve()
        shop, stock_before = companies.company_account(self.shop).pk, 300
        money, union = ledger.balance_of(shop), ledger.balance_of(ledger.union_account().pk)
        circulating = ledger_metrics()["in_circulation"]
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

    def test_the_patient_share_follows_the_mayor_and_takes_only_what_there_is(self):
        self.rich_city()
        self.rule(50)
        self.fund(self.patient, 5)
        self.starve()
        services.feeding_round(self.clk.now())
        stay = HospitalStay.objects.get(player=self.patient)
        self.assertEqual((stay.cost_cents, stay.patient_paid_cents, ledger.balance_of(ledger.player_account(self.patient.pk).pk)), (1400, 500, 0))      # metade seria 700; ele só tinha 500
        self.assertFalse(Obligation.objects.exists())                                                 # e não ficou devendo
        self.assertAuditsClean()

    def test_the_hospital_stock_is_used_before_the_shop(self):
        self.rich_city()
        procurement.move_stock(self.treasury.pk, "bread", 5, PublicStockOperation.EMERGENCY, key="t", reference_kind="t", reference_id=1, value_cents=1_001)
        self.rule(50)
        self.fund(self.patient, 50)
        self.starve()
        services.feeding_round(self.clk.now())
        stay = HospitalStay.objects.get(player=self.patient)
        self.assertEqual((stay.units, stay.cost_cents, stay.patient_paid_cents, stay.ledger_key), (2, 400, 200, ""))
        row = PublicStock.objects.get(product__key="bread")
        self.assertEqual((row.quantity, row.value_cents), (3, 601))
        self.assertAuditsClean()

    def test_when_the_city_cannot_pay_the_state_does_and_the_city_owes_it(self):
        from ledger.tests.base import fund_account
        state = account_of(Level.STATE, self.city.state_id)
        fund_account(state, 5_000)
        self.starve()
        circulating = ledger_metrics()["in_circulation"]
        services.feeding_round(self.clk.now())
        stay = HospitalStay.objects.get(player=self.patient)
        self.assertEqual((stay.feeding, stay.payer_account_id, ledger.balance_of(state.pk)), (FED, state.pk, 3_600))
        owed = Obligation.objects.get()
        self.assertEqual((owed.debtor_id, owed.creditor_id, owed.amount_due, owed.nature), (self.treasury.pk, state.pk, 1_400, "reimbursement"))
        self.assertEqual(ledger_metrics()["in_circulation"], circulating)
        self.assertEqual(policy.bonus_for(self.city.pk, self.clk.now()).value, 0)                       # quem depende de ajuda perde o benefício
        fund_account(self.treasury, 10_000)
        from budget import bonds
        bonds.run_daily(self.clk.now())
        self.assertEqual((policy.advances_owed(self.city.pk), ledger.balance_of(state.pk)), (0, 5_000))
        self.assertAuditsClean()

    def test_then_the_union_and_with_no_money_or_no_food_nobody_is_served(self):
        self.starve()
        union = ledger.union_account().pk
        ledger.transfer(union, ledger.player_account(self.boss.pk).pk, ledger.balance_of(union), Nature.DONATION, key="esvazia", reference_kind="t", reference_id=1)
        services.feeding_round(self.clk.now())
        self.assertEqual(HospitalStay.objects.get().reason, "NO_FOOD_WITHIN_BUDGET")
        self.fund_union(1_000_000)
        registry.execute_action(self.boss.pk, "cancel_offer", {"offer": self.offer})
        services.feeding_round(self.clk.now())
        self.assertEqual(HospitalStay.objects.get().reason, "NO_FOOD_FOR_SALE")
        self.clk.advance(days=1)
        services.feeding_round(self.clk.now())
        self.assertEqual(HospitalStay.objects.order_by("id").first().feeding, UNSERVED)
        self.assertAuditsClean()

    def fund_union(self, cents):
        from ledger.tests.base import fund_account
        fund_account(ledger.union_account(), cents)

    def test_the_benefit_follows_what_the_city_really_paid(self):
        self.assertEqual(policy.bonus_for(self.city.pk, self.clk.now()).value, 0)                       # nada servido: promessa não conta
        self.rich_city()
        self.rule(50)
        self.fund(self.patient, 50)
        self.starve()
        services.feeding_round(self.clk.now())
        self.assertEqual(policy.bonus_for(self.city.pk, self.clk.now()).value, params.QOL_MAX_BONUS / 2)
        policy.refresh(self.clk.now())
        self.assertEqual(policy.qol_bonus(self.patient, self.clk.now()), params.QOL_MAX_BONUS / 2)
        self.assertIsNone(policy.qol_bonus(self.patient, self.clk.now() - 1))                              # vale da virada em diante
        HospitalStay.objects.create(player=self.boss, city=self.city, admitted_at=0, until=self.clk.now(), malnutrition=True, nutrition_at_admission=0, feeding=UNSERVED)
        self.assertEqual(policy.bonus_for(self.city.pk, self.clk.now()).value, params.QOL_MAX_BONUS / 4)     # um servido, um não


class MayorTests(HospitalBase):
    """As decisões do Prefeito (3.3 e 3.4)."""

    def setUp(self):
        super().setUp()
        providers = dict(authority._providers)
        authority.clear_office_providers()
        self.addCleanup(authority._providers.update, providers)
        self.addCleanup(authority.clear_office_providers)
        authority.register_office_provider("t", lambda level, t: self.other.pk if (level, t) == (Level.MUNICIPALITY, self.city.pk) else None)

    def decide(self, player=None, **changes):
        return registry.execute_action((player or self.other).pk, "set_hospital_policy", {"city": self.city.pk, "copay_percent": 20, "reserve_days": 5, **changes})

    def test_only_the_mayor_decides_within_the_limits(self):
        self.assertEqual(self.decide(self.boss).code, "NOT_OFFICE_HOLDER")
        self.assertEqual(self.decide(copay_percent=51).code, "INVALID_COPAY")
        self.assertEqual(self.decide(reserve_days=31).code, "INVALID_RESERVE")
        self.assertTrue(self.decide().ok)
        self.assertEqual(self.decide().code, "NOTHING_CHANGES")
        HospitalStay.objects.create(player=self.boss, city=self.city, admitted_at=0, until=1, malnutrition=True, nutrition_at_admission=0, feeding=FED, fed_at=self.clk.now(), units=700,
                                    product=Product.objects.get(key="bread"), stock_key="x", payer_account=self.treasury)
        self.assertEqual(self.decide(reserve_days=6).code, "RESERVE_ABOVE_STORAGE")                              # 100 por dia: 6 dias não cabem em 500... e a reserva não pode prometer
        HospitalStay.objects.all().delete()

    def test_who_was_not_served_counts_as_demand(self):
        """Com tudo vazio e ninguém servido, a reserva desejada era zero e o Prefeito via "nada a repor"."""
        self.assertEqual(policy.indicators(self.city.pk)["missing_units"], 0)
        self.starve()
        with mock.patch.object(services, "_best_food", return_value=None):                 # nenhuma loja vende comida
            services.feeding_round(self.clk.now())
        HospitalStay.objects.update(feeding="unserved")
        seen = policy.indicators(self.city.pk)
        self.assertEqual((seen["flow"]["served"], seen["flow"]["missed"], seen["risk"]), (0, HospitalStay.objects.count(), "critical"))
        self.assertGreater(seen["missing_units"], 0)

    def test_the_mayor_buys_real_food_for_the_stock(self):
        self.rich_city()
        buy = lambda q, who=self.other: registry.execute_action(who.pk, "buy_hospital_food", {"city": self.city.pk, "offer": self.offer, "quantity": q})             # noqa: E731
        self.assertEqual(buy(5, self.boss).code, "NOT_OFFICE_HOLDER")
        res = buy(5)
        self.assertTrue(res.ok, res)
        row = PublicStock.objects.get(account=self.treasury)
        self.assertEqual((row.quantity, row.value_cents), (5, 3_500))
        seen = policy.indicators(self.city.pk)
        self.assertEqual((seen["stored"], seen["risk"], seen["coverage_days"]), (5, "no_consumption", None))
        self.starve()
        services.feeding_round(self.clk.now())
        seen = policy.indicators(self.city.pk)
        self.assertEqual((seen["stored"], seen["flow"]["units"], seen["risk"]), (3, 2, "covered"))
        with mock.patch.object(params, "STORAGE_BASE_UNITS", 5):
            self.assertEqual(buy(3).code, "PUBLIC_STORAGE_FULL")
        from procurement.audit import audit_procurement
        self.assertTrue(audit_procurement().ok, audit_procurement().findings)
        self.assertAuditsClean()


class LeftoverTests(HospitalBase):
    def test_a_nearly_sold_out_offer_does_not_hide_the_others(self):
        """Ensaio de 2026-12-28: o anúncio mais barato tinha 1 pão, a refeição pedia 2, e o país inteiro ficou sem comer com 486 pães anunciados."""
        rows = [{"offer": 1, "product": "bread", "unit_price_cents": 1_000, "remaining": 1, "sells_now": 1}, {"offer": 2, "product": "bread", "unit_price_cents": 1_100, "remaining": 50, "sells_now": 1},
                {"offer": 3, "product": "bread", "unit_price_cents": 1_200, "remaining": 50, "sells_now": 9}]
        with mock.patch.object(services.search, "cheapest_per_product", return_value=rows[:1]), mock.patch.object(services.search, "search", return_value={"offers": rows[1:]}):
            need = food_of("bread").nutrition_amount * 2
            cost, offer, units = services._best_food(None, need)
            self.assertEqual((cost, offer["offer"], units), (2_400, 3, 2))
            self.assertIsNone(services._best_food(2_399, need))
            self.assertEqual(services._best_food(None, need / 2)[1]["offer"], 1)


class WholesaleTests(HospitalBase):
    def test_the_factory_only_feeds_the_hospital_inside_an_experiment(self):
        """Sem loja, a emergência falha no jogo normal (3.3: Varejo). A chave experimental mede a alternativa."""
        from core import experimental
        seen = []

        def shelves(query, *a):
            seen.append(query.audience)
            return []
        with mock.patch.object(services.search, "cheapest_per_product", side_effect=shelves):
            self.assertIsNone(services._best_food(None, Decimal(10)))
            self.assertEqual(seen, ["player"])
            with experimental.experiment({services.WHOLESALE_PARAM: True}):
                self.assertIsNone(services._best_food(None, Decimal(10)))
        self.assertEqual(seen, ["player", "player", "company"])


class NotHungryTests(HospitalBase):
    def test_someone_hospitalized_but_well_fed_is_not_fed(self):
        Player.objects.filter(pk=self.patient.pk).update(nutrition=90, health=0, hospitalized_until=self.clk.now() + 6 * 3600, processed_until=self.clk.now())
        sync_player(self.patient.pk)
        self.assertEqual(HospitalStay.objects.get().feeding, NOT_NEEDED)
