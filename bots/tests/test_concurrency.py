"""
Concorrência do Bot Test: dois trabalhadores avaliando o mesmo Bot e duas passadas do Population Controller ao mesmo tempo.
O Bot é travado (`SELECT ... FOR UPDATE`, PostgreSQL) e a avaliação confere o vencimento DENTRO da trava: só uma avaliação acontece (nenhuma ação extra,
21 §21.4). A criação serializa pela linha da execução. Em SQLite o banco serializa as escritas; as propriedades marcadas `CROSS_ROW` só valem em PostgreSQL.
A remoção de uma trava só é detectada parcialmente (temporização): a segunda defesa é a restrição única (`bot_unique_index_per_run`, `botdecision_unique_eval`).
"""
import threading
import unittest

from django.db import connection
from django.test import TransactionTestCase

from bots import learning, population, runner, scheduler
from bots.models import Bot, BotActionLog, BotDecisionLog, ModelVersion
from bots.policy import Decision
from catalog.loader import sync_catalog
from core.clock import ManualClock, use_clock
from geography.balance import get_scenario
from geography.generator import generate_world
from geography.tests.base import SMALL
from inventory import services as inventory
from inventory.constants import Operation
from ledger import services as ledger
from ledger.tests.test_scenario_concurrency import run_together
from players.tests.base import T0

ON_PG = connection.vendor == "postgresql"
CROSS_ROW = unittest.skipUnless(ON_PG, "ordem entre linhas: só o SELECT ... FOR UPDATE (PostgreSQL) a garante")
ROUNDS = 10


class Work:
    model_version = "scripted"

    def decide(self, observation, mask, rng):
        return Decision("work")


class BotConcurrencyTests(TransactionTestCase):
    def setUp(self):
        generate_world(get_scenario(**SMALL))
        self.clk = ManualClock(T0)
        cm = use_clock(self.clk)
        cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        self.run_ = population.start_run("c", target_population=50, creation_interval_real_seconds=1, global_seed=3, max_creation_burst=50)

    def at_clock(self, fn):
        def run():
            with use_clock(self.clk):
                return fn()
        return run

    @CROSS_ROW
    def test_two_workers_evaluating_the_same_bot_produce_exactly_one_evaluation(self):
        for _ in range(ROUNDS):
            bot = population.create_bot(self.run_)
            Bot.objects.filter(pk=bot.pk).update(next_eval_at=self.clk.now())
            jobs = run_together(self.at_clock(lambda: runner.evaluate(bot.pk, Work())), self.at_clock(lambda: runner.evaluate(bot.pk, Work())))
            results = [j.result for j in jobs]
            self.assertEqual(sum(r is not None for r in results), 1, results)
            b = Bot.objects.get(pk=bot.pk)
            self.assertEqual(b.eval_count, 1)
            self.assertEqual(BotDecisionLog.objects.filter(bot=b).count(), 1)
            self.assertEqual(BotActionLog.objects.filter(bot=b).count(), 1)

    def test_workers_split_the_due_bots_without_overlap_or_gap(self):
        bots = {population.create_bot(self.run_).pk for _ in range(7)}
        Bot.objects.update(next_eval_at=self.clk.now())
        slices = [set(scheduler.due(self.clk.now(), run_id=self.run_.pk, shard=(i, 3))) for i in range(3)]
        self.assertEqual(set().union(*slices), bots)
        self.assertEqual(sum(len(s) for s in slices), 7)

    @CROSS_ROW
    def test_two_bots_acting_on_each_other_at_the_same_time_never_deadlock(self):
        """A trava do próprio Bot/jogador não pode ficar aberta durante a ação: A→B e B→A travariam um ao outro."""
        sync_catalog()
        ledger.create_scenario("t", {"player": 10_000_00})
        self.assertTrue(ledger.activate_scenario("t", ("player",)).ok)
        pair = [population.create_bot(self.run_) for _ in range(2)]
        for b in pair:
            self.assertTrue(inventory.credit(b.player_id, "bread", ROUNDS, operation=Operation.PURCHASE, origin="t", key=f"g{b.pk}", reference_kind="t", reference_id=b.pk).ok)

        both = threading.Barrier(2)

        class SendTo:
            model_version = "scripted"

            def __init__(self, other):
                self.other = other

            def decide(self, observation, mask, rng):
                both.wait(10)                                  # os dois já observaram (e já soltaram as travas da observação) antes de qualquer um agir
                return Decision("send_item", {"recipient": self.other, "product": "bread", "quantity": 1})
        for _ in range(ROUNDS):
            Bot.objects.update(next_eval_at=self.clk.now())
            jobs = run_together(*(self.at_clock(lambda a=a, b=b: runner.evaluate(a.pk, SendTo(b.player_id))) for a, b in (pair, pair[::-1])))
            self.assertEqual([j.result["result"] for j in jobs], ["OK", "OK"], [j.error for j in jobs])

    @CROSS_ROW
    def test_workers_starting_together_share_one_first_model(self):
        for _ in range(ROUNDS):
            ModelVersion.objects.all().delete()
            jobs = run_together(self.at_clock(lambda: learning.ensure_active(self.run_).pk), self.at_clock(lambda: learning.ensure_active(self.run_).pk))
            self.assertEqual([j.error for j in jobs], [None, None])
            self.assertEqual((len({j.result for j in jobs}), ModelVersion.objects.count()), (1, 1))

    @CROSS_ROW
    def test_concurrent_creation_passes_never_exceed_the_slots_or_duplicate_an_index(self):
        population.due_creations(self.run_, 1000.0)           # ancora o relógio de criação
        for r in range(ROUNDS):
            run = population.start_run(f"r{r}", target_population=100, creation_interval_real_seconds=1, global_seed=r, max_creation_burst=100)
            population.due_creations(run, 1000.0)
            jobs = run_together(lambda: population.due_creations(run, 1005.0), lambda: population.due_creations(run, 1005.0))
            self.assertEqual(sorted(j.result for j in jobs), [0, 5])            # 5 criações devidas, concedidas uma única vez
        bots = [population.create_bot(self.run_) for _ in range(3)]
        jobs = run_together(lambda: population.create_bot(self.run_), lambda: population.create_bot(self.run_))
        self.assertEqual(len({b.index for b in Bot.objects.filter(run=self.run_)}), Bot.objects.filter(run=self.run_).count())
        del bots, jobs
