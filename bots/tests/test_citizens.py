"""Cidadãos de antes do dia zero (P-16; mandato do GD de 2026-12-27, 5.1)."""
from bots import citizens, experiments, population, scenario
from bots.audit import audit_bots
from bots.models import Bot, CitizenHistory
from catalog.loader import sync_catalog
from ledger.models import Entry
from players.models import Player
from players.tests.base import PlayerTestCase
from politics import rules
from politics.constants import Office
from politics.models import Mandate
from schools import learning
from schools.models import Diploma, Enrollment

from .test_food_economy import CONFIG

DAY = 86_400
PEOPLE = {"established_percent": 60, "max_account_days": 360}


class CitizenTests(PlayerTestCase):
    def setUp(self):
        super().setUp()
        sync_catalog()

    def build(self, **changes):
        run = population.start_run("cidadaos", target_population=80, creation_interval_real_seconds=1, global_seed=3)
        return run, scenario.apply(run, {**CONFIG, "citizens": PEOPLE, **changes})

    def test_ages_differ_everything_is_recorded_and_no_money_appears(self):
        run, result = self.build()
        now = self.clk.now()
        ages = {(now - p.created_at_game) // DAY for p in Player.objects.all()}
        self.assertGreater(len(ages), 10)
        self.assertIn(0, ages)                                                                             # e há quem esteja começando
        self.assertEqual(result["established"], CitizenHistory.objects.count())
        self.assertEqual(set(Entry.objects.values_list("nature", flat=True)), {"scenario_grant"})
        self.assertTrue(audit_bots()["ok"], audit_bots()["findings"])
        for h in CitizenHistory.objects.select_related("bot__player"):
            self.assertEqual(Enrollment.objects.filter(player=h.bot.player, ended_at__isnull=True).exists(), h.account_days < learning.phase_days())
            self.assertEqual(set(Diploma.objects.filter(player=h.bot.player).values_list("course", flat=True)), {h.course} - {None})

    def test_whoever_governs_could_have_been_elected_by_age(self):
        self.build()
        for m in Mandate.objects.filter(ended_at__isnull=True):
            checks = {c["key"]: c["ok"] for c in rules.eligibility(m.holder_id, Office(m.office), m.territory, rules.rules_in_force(Office(m.office)), self.clk.now())}
            self.assertTrue(checks["account_days"], checks)

    def test_the_same_seed_gives_the_same_people_and_the_audit_sees_a_forged_age(self):
        self.build()
        first = list(CitizenHistory.objects.order_by("bot__index").values_list("bot__index", "account_days", "course"))
        bot = Bot.objects.filter(history__isnull=False).first()
        with self.assertRaises(ValueError):
            bot.history.save()
        CitizenHistory.objects.all().delete()
        Diploma.objects.all()._raw_delete("default")
        citizens.populate(bot.run, PEOPLE, "x", self.clk.now(), set(Mandate.objects.values_list("holder_id", flat=True)))
        self.assertEqual(first, list(CitizenHistory.objects.order_by("bot__index").values_list("bot__index", "account_days", "course")))
        Player.objects.filter(pk=bot.player_id).update(created_at_game=0)
        self.assertEqual([f["code"] for f in audit_bots()["findings"]], ["ACCOUNT_AGE_WITHOUT_RECORD"])

    def test_the_army_of_day_zero_already_served_and_has_its_equipment(self):
        from military.models import Soldier
        from procurement.services import stock_of
        from ledger import services as ledger
        self.build(army={"soldiers_per_state_capital": 2, "vacancies": 1, "equipment": {"military_weapons": 9}}, militias=[{"name": "Livres", "members": 3, "stock": {"improvised_armor": 4}}],
                   grants={**CONFIG["grants"], "militia_bank": 100})
        self.assertTrue(Soldier.objects.exists())
        self.assertEqual({(self.clk.now() - s.enlisted_at) // DAY >= 30 for s in Soldier.objects.all()}, {True})
        self.assertEqual(stock_of(ledger.union_account().pk, "military_weapons"), 9)
        self.assertTrue(audit_bots()["ok"], audit_bots()["findings"])

    def test_the_configuration_is_explicit(self):
        for bad in ({}, {"established_percent": 101, "max_account_days": 360}, {"established_percent": 10, "max_account_days": 5}, {**PEOPLE, "x": 1}):
            with self.assertRaises(scenario.ScenarioError):
                scenario.validate({**CONFIG, "citizens": bad})
        self.assertNotIn("citizens", experiments.config(60, established_percent=0))
