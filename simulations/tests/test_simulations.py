"""As propostas são reproduzíveis, respeitam o que o design já fixou e não vazam para o jogo."""
import re
from dataclasses import replace
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from simulations import bonds, materials, military, politics


class SimulationTests(SimpleTestCase):
    def test_no_app_of_the_game_uses_the_proposals(self):
        root = Path(settings.BASE_DIR)
        users = [str(p.relative_to(root)) for p in root.rglob("*.py") if p.relative_to(root).parts[0] not in ("simulations", "venv", ".venv", "node_modules")
                 and re.search(r"^\s*(from|import) simulations", p.read_text(encoding="utf-8"), re.M)]
        self.assertEqual(users, [])

    def test_same_seed_same_result(self):
        case = military.SCENARIOS["equilibrio"]
        self.assertEqual(military.trials(**case, n=300), military.trials(**case, n=300))
        self.assertEqual(politics.removed(0.7, 0.6, window=7, min_days=2, n=300), politics.removed(0.7, 0.6, window=7, min_days=2, n=300))
        self.assertEqual(bonds.default_rate(0.2, 0.05, 30, n=300), bonds.default_rate(0.2, 0.05, 30, n=300))

    def test_combat_keeps_the_principles_of_the_design(self):
        army = military.Side(50, **military.SOLDIER)
        win = lambda ratio: military.trials(replace(army, people=int(50 * ratio)), army, revenue_cents=military.CITY, n=2_000)["militia_win"]
        self.assertTrue(0 < win(1) < win(1.5) < win(2))                                  # 19.24: a força pesa e não decide sozinha
        self.assertEqual(win(0.5), 0)
        one = military.power(military.Side(1, physical=10 ** 9), 1, military.PARAMS)
        self.assertLessEqual(one, 2 * military.power(military.Side(1, physical=100), 1, military.PARAMS))       # 19.20: nenhum veterano distorce a força
        self.assertEqual((military.qol_factor(0.5), military.qol_factor(1.3)), (1.5, 1.0))                      # 19.42

    def test_the_materials_table_has_no_cycle_and_the_alternatives_do(self):
        self.assertEqual(materials.report(materials.TABLE)["circular"], [])
        self.assertTrue(materials.report(materials.UNIFORM)["circular"] and materials.report(materials.STRUCTURAL_FROM_2)["circular"])
        for efficiency in (1, 0.7, 0.33):
            self.assertEqual(sum(materials.consumption_schedule(20, 200, efficiency)), 20)
