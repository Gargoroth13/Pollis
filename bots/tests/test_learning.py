"""Modelo híbrido, memória, reward, treinamento, promoção e replay (P1.19; 21 §21.18-21.38, §21.48)."""
import random

from bots import learning, memory as mem, model, rewards, runner, tuning
from bots.actions import SYSTEM_OF
from bots.constants import ModelStatus
from bots.models import Bot, BotActionLog, BotDecisionLog, ModelVersion
from bots.policy import CAUTION, Context, Decision, HybridPolicy
from bots.targets import ENUMERATORS
from players import registry

from .base import BotsBase


def options(**actions):
    return {a: {"available": 1, "target_required": targeted, "code": "OK"} for a, targeted in actions.items()}


def context(personality="conservative", targets=lambda a: [], exploration=0.0):
    m = mem.new_memory(personality, random.Random(1))
    m["traits"]["exploration"] = exploration
    return Context("wealth", m, targets)


class CatalogTests(BotsBase):
    def test_every_registered_action_has_a_system_and_every_targeted_one_an_enumerator(self):
        descriptors = registry.list_descriptors()
        self.assertEqual({d.id for d in descriptors}, set(SYSTEM_OF))                          # nenhuma ação some da cobertura
        self.assertEqual({d.id for d in descriptors if d.target.required}, set(ENUMERATORS))      # e nenhuma é inalcançável para o Bot


class PolicyTests(BotsBase):
    OBS = {"energy": "50", "health": "100", "nutrition": "100", "burnout": "0", "qol_current": "1", "money_cents": 1000}

    def test_the_mask_is_law_and_the_best_score_wins_without_exploration(self):
        policy = HybridPolicy({"work": {"bias": 1.0}, "study": {"bias": 2.0}}, "NN-009")
        mask = options(work=False, study=False)
        self.assertEqual(policy.decide(self.OBS, mask, random.Random(1), context()).action_id, "study")
        mask["study"]["available"] = 0
        self.assertEqual(policy.decide(self.OBS, mask, random.Random(1), context()).action_id, "work")
        mask["work"]["available"] = 0
        self.assertIsNone(policy.decide(self.OBS, mask, random.Random(1), context()))

    def test_an_action_without_a_visible_target_is_skipped_not_invented(self):
        policy = HybridPolicy({"consume": {"bias": 5.0}}, "NN-009")
        self.assertEqual(policy.decide(self.OBS, options(consume=True, work=False), random.Random(1), context()).action_id, "work")
        chosen = policy.decide(self.OBS, options(consume=True, work=False), random.Random(1), context(targets=lambda a: ["bread"]))
        self.assertEqual((chosen.action_id, chosen.target), ("consume", "bread"))

    def test_a_cautious_action_is_never_a_fallback(self):
        policy = HybridPolicy({"consume": {"bias": 5.0}}, "NN-009")
        self.assertIsNone(policy.decide(self.OBS, options(consume=True, resign_office=False), random.Random(1), context()))
        self.assertIn("resign_office", CAUTION)

    def test_exploration_prefers_what_the_bot_has_tried_less(self):
        ctx = context(exploration=1.0)
        ctx.memory["actions"]["work"] = {"n": 400, "ok": 400, "mean": 0.0, "first": 0, "first_ok": 0}
        policy = HybridPolicy({}, "NN-009")
        picks = [policy.decide(self.OBS, options(work=False, study=False), random.Random(i), ctx).action_id for i in range(200)]
        self.assertGreater(picks.count("study"), 150)

    def test_individual_memory_makes_two_bots_with_the_same_model_decide_differently(self):
        a, b = context(), context()
        for _ in range(6):
            mem.record(a.memory, "study", True, 1.0, 1)
            mem.record(b.memory, "work", True, 1.0, 1)
        policy = HybridPolicy({}, "NN-009")
        mask = options(work=False, study=False, leisure=False)
        self.assertEqual([policy.decide(self.OBS, mask, random.Random(1), c).action_id for c in (a, b)], ["study", "work"])

    def test_the_shared_model_never_learns_a_preference_for_a_person_or_company(self):
        self.assertEqual(model.target_features({"company": 7, "candidate": 3, "party": {"kind": "player", "id": 9}, "kind": "worker", "salary_cents": 0}), {"kind=worker": 1.0, "salary_cents~": 0.0})


