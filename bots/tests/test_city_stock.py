"""Estoque público no dia zero (GD 2026-12-30, seção 11): dotação explícita, registrada e igual para todos os Municípios."""
from bots import experiments, population, scenario
from bots.tests.test_monitor import CONFIG
from catalog.loader import sync_catalog
from core.models import WorldClock
from geography.models import City
from players.tests.base import PlayerTestCase
from budget.constants import Level
from budget.fiscal import account_of
from procurement.models import PublicStockMovement
from procurement.services import stock_of


class CityStockTests(PlayerTestCase):
    def test_every_city_starts_with_the_declared_units_and_a_trail(self):
        WorldClock.load()
        run = population.start_run("estoque", target_population=22, creation_interval_real_seconds=1, global_seed=1)
        scenario.apply(run, {**CONFIG, "city_stock": {"bread": 30, "school_supplies": 5}})
        cities = list(City.objects.values_list("pk", flat=True))
        for city in cities:
            account = account_of(Level.MUNICIPALITY, city)
            self.assertEqual((stock_of(account.pk, "bread"), stock_of(account.pk, "school_supplies")), (30, 5))
        self.assertEqual(PublicStockMovement.objects.filter(operation="scenario").count(), 2 * len(cities))

    def test_what_a_city_cannot_keep_is_refused_and_the_builder_only_adds_what_was_asked(self):
        for bad in ({"steel": 5}, {"bread": 0}, [1]):
            with self.assertRaises(scenario.ScenarioError):
                scenario.validate({**CONFIG, "city_stock": bad})
        sync_catalog()
        self.assertNotIn("city_stock", experiments.config(100))
        self.assertEqual(experiments.config(100, hospital_food=40)["city_stock"], {"bread": 40})
