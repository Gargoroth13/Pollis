"""Economia alimentar do cenário inicial (D-20): empresas e pessoas reais, dotações explícitas e nenhuma regra especial depois da partida."""
import copy

from bots import economy, population, scenario
from bots.models import Bot
from bots.rehearsal import audit_everything
from bots.scenario import ScenarioError
from catalog.loader import sync_catalog
from companies import production, stock
from companies.models import Company, Position
from ledger import services as ledger
from ledger.constants import Nature
from ledger.models import Entry
from market import search
from players.tests.base import PlayerTestCase

FOOD = {"owner_salary_cents": 0, "stages": [
    {"type": "matrix", "product": "wheat", "companies": 1, "workers": 2, "salary_cents": 500, "price_cents": 800, "stock": {"wheat": 60}},
    {"type": "industrial", "product": "flour", "companies": 1, "workers": 1, "salary_cents": 500, "price_cents": 1400, "stock": {"wheat": 40, "flour": 50}},
    {"type": "industrial", "product": "bread", "companies": 1, "workers": 1, "salary_cents": 500, "price_cents": 2000, "stock": {"flour": 40, "bread": 50}},
    {"type": "retail", "product": "bread", "companies": 2, "workers": 1, "salary_cents": 500, "price_cents": 2400, "stock": {"bread": 80}}]}
CONFIG = {"name": "comida", "governments": True, "service_credit": {"governor": 1, "mayor": 1}, "auctions": [], "food_economy": FOOD,
          "grants": {"player": 5_000_000, "union": 100_000_000, "state": 10_000_000, "municipality": 5_000_000, "matrix_company": 3_000_000, "industrial_company": 4_000_000,
                     "retail_company": 2_000_000}}


class FoodEconomyTests(PlayerTestCase):
    def setUp(self):
        super().setUp()
        sync_catalog()

    def apply(self, config=CONFIG, target=60):
        run = population.start_run("comida", target_population=target, creation_interval_real_seconds=1, global_seed=3)
        return run, scenario.apply(run, config)

    def test_the_companies_open_already_working_owned_and_staffed_by_the_population(self):
        run, out = self.apply()
        self.assertEqual((out["food_companies"], out["food_workers"]), (5, 6))
        bots = set(Bot.objects.filter(run=run).values_list("player_id", flat=True))
        for p in Position.objects.exclude(holder=None):
            self.assertIn(p.holder_id, bots)
        self.assertEqual(Company.objects.count(), 5)
        self.assertTrue(all(c.stars == 1 and c.location.lot_id for c in Company.objects.select_related("location")))
        self.assertEqual({production.line_of(c.pk).product.key for c in Company.objects.exclude(type="retail")}, {"wheat", "flour", "bread"})
        food = search.search(search.Query(purpose="food", audience="player"))
        self.assertEqual((food["total"], food["offers"][0]["unit_price_cents"]), (2, 2400))
        self.assertTrue(all(not v for v in audit_everything().values()), audit_everything())

    def test_every_endowment_is_a_recorded_grant_and_nothing_is_repeated(self):
        self.apply()
        for c in Company.objects.all():
            grants = Entry.objects.filter(to_account=ledger.get_or_create_account(ledger.AccountKind.COMPANY, c.pk), nature=Nature.SCENARIO_GRANT.value)
            self.assertEqual([g.amount for g in grants], [CONFIG["grants"][f"{c.type}_company"]])
        self.assertFalse(Entry.objects.filter(nature=Nature.COMPANY_FOUNDING.value).exists())
        mill = Company.objects.get(name__startswith="Farinha")
        self.assertEqual(stock.quantity_of(mill.pk, "wheat"), 40)

    def test_a_missing_endowment_or_a_small_population_refuses_the_whole_scenario(self):
        broken = copy.deepcopy(CONFIG)
        del broken["grants"]["retail_company"]
        with self.assertRaises(ScenarioError) as e:
            self.apply(broken)
        self.assertIn("retail_company", str(e.exception))
        with self.assertRaises(ScenarioError):
            self.apply(target=12)
        too_much = copy.deepcopy(CONFIG)
        too_much["food_economy"]["stages"][0]["stock"]["wheat"] = 501              # acima da capacidade de 1 estrela
        with self.assertRaises(ScenarioError):
            self.apply(too_much)
        self.assertFalse(Company.objects.exists())

    def test_sizing_follows_the_recipes_and_the_nutrition_rules(self):
        need = economy.sizing(100, "bread", 15)
        self.assertEqual({k: v["units_per_day"] for k, v in need.items()}, {"bread": 240, "flour": 240, "wheat": 240, "retail": 240})     # 2,4 pães por pessoa e dia
        self.assertEqual((need["wheat"]["workers"], need["retail"]["workers"]), (16, 2))
