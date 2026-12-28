"""Interface do jogador (SITEMAP): cadastro, todas as áreas, ações pelo registro e recusas explicadas."""
import json

from bots import population, scenario
from bots.tests.test_monitor import CONFIG
from catalog.loader import sync_catalog
from django.test import Client
from django.urls import reverse
from inventory import basket, services as inventory
from inventory.constants import Operation
from ledger import services as ledger
from ledger.tests.base import fund_account, install_test_role
from players import registry
from players.models import Player
from players.tests.base import PlayerTestCase
from politics.models import Candidacy
from web import fields, nav


class CoverageTests(PlayerTestCase):
    def test_every_registered_action_is_reachable_from_some_section(self):
        self.assertEqual({nav.action_of(f) for s in nav.SECTIONS for f in s.actions}, {d.id for d in registry.list_descriptors()})

    def test_every_action_with_a_target_has_a_form(self):
        for section in nav.SECTIONS:
            for form_id in section.actions:
                needs = registry.get_descriptor(nav.action_of(form_id)).target.required
                self.assertEqual(bool(fields.fields_of(form_id)), needs, form_id)


class GameTests(PlayerTestCase):
    def setUp(self):
        super().setUp()
        sync_catalog()
        self.world = population.start_run("web", target_population=30, creation_interval_real_seconds=1, global_seed=1)
        scenario.apply(self.world, CONFIG)
        self.http = Client()
        res = self.http.post(reverse("web:signup"), {"username": "ana", "password1": "polis-teste-1", "password2": "polis-teste-1"})
        self.assertRedirects(res, reverse("web:section", args=["inicio"]))
        self.ana = Player.objects.get(user__username="ana")

    def act(self, slug, form_id, **data):
        return self.http.post(reverse("web:act", args=[slug, form_id]), data, follow=True)

    def test_a_new_human_gets_the_scenario_endowment_like_any_account(self):
        self.assertEqual(ledger.balance_of(ledger.player_account(self.ana.pk).pk), CONFIG["grants"]["player"])

    def test_every_section_opens(self):
        for s in nav.SECTIONS:
            res = self.http.get(reverse("web:section", args=[s.slug]))
            self.assertEqual(res.status_code, 200, s.slug)
            self.assertContains(res, s.title)

    def test_only_what_the_player_can_do_is_offered_and_the_reason_appears_once(self):
        """Quem não governa não vê formulário de governo (nem o de outro governo), e sabe por quê."""
        from politics.models import Mandate
        page = self.http.get(reverse("web:section", args=["governo"]))
        self.assertNotIn("issue_bond", [c["id"] for c in page.context["cards"]])
        self.assertEqual([names for why, names in page.context["blocked"] if "ocupa o cargo" in why][0].count("Emitir título da dívida pública"), 1)
        mayor = Mandate.objects.filter(office="mayor", ended_at__isnull=True).first()
        self.http.force_login(Player.objects.get(pk=mayor.holder_id).user)
        cards = {c["id"]: c for c in self.http.get(reverse("web:section", args=["governo"])).context["cards"]}
        self.assertEqual([[json.loads(v) for v, _ in f["options"]] for f in cards["issue_bond"]["fields"] if f["name"] == "government"], [[{"level": "municipality", "id": mayor.territory}]])
        self.assertNotIn("set_army_vacancies", [c["id"] for c in self.http.get(reverse("web:section", args=["militar"])).context["cards"]])

    def test_a_single_choice_only_lists_what_the_registry_would_accept(self):
        """Quartel sem vaga não é oferecido; quem já está numa milícia não vê o formulário de fundar outra."""
        from military.models import Barracks
        Barracks.objects.update(vacancies=0)

        def cards():
            return {c["id"]: c for c in self.http.get(reverse("web:section", args=["militar"])).context["cards"]}
        self.assertNotIn("enlist", cards())
        Barracks.objects.update(vacancies=2)
        self.assertEqual(len(cards()["enlist"]["fields"][0]["options"]), Barracks.objects.count())
        install_test_role(self)
        fund_account(ledger.player_account(self.ana.pk), 1_000_000)
        self.assertIn("found_militia", cards())
        self.assertContains(self.act("militar", "found_militia", name="Milícia da Ana"), "feito.")
        self.assertNotIn("found_militia", cards())

    def test_the_game_needs_a_session(self):
        res = Client().get(reverse("web:section", args=["inicio"]))
        self.assertEqual(res.status_code, 302)
        self.assertIn(reverse("web:login"), res.url)

    def test_acting_goes_through_the_registry_and_a_refusal_says_why(self):
        self.assertContains(self.act("dia-a-dia", "study"), "Estudar: feito. Energia −")
        res = self.act("empresas", "found_company", type=json.dumps("retail"), name="Padaria da Ana", owner_salary_cents="0")
        self.assertContains(res, "feito.")
        self.assertContains(res, "Padaria da Ana")
        res = self.act("empresas", "fund_company", company=json.dumps(fields.my_companies(self.ana.pk)[0].pk), amount_cents="999.999.999,00")
        self.assertContains(res, "Dinheiro insuficiente (precisa de")

    def test_eating_uses_the_scalar_target(self):
        self.assertTrue(inventory.credit(self.ana.pk, "bread", 2, operation=Operation.PURCHASE, origin="test", key="k", reference_kind="test", reference_id=1).ok)
        self.act("inventario", "consume", product=json.dumps("bread"))
        self.assertEqual((inventory.quantity_of(self.ana.pk, "bread"), basket.remaining(self.ana.pk)), (2, 7))     # a cesta inicial primeiro (D-20)
        self.assertContains(self.http.get(reverse("web:section", args=["inventario"])), "7 de 8")

    def test_bad_input_never_reaches_the_game(self):
        for amount in ("abc", "10,999", ""):
            res = self.act("empresas", "fund_company", company="1", amount_cents=amount)
            self.assertContains(res, 'class="msg error"')
        self.assertEqual(self.http.post(reverse("web:act", args=["noticias", "study"])).status_code, 404)
        self.assertEqual(self.http.get(reverse("web:act", args=["dia-a-dia", "study"])).status_code, 405)

    def test_friendly_forms_build_the_target_the_action_expects(self):
        loan = fields.target_from("propose_contract:loan", {"role": '"lender"', "counterparty": '{"kind": "player", "id": 9}', "principal_cents": "100,00", "interest_pct": "5", "installments": "2",
                                                            "frequency": '"weekly"'}, self.ana.pk)
        self.assertEqual(loan["terms"], {"principal_cents": 10_000, "interest_rate": "0.05", "installments": 2})
        self.assertEqual((loan["type"], loan["proposer"]), ("loan", {"kind": "player", "id": self.ana.pk}))
        other = Player.objects.exclude(pk=self.ana.pk).first()
        res = self.act("contratos", "propose_contract:loan", role='"lender"', counterparty=json.dumps({"kind": "player", "id": other.pk}), principal_cents="100", interest_pct="5",
                       installments="2", frequency='"weekly"')
        self.assertContains(res, "Propor empréstimo: feito.")
        change, _ = fields._law_changes(self.ana.pk)[0]
        law = fields.target_from("suggest_law", {"change": json.dumps(change), "value": "7"}, self.ana.pk)
        self.assertEqual(law["params"][change["param"]], 7)
        self.assertEqual(set(law), {"law", "params"})

    def test_a_player_page_never_says_who_is_a_bot(self):
        self.assertFalse(Candidacy.objects.exists())
        for slug in ("politica", "trabalho", "militar"):
            self.assertNotContains(self.http.get(reverse("web:section", args=[slug])), "arquétipo")

    def test_names_are_escaped(self):
        self.act("empresas", "found_company", type=json.dumps("retail"), name="<script>x</script>", owner_salary_cents="0")
        self.assertNotContains(self.http.get(reverse("web:section", args=["empresas"])), "<script>x")
