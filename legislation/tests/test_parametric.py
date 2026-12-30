"""Leis paramétricas reais (design/11): catálogo, coerência do grupo salarial e efeito nos sistemas que as aplicam."""
from decimal import Decimal

from budget import params as budget
from budget.constants import Area
from companies import legal, payroll, services
from companies.constants import PositionKind
from companies.tests.base import CompanyTestCase
from django.test import SimpleTestCase
from geography.models import Lot
from legislation import catalog, parametric
from legislation.catalog import LawContext
from properties import services as properties
from properties.constants import OwnerKind
from properties.models import LotTitle

from .enact import enact


class CatalogTests(SimpleTestCase):
    def setUp(self):
        saved = dict(catalog._catalog), dict(catalog._floors), dict(catalog._families)
        self.addCleanup(lambda: (catalog.clear_catalog(), catalog._catalog.update(saved[0]), catalog._floors.update(saved[1]), catalog._families.update(saved[2])))
        catalog.clear_catalog()
        parametric.register()

    def test_every_law_has_the_limits_and_the_default_of_the_design(self):
        table = {(s.key, p.name): (str(p.minimum), str(p.maximum), str(p.default)) for s in catalog.all_laws() for p in s.params}
        expected = {("sales_tax", "percent"): ("0", "50", "5"), ("income_tax", "percent"): ("0", "50", "5"), ("minimum_wage", "cents"): ("0", "100000", "5000"),
                    ("antitrust", "max_companies"): ("1", "100", "1"), ("deficit_ceiling", "percent"): ("0", "50", "10"),
                    ("debt_limit", "percent"): ("0", "30", "20"), ("bond_interest", "percent"): ("0", "10", "5"), ("bond_term", "days"): ("7", "90", "60"),
                    ("budget_floor_education", "percent"): ("5", "30", "10"), ("budget_floor_health", "percent"): ("1", "30", "10"),
                    ("budget_floor_infrastructure", "percent"): ("1", "30", "10"), ("salary_multiplier_president", "multiplier"): ("1", "50", "10"),
                    ("salary_multiplier_governor", "multiplier"): ("1", "40", "8"), ("salary_multiplier_mayor", "multiplier"): ("1", "35", "7"),
                    ("salary_multiplier_deputy", "multiplier"): ("1", "35", "7"), ("property_cap_player", "max_properties"): ("1", "50", "10"),
                    ("property_cap_company", "max_properties"): ("1", "50", "10"), ("candidate_account_days", "days"): ("30", "300", "90"),
                    ("candidate_charisma", "level"): ("0", "100", "10"), ("governor_experience", "terms"): ("1", "10", "1"),
                    ("president_experience", "terms"): ("1", "10", "1"), ("max_consecutive_terms", "terms"): ("1", "10", "2"),
                    ("term_months_mayor", "months"): ("2", "8", "4"), ("term_months_governor", "months"): ("2", "8", "6"),
                    ("term_months_president", "months"): ("2", "8", "6"), ("term_months_deputy", "months"): ("2", "8", "6")}
        expected[("property_tax", "percent")], expected[("rent_control", "percent")] = ("0", "50", "1"), ("0", "30", "10")                              # 11 §11.3
        expected[("course_price", "floor_cents")], expected[("course_price", "ceiling_cents")] = ("0", "100000", "0"), ("100000", "2000000", "500000")
        for name, high in (("food", "80"), ("material", "100"), ("equipment", "100"), ("durable", "150"), ("military", "100")):
            expected[(f"price_margin_category:{name}", "lower_percent")] = ("10", "90", "50")
            expected[(f"price_margin_category:{name}", "upper_percent")] = ("10", "300", high)
        for name in ("food", "material", "equipment", "durable"):
            expected[(f"sector_subsidy:{name}", "percent")] = ("0", "75", "0")                     # 11 §11.1
        for key, limits in expected.items():
            low, high, default = table.pop(key)
            self.assertEqual((low, high, str(int(Decimal(default)))), limits, key)
        self.assertEqual(set(table), {("wage_ceiling", "cents"), ("private_tuition_cap", "cents")})
        self.assertIsNone(catalog.get("wage_ceiling").defaults()["cents"])                       # "sem teto": None, nunca 0
        self.assertEqual(catalog.floor_of("budget_floor_education", "percent"), 5)
        self.assertFalse(set(parametric.PENDING) & {s.key for s in catalog.all_laws()})            # leis de sistemas que ainda não existem não entram

    def test_the_wage_group_is_coupled_and_its_values_must_agree(self):
        group = {"minimum_wage", "wage_ceiling"} | set(parametric.MULTIPLIER_LAW.values())
        self.assertEqual({s.key for s in catalog.all_laws() if s.group == "wages"}, group)
        values = {"minimum_wage": {"cents": 5_000}, "wage_ceiling": {"cents": 50_000}, **{k: {"multiplier": "7"} for k in parametric.MULTIPLIER_LAW.values()}}
        ctx = LawContext(value_of=lambda key, param: values[key][param])
        ok = lambda key, params: all(c["ok"] for v in catalog.get(key).validators for c in v(params, ctx))          # noqa: E731
        self.assertTrue(ok("wage_ceiling", {"cents": 35_000}))
        self.assertFalse(ok("wage_ceiling", {"cents": 34_999}))                                    # abaixo do maior salário político (7 × R$ 50)
        self.assertTrue(ok("wage_ceiling", {"cents": None}))
        self.assertFalse(ok("minimum_wage", {"cents": 8_000}))                                     # 7 × R$ 80 passa do teto vigente
        self.assertFalse(ok("salary_multiplier_president", {"multiplier": "10.5"}))
        self.assertTrue(ok("salary_multiplier_president", {"multiplier": "10"}))


