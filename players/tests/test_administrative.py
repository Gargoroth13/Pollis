"""Trabalho do político (06 §06.12): a ação administrativa relevante custa Energia, só quando dá certo, e a falta de Energia aparece antes."""
from decimal import Decimal

from budget import authority
from budget.constants import Level
from core import experimental
from players import administrative, registry
from players.balance import get_balance
from players.models import Player
from players.tests.base import PlayerTestCase
from schools import services as schools, staff
from schools.models import School


class AdministrativeEnergyTests(PlayerTestCase):
    def setUp(self):
        super().setUp()
        ctx = experimental.experiment({staff.BUDGET_PARAM: {"model": "daily_allowance"}})              # P-10: o modelo de orçamento da escola só existe em ensaio
        ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.school = schools.current_enrollment(self.player.pk).school
        before = dict(authority._providers)
        authority.clear_office_providers()
        self.addCleanup(authority._providers.update, before)
        self.addCleanup(authority.clear_office_providers)
        authority.register_office_provider("t", lambda level, t: self.player.pk if level is Level.MUNICIPALITY else None)
        self.target = {"school": self.school.pk, "daily_cents": 1_000}

    def energy(self):
        return Player.objects.get(pk=self.player.pk).energy

    def test_the_action_costs_energy_once_and_a_refusal_costs_nothing(self):
        before = self.energy()
        res = registry.execute_action(self.player.pk, "set_school_allowance", self.target)
        self.assertTrue(res.ok, res)
        self.assertEqual(before - self.energy(), get_balance().energy_cost_administrative)
        after = self.energy()
        self.assertEqual(registry.execute_action(self.player.pk, "set_school_allowance", {"school": 10 ** 9, "daily_cents": 1}).code, "SCHOOL_NOT_FOUND")
        self.assertEqual(self.energy(), after)

    def test_without_energy_nothing_happens_and_the_interface_knows(self):
        Player.objects.filter(pk=self.player.pk).update(energy=Decimal(4))
        self.assertEqual(registry.execute_action(self.player.pk, "set_school_allowance", self.target).code, "INSUFFICIENT_ENERGY")
        self.assertIsNone(School.objects.get(pk=self.school.pk).daily_allowance_cents)
        self.assertEqual(registry.accepted_targets(self.player.pk, "set_school_allowance", [self.target]), [])

    def test_every_listed_action_exists_and_announces_the_cost(self):
        known = {d.id: d for d in registry.list_descriptors()}
        self.assertLessEqual(administrative.ACTIONS, set(known))
        for action in administrative.ACTIONS:
            self.assertIn("energy", known[action].cost, action)
            self.assertIn("INSUFFICIENT_ENERGY", known[action].requirements, action)