class RewardTests(BotsBase):
    BEFORE = {"net_worth_cents": 0, "health": "100", "nutrition": "100", "qol_current": "1"}

    def reward(self, personality, goal, action, ok, **after):
        parts = rewards.components(self.BEFORE, action, ok, {**self.BEFORE, **after}, mem.new_memory(personality, random.Random(1)))
        return rewards.reward(personality, goal, parts)

    def test_the_same_result_is_worth_different_things_for_different_goals(self):
        rich, politician = (float(self.reward("optimizer", g, "work", True, net_worth_cents=500_000).value) for g in ("wealth", "presidency"))
        self.assertGreater(rich, politician)
        won = [float(self.reward("optimizer", g, "vote", True, office="mayor").value) for g in ("wealth", "presidency")]
        self.assertGreater(won[1], won[0])

    def test_the_conservative_suffers_more_with_default_than_the_chaotic(self):
        a, b = (float(self.reward(p, "companies", "fund_company", True, companies_in_default=1).value) for p in ("conservative", "chaotic"))
        self.assertLess(a, b)

    def test_the_reward_explains_every_contribution(self):
        r = self.reward("optimizer", "wealth", "work", True, net_worth_cents=100_000)
        self.assertAlmostEqual(float(r.value), sum(float(s.amount) for s in r.steps), places=5)
        self.assertIn("wealth", [s.key for s in r.steps])