class EffectTests(CompanyTestCase):
    antitrust_enforced = True

    def enact(self, key, params):
        return enact(key, params, self.player.pk)

    def test_wages_and_taxes_follow_the_law_in_force_and_the_default_without_it(self):
        self.assertEqual((legal.income_tax_rate(), legal.sales_tax_rate(), legal.minimum_wage(), legal.wage_ceiling()),
                         (Decimal("0.05"), Decimal("0.05"), 5_000, None))
        for key, params in (("income_tax", {"percent": "12.5"}), ("sales_tax", {"percent": "0"}), ("minimum_wage", {"cents": 8_000}), ("wage_ceiling", {"cents": 90_000})):
            self.enact(key, params)
        self.assertEqual((legal.income_tax_rate(), legal.sales_tax_rate(), legal.minimum_wage(), legal.wage_ceiling()),
                         (Decimal("0.125"), Decimal("0"), 8_000, 90_000))
        w, _, t = payroll.caps_for(self.player.pk, PositionKind.WORKER)
        self.assertEqual((w, t), (8_000, 90_000))
        self.enact("wage_ceiling", {"cents": None})
        self.assertIsNone(legal.wage_ceiling())

    def test_antitrust_limits_companies_of_the_same_type_per_owner(self):
        self.found(self.player, "retail", "Uma", 0)
        self.assertRefused(services.found_company(self.player.pk, "retail", "Duas", 0), "ANTITRUST_LIMIT", limit=1, have=1)
        self.found(self.player, "services", "Outro tipo", 0)
        self.found(self.other, "retail", "Outro dono", 0)
        self.enact("antitrust", {"max_companies": 2})
        self.found(self.player, "retail", "Duas", 0)

    def test_budget_floors_and_the_deficit_ceiling_follow_the_law(self):
        self.assertEqual((budget.floor_pct(Area.HEALTH), budget.deficit_ceiling_pct()), (10, 10))
        self.enact("budget_floor_health", {"percent": "22"})
        self.enact("deficit_ceiling", {"percent": "0"})
        self.assertEqual((budget.floor_pct(Area.HEALTH), budget.floor_pct(Area.EDUCATION), budget.deficit_ceiling_pct()), (22, 10, 0))

    def test_the_ownership_cap_is_separate_for_players_and_companies(self):
        lots = list(Lot.objects.order_by("pk")[:3])
        for lot in lots[:2]:
            LotTitle.objects.create(lot=lot, owner_kind="player", owner_id=self.player.pk, since=0)
        self.assertIsNone(properties.ownership_cap_refusal(OwnerKind.PLAYER, self.player.pk, lots[2]))
        self.enact("property_cap_player", {"max_properties": 2})
        self.assertRefused(properties.ownership_cap_refusal(OwnerKind.PLAYER, self.player.pk, lots[2]), "OWNERSHIP_CAP_REACHED", limit=2, have=2)
        self.assertIsNone(properties.ownership_cap_refusal(OwnerKind.COMPANY, self.player.pk, lots[2]))
