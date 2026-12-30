"""Páginas de detalhe: abrem, mostram gráfico e tabela, e não vazam o que é privado."""
import re
from decimal import Decimal
from pathlib import Path

from bots import population, scenario
from bots.tests.test_monitor import CONFIG
from catalog.loader import sync_catalog
from companies import jobs, services as companies
from contracts import services as contracts
from django.conf import settings
from django.test import Client, SimpleTestCase
from django.urls import reverse
from ledger import services as ledger
from ledger.constants import Nature
from players import registry
from players.models import Player
from players.tests.base import PlayerTestCase
from core import charts
from core.breakdown import Calc
from politics.models import Mandate
from web import details, explain, journal, nav, texts


class TextTests(PlayerTestCase):
    def test_every_registered_refusal_has_a_text(self):
        missing = {c for d in registry.list_descriptors() for c in d.requirements} - set(texts.REASONS)
        self.assertEqual(missing, set())

    def test_every_nature_of_money_has_a_name(self):
        self.assertEqual({n.value for n in Nature} - set(texts.NATURES), set())

    def test_the_refusal_shows_the_numbers_that_matter(self):
        self.assertEqual(texts.reason("INSUFFICIENT_FUNDS", {"required": 150_000, "available": 1_050}), "Dinheiro insuficiente (precisa de R$ 1.500,00; há R$ 10,50).")
        self.assertEqual(texts.reason("NOT_LEADER", {"required": 1}), "Só o líder da milícia pode fazer isso.")


    def test_every_factor_of_a_formula_has_a_name(self):
        """As chaves saem do código das regras: uma conta nova sem nome aparece aqui, não na tela do jogador."""
        used, root = set(), Path(settings.BASE_DIR)
        for path in root.glob("*/*.py"):
            source = path.read_text(encoding="utf-8")
            if path.parent.name not in ("core", "simulations", "bots", "web") and "breakdown" in source:
                used |= {k for k in re.findall(r"(?:Calc|\.add|\.mul|\.floor|\.cap)\(\s*f?\"([a-z_{][a-zA-Z_:{}.]*)\"", source) if not k.startswith("{")}
        heads = {k.split(":")[0].split("{")[0].rstrip("_") for k in used} - {"base"}
        self.assertGreater(len(heads), 80)
        self.assertEqual({h for h in heads if texts.factor(h) == h.replace("_", " ")}, set())
        self.assertEqual(texts.factor("position:7:worker"), "salário do dia: Funcionário")
        self.assertEqual(texts.factor("rate_to_3_stars"), "taxa até a próxima estrela")

    def test_an_explanation_shows_each_step_and_only_the_limits_that_acted(self):
        ex = Calc("operating_revenue", 5000).add("operating_expenses", -7000, detail=Calc("due", -7000).result()).floor("no_negative", 0).cap("room_T", 10 ** 6).result()
        for source in (ex, ex.to_dict()):
            shown = explain.explained(source, explain.money)
            self.assertIn("<summary>R$ 0,00</summary>", shown)
            self.assertIn("<b>− R$ 70,00</b> gastos da operação<ul><li><b>R$ -70,00</b> valor devido</li></ul>", shown)
            self.assertIn("<b>no mínimo R$ 0,00</b> nunca menos que zero", shown)
            self.assertNotIn("teto do dia", shown)

    def test_a_law_value_has_its_unit_and_none_is_not_zero(self):
        self.assertEqual([texts.law_value(*v) for v in (("cents", 5000), ("percent", 10), ("cents", None), ("multiplier", Decimal("2.5")))], ["R$ 50,00", "10%", "sem limite", "2,5 salários mínimos"])


class ChartTests(SimpleTestCase):
    def test_a_missing_day_leaves_a_gap_and_is_not_zero(self):
        c = charts.chart("t", charts.line, [("1", 1.0), ("2", 2.0), ("3", None), ("4", 3.0), ("5", 4.0)], str)
        self.assertEqual((c["svg"].count('class="line"'), c["svg"].count("<circle"), c["rows"][2][1]), (2, 4, "—"))
        self.assertIn("Ainda não há dados", charts.chart("t", charts.bars, [("1", None)], str)["svg"])

    def test_text_is_escaped(self):
        self.assertNotIn("<b>", charts.chart("<b>", charts.bars, [("<b>", 1.0)], str)["svg"])

    def test_the_scale_covers_the_biggest_value(self):
        self.assertEqual([charts._nice(v) for v in (0, 0.3, 1, 3, 12, 60, 999)], [1.0, 0.5, 1, 5, 20, 100, 1000])


