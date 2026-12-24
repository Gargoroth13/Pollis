"""Páginas de detalhe: abrem, mostram gráfico e tabela, e não vazam o que é privado."""
import re

from bots import population, scenario
from bots.tests.test_monitor import CONFIG
from catalog.loader import sync_catalog
from companies import services as companies
from contracts import services as contracts
from django.test import Client, SimpleTestCase
from django.urls import reverse
from ledger import services as ledger
from ledger.constants import Nature
from players import registry
from players.models import Player
from players.tests.base import PlayerTestCase
from core import charts
from web import details, texts


class TextTests(PlayerTestCase):
    def test_every_registered_refusal_has_a_text(self):
        missing = {c for d in registry.list_descriptors() for c in d.requirements} - set(texts.REASONS)
        self.assertEqual(missing, set())

    def test_every_nature_of_money_has_a_name(self):
        self.assertEqual({n.value for n in Nature} - set(texts.NATURES), set())

    def test_the_refusal_shows_the_numbers_that_matter(self):
        self.assertEqual(texts.reason("INSUFFICIENT_FUNDS", {"required": 150_000, "available": 1_050}), "Dinheiro insuficiente (precisa de R$ 1.500,00; há R$ 10,50).")
        self.assertEqual(texts.reason("NOT_LEADER", {"required": 1}), "Só o líder da milícia pode fazer isso.")


class ChartTests(SimpleTestCase):
    def test_a_missing_day_leaves_a_gap_and_is_not_zero(self):
        c = charts.chart("t", charts.line, [("1", 1.0), ("2", 2.0), ("3", None), ("4", 3.0), ("5", 4.0)], str)
        self.assertEqual((c["svg"].count('class="line"'), c["svg"].count("<circle"), c["rows"][2][1]), (2, 4, "—"))
        self.assertIn("Ainda não há dados", charts.chart("t", charts.bars, [("1", None)], str)["svg"])

    def test_text_is_escaped(self):
        self.assertNotIn("<b>", charts.chart("<b>", charts.bars, [("<b>", 1.0)], str)["svg"])

    def test_the_scale_covers_the_biggest_value(self):
        self.assertEqual([charts._nice(v) for v in (0, 0.3, 1, 3, 12, 60, 999)], [1.0, 0.5, 1, 5, 20, 100, 1000])


class PageTests(PlayerTestCase):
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

    def test_all_pages_open(self):
        for name, args in (("company", [self.shop]), ("product", ["bread"]), ("product", ["wheat"]), ("player", [self.beto.pk]), ("government", ["union", 0]), ("bankruptcies", []), ("statement", []), ("search", [])):
            self.assertEqual(self.get("ana", name, *args).status_code, 200, name)
        city = details.City.objects.order_by("pk").first()
        self.assertContains(self.get("ana", "government", "municipality", city.pk), city.name)
        self.assertContains(self.get("ana", "government", "state", city.state_id), "Quem governou")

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
