"""O painel econômico da equipe (GD 2026-12-30, seção 14)."""
import json
import tempfile
from pathlib import Path

from accounts.models import Usuario
from bots import panel
from bots.tests.test_assessment import shot
from django.test import TestCase, override_settings
from django.urls import reverse


def report(days=3):
    series = [{**shot(i, median=1_000 * (i + 1)), "window_days": 1.0, "money_by_kind": {"player": 100 * i, "union": 5}, "flows": [["union", "players", "wage", "", 100, 1]] if i else [], "companies": {"states": {"regular": 2}}} for i in range(days + 1)]
    return {"parameters": {"bots": 100, "days": days, "seed": 1, "learning": True}, "series": series, "errors": 0, "audits": {}, "shocks": []}


class PanelTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for name in ("a", "b"):
            (Path(self.tmp.name) / f"{name}.json").write_text(json.dumps(report()), encoding="utf-8")
        (Path(self.tmp.name).parent / "fora.json").write_text("{}", encoding="utf-8")
        on = override_settings(POLIS_REHEARSALS_DIR=self.tmp.name)
        on.enable()
        self.addCleanup(on.disable)

    def test_only_staff_and_only_listed_files(self):
        self.assertEqual(self.client.get(reverse("bots:rehearsals")).status_code, 302)
        self.assertEqual(panel.names(), ["a", "b"])
        for bad in ("../fora", "fora", "/etc/passwd", "a.json"):
            self.assertIsNone(panel.load(bad))

    def test_series_compare_and_missing_measures_stay_empty(self):
        rows = panel.rows(panel.load("a"))
        self.assertEqual([r["day"] for r in rows], [1, 2, 3])
        self.assertEqual((rows[-1]["players_money"], rows[-1]["median_wealth"], rows[-1]["work_income"]), (3.0, 40.0, 1.0))
        self.assertIsNone(rows[-1]["bread_paid"])
        text = panel.to_csv({n: panel.load(n) for n in "ab"})
        self.assertEqual(len(text.strip().split("\n")), 7)

    def test_the_page_draws_both(self):
        self.client.force_login(Usuario.objects.create(username="equipe", is_staff=True))
        url = reverse("bots:rehearsals")
        page = self.client.get(url, {"n": ["a", "b", "x"]})
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'class="line s1"')
        self.assertNotContains(page, 'class="line s2"')
        self.assertContains(self.client.get(url), "Escolher ensaios")
        self.assertEqual(self.client.get(url, {"n": "a", "format": "csv"})["Content-Type"], "text/csv; charset=utf-8")
        self.assertEqual(set(self.client.get(url, {"n": "a", "format": "json"}).json()), {"a"})
