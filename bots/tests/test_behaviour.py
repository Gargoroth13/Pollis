"""A medida de comportamento conta só as situações em que o Bot podia escolher, e separa "não aconteceu" de "não fez"."""
from collections import Counter

from bots import behaviour, population
from bots.models import BotDecisionLog
from players.tests.base import PlayerTestCase


class BehaviourTests(PlayerTestCase):
    def setUp(self):
        super().setUp()
        self.run_ = population.start_run("b", target_population=1, creation_interval_real_seconds=1, global_seed=1)
        self.bot = population.create_bot(self.run_)
        self.n = 0

    def log(self, action, code="OK", nutrition=20, available=("consume", "study"), **seen):
        self.n += 1
        BotDecisionLog.objects.create(bot=self.bot, at=self.clk.now(), eval_no=self.n, decision_seed=1, game_version="t", model_version="t", goal="wealth", chosen_action=action, result_code=code,
                                      observation={"nutrition": str(nutrition), "employed": False, "food_units": 1, **seen}, available_actions={a: True for a in available}, exploration={"kind": "exploit"}, reward=1)

    def test_rates_count_only_the_choices_that_existed(self):
        self.log("consume")
        self.log("study")
        self.log("study", available=("study",))                       # com fome, mas sem comida para escolher: não conta
        self.log("study", nutrition=90)
        self.clk.advance(days=1)
        self.log("study", code="X", nutrition=60)
        self.log("study", code="X", nutrition=60)
        first, second = behaviour.by_day(self.run_)
        self.assertEqual((first["eats_when_hungry"], first["eats_when_full"], first["works_when_employed"]), (0.5, 0.0, None))
        self.assertEqual((second["eats_when_hungry"], second["refused_share"], second["repeated_refusals"]), (None, 1.0, 0.5))

    def test_variety(self):
        self.assertEqual((behaviour.entropy(Counter(a=5)), behaviour.entropy(Counter(a=5, b=5))), (0.0, 1.0))
