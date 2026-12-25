"""Choques de ensaio: passam pelos serviços do jogo, não criam dinheiro e dizem o que fizeram."""
from bots import population, scenario, shocks
from bots.models import Bot
from bots.tests.test_monitor import CONFIG
from budget.constants import Level
from budget.govs import account_of
from companies import services as companies
from core import ticks
from core.models import WorldClock
from geography.models import City
from insolvency.models import Bankruptcy
from ledger import services as ledger
from players.tests.base import PlayerTestCase
from politics import rules
from politics.constants import Office
from politics.models import Election, Mandate


class ShockTests(PlayerTestCase):
    def setUp(self):
        super().setUp()
        self.run_ = population.start_run("choque", target_population=30, creation_interval_real_seconds=1, global_seed=1)
        scenario.apply(self.run_, CONFIG)
        WorldClock.load()
        WorldClock.objects.update(world_processed_until=self.clk.now())            # o mundo parte do relógio do teste

    def test_only_known_shocks_with_a_day_are_accepted(self):
        for bad in ([{"kind": "meteoro", "day": 1}], [{"kind": "closure"}], ["closure"]):
            with self.assertRaises(ValueError):
                shocks.parse(bad)

    def test_a_shock_happens_once_on_its_day(self):
        planned = shocks.parse([{"kind": "late_entry", "day": 2, "count": 5}])
        applied = shocks.due(self.run_, planned, [], 1.9)
        self.assertEqual(applied, [])
        applied += shocks.due(self.run_, planned, applied, 2.0)
        applied += shocks.due(self.run_, planned, applied, 3.0)
        self.assertEqual((len(applied), self.run_.target_population), (1, 35))

    def test_the_city_drain_moves_money_and_creates_none(self):
        cities = [account_of(Level.MUNICIPALITY, c).pk for c in City.objects.values_list("pk", flat=True)]
        total = lambda: sum(ledger.balance_of(a) for a in (*cities, ledger.union_account().pk))
        before = total()
        shocks.apply(self.run_, shocks.parse([{"kind": "city_drain", "day": 0, "percent": 50}])[0])
        self.assertEqual(total(), before)
        self.assertEqual({ledger.balance_of(a) for a in cities}, {CONFIG["grants"]["municipality"] // 2})

    def test_a_resignation_uses_the_action_of_the_office_and_opens_an_election(self):
        result = shocks.apply(self.run_, shocks.parse([{"kind": "resignation", "day": 0, "office": "mayor"}])[0])
        self.assertEqual(len(result["resigned"]), 1)
        self.assertFalse(Mandate.objects.filter(holder_id=result["resigned"][0], ended_at__isnull=True).exists())
        self.clk.advance(days=1)
        ticks.advance_world()
        self.assertTrue(Election.objects.filter(office="mayor", status="registration").exists())

    def test_veterans_become_eligible_by_age_and_charisma(self):
        shocks.apply(self.run_, shocks.parse([{"kind": "veterans", "day": 0}])[0])
        bot = Bot.objects.order_by("pk").first()
        checks = {c["key"]: c["ok"] for c in rules.eligibility(bot.player_id, Office.DEPUTY, 0, rules.rules_in_force(Office.DEPUTY), self.clk.now())}
        self.assertEqual((checks["account_days"], checks["charisma"]), (True, True))

    def test_ruin_leads_to_a_bankruptcy_by_the_rules_of_the_game(self):
        owner = Bot.objects.order_by("-pk").first().player_id
        firm = companies.found_company(owner, "retail", "Loja", 0).detail["company"]
        result = shocks.apply(self.run_, shocks.parse([{"kind": "ruin", "day": 0, "product": None}])[0])
        self.assertEqual(list(result["owed_cents"]), [firm])
        self.clk.advance(days=1)
        ticks.advance_world()
        self.assertEqual(Bankruptcy.objects.get().company_id, firm)