class CycleTests(BotsBase):
    def setUp(self):
        super().setUp()
        self.version = learning.ensure_active(self.run_)
        self.bots_ = [self.make_bot(archetype=a) for a in ("magnate", "explorer", "politician", "conservative")]

    def play(self, rounds, policy=None):
        for _ in range(rounds):
            self.go(3600)
            active = learning.active()
            Bot.objects.update(next_eval_at=self.clk.now())
            m = runner.run_due(self.run_, policy or HybridPolicy(active.weights, active.key))
            self.assertEqual(m.errors, 0)

    def test_reward_is_born_only_after_the_action_and_feeds_the_individual_memory(self):
        class Study:
            model_version = "scripted"

            def decide(self, *_):
                return Decision("study")
        self.play(1, Study())
        self.assertFalse(BotDecisionLog.objects.filter(reward__isnull=False).exists())
        self.play(1, Study())
        first = BotDecisionLog.objects.filter(eval_no=1).first()
        self.assertIsNotNone(first.reward)
        self.assertIn("education", BotDecisionLog.objects.get(bot__archetype="politician", eval_no=1).reward_parts)
        memory = self.fresh(self.bots_[0]).memory
        self.assertEqual((memory["actions"]["study"]["n"], memory["last_action"]), (1, "study"))
        self.assertEqual(mem.knowledge(memory)["education"]["level"], mem.DISCOVERED)
        self.assertIsNotNone(mem.knowledge(memory)["companies"]["contact_at"])                 # contato (ação disponível) ≠ uso
        self.assertEqual(mem.knowledge(memory)["companies"]["uses"], 0)

    def test_training_creates_a_new_checkpoint_and_never_overwrites_the_old_one(self):
        self.play(12)
        self.assertIsNone(learning.train(self.run_, minimum=10 ** 6))                         # sem experiências suficientes não há treino
        old = dict(ModelVersion.objects.get(pk=self.version.pk).weights)
        new = learning.train(self.run_, minimum=20)
        self.assertEqual((new.key, new.parent_id, new.status), ("NN-002", self.version.pk, ModelStatus.EXPERIMENTAL.value))
        self.assertTrue(new.weights)
        self.assertEqual(ModelVersion.objects.get(pk=self.version.pk).weights, old)
        self.assertEqual(learning.active().pk, self.version.pk)                              # experimental não substitui o ativo
        self.assertIsNone(learning.train(self.run_, minimum=20))                              # as mesmas experiências não treinam duas vezes

    def test_a_model_that_looks_beyond_the_batch_is_not_punished_for_it(self):
        """Reward constante r vale r/(1−γ) para sempre. A régua antiga, cortada no fim do lote, preferia o modelo que não previa nada."""
        gamma, r = tuning.get("discount"), 0.1
        rows, seen, tail = [], 0.0, 1.0
        for i in range(60, 0, -1):
            seen, tail = r + gamma * seen, gamma * tail
            rows.append({"id": i, "goal": "wealth", "archetype": "x", "bot": 1, "action": "study", "target": None, "reward": r, "phi": {"bias": 1.0}, "next": {"bias": 1.0}, "actions": ["study"], "return": seen, "tail": tail})
        for s in rows:
            s["last"] = rows[0]
        error = lambda weights: learning._measure(weights, rows)["groups"]["all"]["error"]                    # noqa: E731
        self.assertLess(error({"*": {"bias": r / (1 - gamma)}}), 1e-6)
        self.assertGreater(error({}), 1)

    def test_luck_is_not_mistaken_for_value(self):
        """Dez ações que rendem zero em média: o alvo de um passo soma a melhor nota de cada vez e promete o que nunca veio; o retorno vivido fica perto da verdade."""
        def predicted(**values):
            rng, gamma, rows, seen, tail = random.Random(5), 0.98, [], 0.0, 1.0
            names = [f"a{i}" for i in range(10)]
            for i in range(600, 0, -1):
                reward = rng.choice((-1.0, 1.0))
                seen, tail = reward + gamma * seen, gamma * tail
                rows.append({"id": i, "goal": "wealth", "action": rng.choice(names), "target": None, "reward": reward, "phi": {"bias": 1.0}, "next": {"bias": 1.0}, "actions": names, "return": seen, "tail": tail})
            for r in rows:
                r["last"] = rows[0]
            weights = {}
            with tuning.override(values):
                for _ in range(8):
                    learning._fit(weights, rows, rng)
            return model.best_value(weights, "wealth", {"bias": 1.0}, names)
        lived, promised = predicted(), predicted(learning_rate=0.4, realised=0)
        self.assertLess(abs(lived), 3)
        self.assertGreater(promised, 2 * abs(lived) + 1)

    def test_three_lucky_resignations_do_not_become_advice(self):
        """O modelo que mandou 28 empregados se demitirem na mesma hora tinha visto quatro demissões, todas de gente que ia bem."""
        phi = {"bias": 1.0}
        weights = {"resign": {"bias": 2.0}, "work": {"bias": 0.5}, model.SEEN: {"resign": 4, "work": 5_000}}
        note = lambda a, doubt: model.preference(weights, "wealth", a, phi, doubt)                         # noqa: E731
        self.assertGreater(note("resign", 0), note("work", 0))
        self.assertLess(note("resign", 200), note("work", 200))
        weights[model.SEEN]["resign"] = 5_000
        self.assertGreater(note("resign", 200), note("work", 200))                                          # com experiência de verdade, a nota vale inteira
        del weights[model.SEEN]
        self.assertEqual(note("resign", 200), 2.0)

    def test_nobody_undoes_something_without_a_reason(self):
        policy = HybridPolicy({"resign": {"bias": 9.0}}, "NN-T")
        mask = options(resign=False, work=False)
        decide = lambda wants: policy.decide({"energy": 90}, mask, random.Random(3), Context("wealth", context().memory, lambda a: [], wants))           # noqa: E731
        self.assertEqual(decide(lambda a: True).action_id, "resign")
        d = decide(lambda a: a != "resign")
        self.assertEqual((d.action_id, d.exploration["unwanted"]), ("work", ["resign"]))

    def test_only_an_approved_model_is_promoted_and_rollback_restores_the_previous(self):
        self.play(12)
        new = learning.train(self.run_, minimum=20)
        self.assertFalse(learning.promote(new.pk))
        learning.evaluate(new)
        self.assertEqual(new.evaluation["checks"]["no_invalid_actions"], True)
        self.assertTrue(any(k.startswith("archetype:") for k in new.evaluation["new"]["groups"]))
        self.assertTrue(any(k.startswith("system:") for k in new.evaluation["new"]["groups"]))
        ModelVersion.objects.filter(pk=new.pk).update(status=ModelStatus.APPROVED.value)
        self.assertTrue(learning.promote(new.pk))
        self.assertEqual(learning.active().pk, new.pk)
        self.assertTrue(learning.rollback(1))
        self.assertEqual(learning.active().pk, self.version.pk)
        self.assertEqual(ModelVersion.objects.filter(status=ModelStatus.ACTIVE.value).count(), 1)

    def test_learning_moves_the_model_towards_what_pays(self):
        weights = {}
        phi = {"bias": 1.0}
        for _ in range(400):
            model.update(weights, "wealth", "work", phi, None, 1.0 - model.score(weights, "wealth", "work", phi))
            model.update(weights, "wealth", "study", phi, None, -1.0 - model.score(weights, "wealth", "study", phi))
        self.assertGreater(model.score(weights, "wealth", "work", phi), 0.9)
        self.assertLess(model.score(weights, "wealth", "study", phi), -0.9)

    def test_replay_reproduces_every_recorded_decision(self):
        self.play(8)
        rows = list(BotDecisionLog.objects.exclude(chosen_action=None).values_list("pk", flat=True))
        self.assertGreater(len(rows), 10)
        for pk in rows:
            r = learning.replay(pk)
            self.assertTrue(r["same"], r)

    def test_bots_only_execute_actions_that_were_in_the_mask(self):
        self.play(10)
        for log in BotActionLog.objects.select_related("decision"):
            self.assertEqual(log.decision.available_actions[log.action], 1)
