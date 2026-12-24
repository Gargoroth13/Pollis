"""Cobertura, lacunas, anomalias, dashboards e cenário (P1.18, P1.21, P1.22; 21 §21.39-21.51, cenário inicial)."""
import json
from pathlib import Path
from unittest import mock

from accounts.models import Usuario
from bots import dashboard, learning, memory as mem, monitor, population, runner, scenario
from bots.models import Anomaly, Bot, BotActionLog, BotDecisionLog, EconomyDay
from bots.policy import HybridPolicy
from django.urls import reverse
from ledger.models import Entry
from politics.models import Mandate
from properties.audit import audit_properties
from properties.models import ActiveResidence

from .base import BotsBase

CONFIG = json.loads((Path(__file__).resolve().parents[1] / "scenarios" / "ensaio.json").read_text(encoding="utf-8"))


class GapTests(BotsBase):
    def give(self, bot, action, uses, ok, contact=True):
        m = self.fresh(bot).memory
        from bots.actions import system_of
        if contact:
            m.setdefault("contact", {})[system_of(action)] = self.clk.now()
        if uses:
            m["actions"][action] = {"n": uses, "ok": ok, "mean": 0.0, "first": self.clk.now(), "first_ok": self.clk.now() if ok else None}
        Bot.objects.filter(pk=bot.pk).update(memory=m)

    def test_the_four_situations_of_the_design_are_told_apart(self):
        bots = [self.make_bot() for _ in range(12)]
        for i, b in enumerate(bots):
            self.give(b, "found_company", 0, 0)                          # todos podiam, ninguém tentou
            self.give(b, "propose_contract", 5, 1)                       # tentaram muito e falham
            self.give(b, "travel", 4, 4)                                 # sabem usar, usam pouco
        s = monitor.systems(self.run_)
        self.assertEqual({k: s[k]["diagnosis"] for k in ("politics", "companies", "contracts", "travel")},
                         {"politics": "lack_of_opportunity", "companies": "lack_of_discovery", "contracts": "learning_failure", "travel": "known_but_not_prioritized"})

    def test_repeated_unproductive_action_is_flagged_once_a_day(self):
        bot = self.make_bot()
        for n in range(1, 21):
            d = BotDecisionLog.objects.create(bot=bot, at=self.clk.now(), eval_no=n, decision_seed=1, game_version="x", model_version="x", goal="wealth", observation={}, available_actions={})
            BotActionLog.objects.create(bot=bot, decision=d, at=self.clk.now(), action="work", success=False, code="NOPE")
        found = monitor.detect(self.run_)
        self.assertEqual([(a.code, a.subject, a.detail["action"]) for a in found], [("REPEATED_ACTION", f"bot:{bot.pk}", "work")])
        self.assertEqual(monitor.detect(self.run_), [])
        self.assertEqual(Anomaly.objects.count(), 1)

    def test_a_bot_without_progress_is_flagged_and_a_new_one_is_not(self):
        bot = self.make_bot()
        obs = {"skill_intelligence": "10", "net_worth_cents": 100}
        BotDecisionLog.objects.create(bot=bot, at=self.clk.now(), eval_no=1, decision_seed=1, game_version="x", model_version="x", goal="wealth", observation=obs, available_actions={})
        Bot.objects.filter(pk=bot.pk).update(last_observation=obs)
        self.assertEqual(monitor.detect(self.run_), [])
        self.go(8 * 86_400)
        self.assertEqual([a.code for a in monitor.detect(self.run_)], ["NO_PROGRESSION"])
        Bot.objects.filter(pk=bot.pk).update(last_observation={**obs, "skill_intelligence": "11"})
        self.go(86_400)
        self.assertEqual(monitor.detect(self.run_), [])

    def test_the_economy_snapshot_is_one_per_game_day(self):
        self.make_bot()
        self.assertTrue(monitor.daily(self.run_))
        self.assertFalse(monitor.daily(self.run_))
        self.go(86_400)
        self.assertTrue(monitor.daily(self.run_))
        self.assertEqual(EconomyDay.objects.count(), 2)

    def test_gini(self):
        self.assertEqual((monitor._gini([]), monitor._gini([5, 5, 5])), (0.0, 0.0))
        self.assertAlmostEqual(monitor._gini([0, 0, 0, 100]), 0.75)


