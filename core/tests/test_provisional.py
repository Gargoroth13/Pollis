"""Nenhum valor provisório fica escondido no próprio sistema."""
from io import StringIO

from core import provisional
from django.core.management import call_command
from django.test import TestCase


class ProvisionalTests(TestCase):
    def test_every_system_is_collected_and_no_parameter_repeats(self):
        self.assertLessEqual({"military.params", "schools.params", "market.params", "bots.citizens", "catalog.audit", "hospital.params"}, set(provisional.sources()))
        keys = [(r.scope, r.parameter) for r in provisional.collect()]
        self.assertEqual(len(keys), len(set(keys)))

    def test_the_command_filters_by_system(self):
        out = StringIO()
        call_command("provisional_values", "military", stdout=out)
        self.assertIn("militia_founding_cost_cents", out.getvalue())
        self.assertNotIn("schools", out.getvalue().split("(")[0])