class PageBase(PlayerTestCase):
    def setUp(self):
        super().setUp()
        sync_catalog()
        self.world = population.start_run("web", target_population=30, creation_interval_real_seconds=1, global_seed=1)
        scenario.apply(self.world, CONFIG)
        self.clients_ = {}
        for name in ("ana", "beto"):
            c = Client()
            c.post(reverse("web:signup"), {"username": name, "password1": "polis-teste-1", "password2": "polis-teste-1"})
            self.clients_[name] = (c, Player.objects.get(user__username=name))
        self.ana, self.beto = (self.clients_[n][1] for n in ("ana", "beto"))
        res = companies.found_company(self.ana.pk, "retail", "Padaria da Ana", 0)
        self.assertTrue(res.ok, res)
        self.shop = res.detail["company"]

    def get(self, who, name, *args, **query):
        return self.clients_[who][0].get(reverse(f"web:{name}", args=args), query)


class PageTests(PageBase):
    def test_all_pages_open(self):
        for name, args in (("company", [self.shop]), ("product", ["bread"]), ("product", ["wheat"]), ("player", [self.beto.pk]), ("government", ["union", 0]), ("bankruptcies", []), ("statement", []), ("search", [])):
            self.assertEqual(self.get("ana", name, *args).status_code, 200, name)
        city = details.City.objects.order_by("pk").first()
        self.assertContains(self.get("ana", "government", "municipality", city.pk), city.name)
        self.assertContains(self.get("ana", "government", "state", city.state_id), "Quem governou")

    def test_the_owner_sees_how_the_company_numbers_are_formed_and_nobody_else_does(self):
        mine = self.get("ana", "company", self.shop)
        for text in ("As contas da empresa", "receitas da operação", "pessoas que a empresa administra bem"):
            self.assertContains(mine, text)
        self.assertNotContains(self.get("beto", "company", self.shop), "As contas da empresa")

    def test_no_page_shows_an_internal_code(self):
        jobs.open_position(self.ana.pk, self.shop, "salesperson", 1000)
        president = Mandate.objects.get(office="president", ended_at__isnull=True).holder
        as_president = Client()
        as_president.force_login(president.user)
        codes = r"\b[a-z]+_[a-z_]+\b|\b(?:worker|owner|salesperson|president|mayor|retail|soldier|captain|voting|daily|percent)\b"
        for client in (self.clients_["ana"][0], as_president):
            for url in [reverse("web:section", args=[s.slug]) for s in nav.SECTIONS] + [reverse("web:company", args=[self.shop]), reverse("web:government", args=["union", 0])]:
                shown = re.sub(r"<(script|style)\b.*?</\1>|<[^>]+>", " ", client.get(url).content.decode(), flags=re.S)
                self.assertEqual(re.findall(codes, shown), [], url)

    def test_what_does_not_exist_is_404(self):
        for name, args in (("company", [10 ** 9]), ("product", ["nada"]), ("player", [10 ** 9]), ("government", ["union", 1]), ("government", ["municipality", 0]), ("government", ["bairro", 1]), ("contract", [10 ** 9])):
            self.assertEqual(self.get("ana", name, *args).status_code, 404, (name, args))

    def test_only_the_owner_sees_the_money_of_the_company(self):
        mine, his = self.get("ana", "company", self.shop), self.get("beto", "company", self.shop)
        self.assertContains(mine, "só você vê")
        self.assertContains(mine, "Movimentações")
        for private in ("só você vê", "Movimentações", "caixa disponível"):
            self.assertNotContains(his, private)
        self.assertContains(his, "Padaria da Ana")

    def test_a_private_contract_does_not_exist_for_others(self):
        res = contracts.propose(self.ana.pk, {"type": "loan", "role": "lender", "proposer": {"kind": "player", "id": self.ana.pk}, "counterparty": {"kind": "player", "id": self.beto.pk}, "frequency": "daily",
                                              "terms": {"principal_cents": 1_000, "interest_rate": "0.02", "installments": 2}})
        self.assertTrue(res.ok, res)
        cid = res.detail["contract"]
        self.assertContains(self.get("beto", "contract", cid), "Empréstimo")
        self.assertContains(self.get("beto", "statement"), "1 proposta de contrato à espera")
        self.assertNotContains(self.get("ana", "statement"), "à espera")                                  # quem propôs já aceitou
        clara = Client()
        clara.post(reverse("web:signup"), {"username": "clara", "password1": "polis-teste-1", "password2": "polis-teste-1"})
        self.assertEqual(clara.get(reverse("web:contract", args=[cid])).status_code, 404)

    def test_the_statement_pages_and_the_balance_chart_ends_at_the_balance(self):
        a, b = (ledger.player_account(p.pk) for p in (self.ana, self.beto))
        for i in range(60):
            self.assertTrue(ledger.transfer(a.pk, b.pk, 100, Nature.DONATION, key=f"x{i}", reference_kind="t", reference_id=str(i)).ok)
        first = self.get("ana", "statement")
        self.assertContains(first, "Mais antigas")
        self.assertEqual(self.get("ana", "statement", pagina=2).content.decode().count("− R$"), 11)          # 10 doações e a fundação da empresa
        self.clk.advance(days=1)
        chart = details._cash_chart(a.pk)
        self.assertEqual(chart["rows"][-1][1], details.reais(ledger.balance_of(a.pk)))
        self.assertEqual(chart["rows"][-1][1], chart["rows"][-2][1])                                          # nada se moveu hoje

    def test_the_search_finds_public_things_and_survives_odd_text(self):
        res = self.get("ana", "search", q="padaria")
        self.assertContains(res, reverse("web:company", args=[self.shop]))
        self.assertContains(self.get("ana", "search", q="<script>alert(1)</script>"), "&lt;script&gt;")
        self.assertContains(self.get("ana", "search", q="a"), "duas letras")

    def test_every_link_of_every_section_opens(self):
        seen = set()
        for section in ("empresas", "mercado", "governo", "personagem", "contratos"):
            html = self.clients_["ana"][0].get(reverse("web:section", args=[section])).content.decode()
            seen |= {u for u in re.findall(r'<li><a href="([^"]+)">', html) if "/jogo/" not in u}
        self.assertGreater(len(seen), 5)
        for url in sorted(seen):
            self.assertEqual(self.clients_["ana"][0].get(url).status_code, 200, url)