class DashboardPageTests(BotsBase):
    def setUp(self):
        super().setUp()
        self.bot = self.make_bot(archetype="explorer")
        version = learning.ensure_active(self.run_)
        for _ in range(3):
            self.go(3600)
            Bot.objects.update(next_eval_at=self.clk.now())
            runner.run_due(self.run_, HybridPolicy(version.weights, version.key))

    def urls(self):
        d = BotDecisionLog.objects.first()
        return [reverse("bots:index"), reverse("bots:integrity"), reverse("bots:economy", args=[self.run_.pk]), reverse("bots:overview", args=[self.run_.pk]), reverse("bots:archetypes", args=[self.run_.pk]), reverse("bots:bots", args=[self.run_.pk]),
                reverse("bots:bot", args=[self.bot.pk]), reverse("bots:decision", args=[d.pk]), reverse("bots:decision", args=[d.pk]) + "?replay=1"]

    def test_only_staff_can_see_who_is_a_bot(self):
        user = Usuario.objects.create_user(username="comum", password="x")
        self.client.force_login(user)
        for url in self.urls():
            self.assertEqual(self.client.get(url).status_code, 302, url)

    def test_every_page_works_for_staff_in_html_and_json(self):
        self.client.force_login(Usuario.objects.create_user(username="dev", password="x", is_staff=True))
        for url in self.urls():
            self.assertEqual(self.client.get(url).status_code, 200, url)
        data = self.client.get(reverse("bots:overview", args=[self.run_.pk]) + "?format=json").json()
        self.assertTrue({"population", "systems", "economy", "anomalies", "models", "performance", "wellbeing"} <= set(data))
        view = self.client.get(reverse("bots:bot", args=[self.bot.pk]) + "?format=json").json()
        self.assertEqual(view["plan"]["life_goal"], "discovery")
        self.client.post(reverse("bots:freeze", args=[self.bot.pk]))
        self.assertEqual(self.fresh(self.bot).status, "frozen")

    def test_the_archetype_view_aggregates_each_profile(self):
        a = dashboard.archetypes(self.run_)["explorer"]
        self.assertEqual(a["bots"], 1)
        self.assertIsNotNone(a["reward_mean"])


class ScenarioTests(BotsBase):
    def test_missing_values_are_refused_and_listed_never_invented(self):
        broken = {**CONFIG, "grants": {"player": 1}}
        broken.pop("auctions")
        with self.assertRaises(scenario.ScenarioError) as e:
            scenario.validate(broken)
        text = " ".join(e.exception.problems)
        for word in ("auctions", "union", "state", "municipality"):
            self.assertIn(word, text)
        with self.assertRaises(scenario.ScenarioError):
            scenario.validate({**CONFIG, "governments": False})

    def test_the_scenario_fills_every_office_with_real_accounts_that_reside_there(self):
        result = scenario.apply(self.run_, CONFIG)
        self.assertEqual(scenario.inoperative(), [])
        self.assertEqual(result["officeholders"], Mandate.objects.filter(ended_at__isnull=True).count())
        for m in Mandate.objects.all():
            self.assertTrue(Bot.objects.filter(player_id=m.holder_id).exists())
            self.assertTrue(ActiveResidence.objects.filter(player_id=m.holder_id).exists())
        from politics import rules
        from politics.constants import Office
        for m in Mandate.objects.filter(office__in=("mayor", "governor")):
            self.assertTrue(rules.resides_in(m.holder_id, Office(m.office), m.territory))
        self.assertTrue(audit_properties().ok, audit_properties().findings)
        self.assertEqual(set(Entry.objects.values_list("nature", flat=True)), {"scenario_grant"})         # todo o dinheiro tem origem documentada
        with self.assertRaises(scenario.ScenarioError):
            scenario.apply(self.run_, CONFIG)                                                          # é ponto de partida: não se aplica duas vezes

    def test_a_population_smaller_than_the_offices_is_refused_as_a_whole(self):
        small = population.start_run("p", target_population=2, creation_interval_real_seconds=1, global_seed=1)
        with self.assertRaises(scenario.ScenarioError):
            scenario.apply(small, CONFIG)
        self.assertEqual((Mandate.objects.count(), Bot.objects.filter(run=small).count()), (0, 0))