class JourneyTests(PageBase):
    """Quem começa sabe o que fazer; quem volta sabe o que aconteceu (mandato de 2026-12-27, seção 7)."""

    def test_the_first_steps_follow_what_the_player_already_did(self):
        page = self.get("beto", "section", "inicio")
        self.assertContains(page, "Primeiros passos")
        steps = {str(s["passo"]): s["feito"] for s in journal.first_steps(self.ana.pk)}
        self.assertEqual([v for k, v in steps.items() if "empresa" in k], ["sim"])                                    # a Ana já tem uma
        Player.objects.update(created_at_game=self.clk.now() - 30 * 86_400)
        self.assertNotContains(self.get("beto", "section", "inicio"), "Primeiros passos")

    def test_the_notices_count_only_what_is_new(self):
        position = jobs.open_position(self.ana.pk, self.shop, "salesperson", 1000).detail["position"]
        self.assertTrue(jobs.apply_to_position(self.beto.pk, position).ok)
        self.assertContains(self.get("ana", "section", "inicio"), "Avisos <b>(1)</b>")
        self.assertContains(self.get("ana", "notices"), "se candidatou a Vendedor em Padaria da Ana")
        self.assertNotContains(self.get("ana", "section", "inicio"), "Avisos <b>")
        self.assertContains(self.get("beto", "notices"), "Nada de novo")

    def test_forms_ask_for_numbers_not_for_code(self):
        from web import fields
        self.assertEqual({f.kind for fs in fields.FIELDS.values() for f in fs} - {"choice", "money", "int", "text", "bool", "day", "long"}, set())
        self.assertEqual(fields.target_from("open_position", {"company": "1", "kind": '"worker"', "salary_cents": "10", "needs_physical": "12"}, 1),
                         {"company": 1, "kind": "worker", "salary_cents": 1000, "requirements": {"physical": 12}})
        self.assertEqual(fields.target_from("set_budget_plan", {"city": "1", "area_health": "50,00"}, 1), {"city": 1, "lines": {"health": 5000}})
        self.assertIn(" a R$ ", fields._priced(fields.Product.objects.get(key="bread")))
