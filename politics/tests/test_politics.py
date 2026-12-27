"""Política (design/06): calendário eleitoral, elegibilidade, apuração, sucessão, salário e deposição."""
from core import ticks
from core.models import WorldClock
from core.timeline import game_ts
from budget import authority as budget_authority
from budget.constants import Level
from companies import jobs
from companies.tests.base import CompanyTestCase
from geography.models import City, State
from ledger import services as ledger
from ledger.constants import AccountKind, Nature, ObligationStatus
from ledger.models import Obligation, RemunerationRequest
from legislation import authority as law_authority
from legislation.tests.enact import enact
from geography.models import Lot
from players import registry
from players.models import Player
from players.tests.base import T0
from travel.models import Journey, PlayerLocation
from politics import params, rules, seats, services
from politics.audit import audit_politics
from politics.constants import ElectionKind, MandateKind, Office
from politics.models import Candidacy, Election, Mandate, PoliticsImmutableError, Vote
from skills.models import PlayerSkill
from skills.services import ensure_skill_rows

DAY = 86_400


class PoliticsBase(CompanyTestCase):
    audit_politics_at_end = True

    def setUp(self):
        super().setUp()
        for provider in (budget_authority._providers, law_authority._providers):         # outros testes limpam os provedores: aqui os reais valem
            provider.pop(services.PROVIDER, None)
        services.register_providers()
        self.capital = rules.residence_city(self.player.pk)
        self.state = City.objects.get(pk=self.capital).state_id
        self.addCleanup(self._audit_politics)
        self.voters = [self.citizen(f"v{i}") for i in range(6)]

    def _audit_politics(self):
        if self.audit_politics_at_end:
            report = audit_politics()
            self.assertTrue(report.ok, report.findings)

    def enact(self, key, values):
        enact(key, values, self.player.pk)

    def citizen(self, name, charisma=10, days=200):
        p = self.new_player(name)
        Player.objects.filter(pk=p.pk).update(created_at_game=T0 - days * DAY)
        ensure_skill_rows(p)
        PlayerSkill.objects.filter(player=p, skill="charisma").update(level=charisma)
        return p

    def at(self, seconds):
        self.clk.set(T0 + seconds)
        return services.advance(T0 + seconds)

    def election(self, office, territory=0):
        return Election.objects.filter(office=office.value, territory=territory, status__in=("registration", "voting")).order_by("-id").first()

    def go_to_seat(self, player, election):
        """Põe o jogador na sede do governo do cargo: aqui não se testa a viagem."""
        PlayerLocation.objects.filter(player=player).update(lot_id=seats.seat_of(Office(election.office), election.territory))

    def run_for(self, player, election):
        self.go_to_seat(player, election)
        return services.register_candidacy(player.pk, {"election": election.pk})

    def cast(self, voter, election, candidate):
        return services.vote(voter.pk, {"election": election.pk, "candidate": candidate.pk})

    def elect_mayor(self, player):
        """Candidatura única a Prefeito da capital: posse ao fim da inscrição."""
        self.at(0)
        self.assertTrue(self.run_for(player, self.election(Office.MAYOR, self.capital)).ok)
        self.at(3 * DAY)
        return Mandate.objects.get(holder=player, ended_at__isnull=True)


class ElectionTests(PoliticsBase):
    def test_a_vacant_world_opens_one_window_per_office_and_nobody_is_appointed(self):
        self.at(0)
        expected = 2 + State.objects.count() + City.objects.count()
        self.assertEqual((Election.objects.count(), Mandate.objects.count()), (expected, 0))
        self.assertEqual(self.election(Office.DEPUTY).seats, 5)
        self.at(0)
        self.assertEqual(Election.objects.count(), expected)                                   # idempotente
        self.at(3 * DAY)                                                                       # sem candidatos: outra janela abre imediatamente
        e = self.election(Office.MAYOR, self.capital)
        self.assertEqual((e.opened_at, Mandate.objects.count()), (T0 + 3 * DAY, 0))
        self.assertIsNone(budget_authority.holder_of(Level.MUNICIPALITY, self.capital))

    def test_a_single_candidate_takes_office_when_registration_ends(self):
        m = self.elect_mayor(self.voters[0])
        self.assertEqual((m.office, m.kind, m.started_at, m.consecutive), ("mayor", "elected", T0 + 3 * DAY, 1))
        self.assertEqual(m.term_ends_at, rules.add_months(T0 + 3 * DAY, 4))
        self.assertEqual(budget_authority.holder_of(Level.MUNICIPALITY, self.capital), self.voters[0].pk)
        self.assertIn(self.voters[0].pk, law_authority.suggesters())

    def test_the_most_voted_wins_and_each_resident_votes_once(self):
        a, b, *others = self.voters
        self.at(0)
        e = self.election(Office.MAYOR, self.capital)
        for p in (a, b):
            self.assertTrue(self.run_for(p, e).ok)
        self.assertRefused(self.cast(others[0], e, a), "VOTING_CLOSED")
        self.at(3 * DAY)
        self.assertTrue(self.cast(a, e, a).ok)                                                  # pode votar em si (06.7)
        for v in others[:3]:
            self.assertTrue(self.cast(v, e, b).ok)
        self.assertRefused(self.cast(others[0], e, a), "ALREADY_VOTED")
        self.assertRefused(self.cast(others[3], e, others[0]), "CANDIDATE_NOT_FOUND")
        self.assertEqual([r["votes"] for r in services.election_view(e.pk)["candidates"]], [3, 1])
        self.at(7 * DAY)
        self.assertEqual(rules.holder(Office.MAYOR, self.capital), b.pk)
        with self.assertRaises(PoliticsImmutableError):
            Vote.objects.first().save()

    def test_only_residents_vote_for_mayor_and_the_whole_country_for_deputies(self):
        far = City.objects.exclude(pk=self.capital).first()
        self.at(0)
        e = self.election(Office.MAYOR, far.pk)
        self.assertRefused(self.run_for(self.voters[0], e), "NOT_ELIGIBLE", missing=["residence"])
        chamber = self.election(Office.DEPUTY)
        for p in self.voters[:2]:
            self.assertTrue(self.run_for(p, chamber).ok)
        self.at(3 * DAY)
        self.assertTrue(self.cast(self.voters[3], chamber, self.voters[0]).ok)
        self.at(7 * DAY)
        self.assertEqual(rules.deputies(), sorted(p.pk for p in self.voters[:2]))               # 2 candidatos para 5 cadeiras: 3 ficam vagas
        self.assertEqual(law_authority.deputies(), rules.deputies())

    def test_requirements_are_explained_and_a_player_runs_for_one_office_at_a_time(self):
        self.at(0)
        e = self.election(Office.MAYOR, self.capital)
        self.assertRefused(self.run_for(self.citizen("novo", days=89), e), "NOT_ELIGIBLE", missing=["account_days"])
        self.assertRefused(self.run_for(self.citizen("timido", charisma=9), e), "NOT_ELIGIBLE", missing=["charisma"])
        self.assertRefused(self.run_for(self.voters[0], self.election(Office.GOVERNOR, self.state)), "NOT_ELIGIBLE", missing=["experience_mayor"])
        self.assertRefused(self.run_for(self.voters[0], self.election(Office.PRESIDENT)), "NOT_ELIGIBLE", missing=["experience_governor", "diploma"])
        self.assertTrue(self.run_for(self.voters[0], e).ok)
        self.assertRefused(self.run_for(self.voters[0], self.election(Office.DEPUTY)), "ALREADY_CANDIDATE", office="mayor")
        self.at(3 * DAY)
        self.assertRefused(self.run_for(self.voters[1], e), "REGISTRATION_CLOSED")

    def test_a_tie_for_mayor_is_drawn_with_a_recorded_reproducible_seed(self):
        a, b, c, d, *_ = self.voters
        self.at(0)
        e = self.election(Office.MAYOR, self.capital)
        for p in (a, b):
            self.run_for(p, e)
        self.at(3 * DAY)
        self.cast(c, e, a)
        self.cast(d, e, b)
        self.at(7 * DAY)
        e.refresh_from_db()
        drawn = e.result["draw"]
        self.assertEqual((sorted(drawn["tied"]), len(drawn["seed"])), (sorted((a.pk, b.pk)), 64))
        self.assertEqual(rules.holder(Office.MAYOR, self.capital), drawn["order"][0])
        self.audit_politics_at_end = False
        Election.objects.filter(pk=e.pk).update(result={**e.result, "draw": {**drawn, "order": drawn["order"][::-1]}})
        self.assertIn("DRAW_NOT_REPRODUCIBLE", {f["code"] for f in audit_politics().findings})

    def test_the_last_chamber_seat_is_drawn_among_the_tied_only(self):
        self.at(0)
        e = self.election(Office.DEPUTY)
        crowd = self.voters + [self.citizen("x7")]
        for p in crowd:
            self.assertTrue(self.run_for(p, e).ok)
        self.at(3 * DAY)
        for i, voter in enumerate(crowd[:4]):
            self.cast(voter, e, crowd[i])
        self.at(7 * DAY)
        e.refresh_from_db()
        self.assertTrue({p.pk for p in crowd[:4]} <= set(rules.deputies()))
        self.assertEqual(len(rules.deputies()), 5)
        self.assertEqual(sorted(e.result["draw"]["tied"]), sorted(p.pk for p in crowd[4:]))

    def test_a_presidential_tie_goes_to_new_votings_among_the_tied_until_someone_wins(self):
        a, b, c, d, f, _ = self.voters
        rules.register_diploma_provider("test", lambda player: frozenset({"law"}))
        self.addCleanup(rules.unregister_diploma_provider, "test")
        self.at(0)
        e = self.election(Office.PRESIDENT)
        for p in (a, b, c):
            services.grant_service_credit(p.pk, Office.GOVERNOR, 1, scenario="teste")
            self.assertTrue(self.run_for(p, e).ok)
        self.at(3 * DAY)
        for voter, choice in ((d, a), (f, b)):
            self.cast(voter, e, choice)
        self.at(7 * DAY)
        second = self.election(Office.PRESIDENT)
        self.assertEqual((second.kind, second.previous_id, second.voting_ends_at), ("runoff", e.pk, T0 + 11 * DAY))
        self.assertEqual(set(second.candidacies.values_list("player_id", flat=True)), {a.pk, b.pk})
        self.assertTrue(self.cast(d, second, a).ok)
        self.at(11 * DAY)
        self.assertEqual(rules.holder(Office.PRESIDENT), a.pk)
        self.assertEqual(law_authority.president(), a.pk)

    def test_the_rules_are_those_in_force_when_the_window_opened(self):
        self.at(0)
        e = self.election(Office.MAYOR, self.capital)
        self.enact("candidate_charisma", {"level": 11})                                         # lei nova com a janela já aberta: não vale para ela (06.9)
        self.assertTrue(self.run_for(self.voters[0], e).ok)
        self.at(3 * DAY)
        chamber = self.election(Office.DEPUTY)                                                  # janela aberta depois da lei
        self.assertEqual((e.rules["charisma"], chamber.rules["charisma"]), (10, 11))
        self.assertRefused(self.run_for(self.voters[1], chamber), "NOT_ELIGIBLE", missing=["charisma"])


class MandateTests(PoliticsBase):
    def test_the_holder_stays_until_the_successor_and_a_full_term_becomes_experience(self):
        mayor = self.voters[0]
        m = self.elect_mayor(mayor)
        end = m.term_ends_at - T0
        self.at(end)
        m.refresh_from_db()
        self.assertEqual((m.credited, m.ended_at, rules.completed_terms(mayor.pk, Office.MAYOR)), (True, None, 1))
        e = self.election(Office.MAYOR, self.capital)
        self.assertEqual(e.opened_at, m.term_ends_at)
        self.at(end + 3 * DAY)                                                                 # ninguém se candidatou: ele continua
        self.assertEqual(rules.holder(Office.MAYOR, self.capital), mayor.pk)
        e = self.election(Office.MAYOR, self.capital)
        self.assertTrue(self.run_for(self.voters[1], e).ok)
        self.at(end + 6 * DAY)
        m.refresh_from_db()
        self.assertEqual((m.end_reason, rules.holder(Office.MAYOR, self.capital)), ("completed", self.voters[1].pk))

    def test_two_consecutive_terms_are_the_default_limit_and_a_break_resets_the_series(self):
        mayor = self.voters[0]
        first = self.elect_mayor(mayor)
        self.at(first.term_ends_at - T0)
        self.assertTrue(self.run_for(mayor, self.election(Office.MAYOR, self.capital)).ok)
        self.at(first.term_ends_at - T0 + 3 * DAY)
        second = Mandate.objects.get(holder=mayor, ended_at__isnull=True)
        self.assertEqual(second.consecutive, 2)
        self.at(second.term_ends_at - T0)
        e = self.election(Office.MAYOR, self.capital)
        self.assertRefused(self.run_for(mayor, e), "NOT_ELIGIBLE", missing=["consecutive_terms"])
        self.assertTrue(self.run_for(self.voters[1], e).ok)
        self.at(second.term_ends_at - T0 + 3 * DAY)
        self.assertEqual(rules.consecutive_if_starting(mayor.pk, Office.MAYOR, self.capital), 1)

    def test_a_substitute_serves_only_the_rest_and_then_an_extraordinary_election_follows(self):
        mayor, heir, third = self.voters[:3]
        m = self.elect_mayor(mayor)
        self.assertRefused(services.name_substitute(mayor.pk, {"player": self.citizen("sem", charisma=0).pk}), "SUBSTITUTE_NOT_ELIGIBLE", missing=["charisma"])
        self.assertTrue(services.name_substitute(mayor.pk, {"player": third.pk}).ok)
        self.assertTrue(services.name_substitute(mayor.pk, {"player": heir.pk}).ok)               # troca, com histórico
        self.assertEqual(m.nominations.count(), 2)
        self.clk.set(T0 + 10 * DAY)
        self.assertEqual(services.resign(mayor.pk).detail["successor"], heir.pk)
        now = Mandate.objects.get(holder=heir, ended_at__isnull=True)
        self.assertEqual((now.kind, now.term_ends_at), ("succession", m.term_ends_at))
        self.clk.set(T0 + 11 * DAY)
        self.assertIsNone(services.resign(heir.pk).detail["successor"])
        self.assertIsNone(rules.holder(Office.MAYOR, self.capital))                               # vago até a posse; sem interino
        e = self.election(Office.MAYOR, self.capital)
        self.assertEqual((e.kind, e.term_ends_at), ("extraordinary", m.term_ends_at))
        self.assertTrue(self.run_for(third, e).ok)
        self.at(14 * DAY)
        last = Mandate.objects.get(holder=third, ended_at__isnull=True)
        self.assertEqual((last.kind, last.term_ends_at), ("extraordinary", m.term_ends_at))
        self.assertEqual([rules.completed_terms(p.pk, Office.MAYOR) for p in (mayor, heir, third)], [0, 0, 0])
        self.at(m.term_ends_at - T0)
        self.assertEqual(rules.completed_terms(third.pk, Office.MAYOR), 0)                        # mandato parcial não dá experiência

    def test_taking_another_office_vacates_the_previous_and_ends_the_job(self):
        mayor = self.voters[0]
        firm = self.found(self.player, "industrial", "Fábrica", 0)
        self._hiring_patch.start()
        position = jobs.open_position(self.player.pk, firm, "worker", 1_000, {}).detail["position"]
        application = jobs.apply_to_position(mayor.pk, position).detail["application"]
        self.assertTrue(jobs.approve_application(self.player.pk, application).ok)
        self.elect_mayor(mayor)
        self.assertIsNone(jobs.current_job(mayor.pk))
        position = jobs.open_position(self.player.pk, firm, "worker", 1_000, {}).detail["position"]
        application = jobs.apply_to_position(mayor.pk, position).detail["application"]
        self.assertRefused(jobs.approve_application(self.player.pk, application), "HOLDS_POLITICAL_OFFICE")
        self._hiring_patch.stop()
        chamber = self.election(Office.DEPUTY)
        self.assertTrue(self.run_for(mayor, chamber).ok)
        self.at(6 * DAY)
        self.assertEqual((rules.mandate_of(mayor.pk).office, rules.holder(Office.MAYOR, self.capital)), ("deputy", None))
        self.assertEqual(self.election(Office.MAYOR, self.capital).kind, ElectionKind.EXTRAORDINARY.value)

    def test_a_deposition_gives_a_full_term_without_experience_and_dissolves_the_chamber(self):
        old, leader, governor = self.voters[:3]
        services.seed_mandate(old.pk, Office.PRESIDENT, 0, scenario="teste")
        services.name_substitute(old.pk, {"player": self.voters[4].pk})
        services.seed_mandate(governor.pk, Office.GOVERNOR, self.state, scenario="teste")
        for i, p in enumerate((self.voters[3], self.voters[5]), start=1):
            services.seed_mandate(p.pk, Office.DEPUTY, 0, seat=i, scenario="teste")
        self.at(5 * DAY)
        m = services.depose_president(leader.pk, "acao-1", self.clk.now())
        self.assertEqual((rules.holder(Office.PRESIDENT), m.kind, m.consecutive, m.term_ends_at), (leader.pk, "deposition", 1, rules.add_months(self.clk.now(), 6)))
        self.assertEqual((rules.deputies(), law_authority.chamber_constituted(), rules.holder(Office.GOVERNOR, self.state)), ([], False, governor.pk))
        self.assertEqual(self.election(Office.DEPUTY).opened_at, self.clk.now())
        self.at(m.term_ends_at - T0)
        self.assertEqual(rules.completed_terms(leader.pk, Office.PRESIDENT), 0)

    def test_a_scenario_government_must_name_its_scenario_and_respects_one_office_per_player(self):
        a, b = self.voters[:2]
        self.assertRefused(services.seed_mandate(a.pk, Office.MAYOR, self.capital, scenario=""), "SCENARIO_REQUIRED")
        self.assertRefused(services.seed_mandate(a.pk, Office.MAYOR, 10 ** 9, scenario="s"), "TERRITORY_NOT_FOUND")
        self.assertTrue(services.seed_mandate(a.pk, Office.MAYOR, self.capital, scenario="s").ok)
        self.assertRefused(services.seed_mandate(a.pk, Office.GOVERNOR, self.state, scenario="s"), "ALREADY_IN_OFFICE")
        self.assertRefused(services.seed_mandate(b.pk, Office.MAYOR, self.capital, scenario="s"), "SEAT_TAKEN")


class SalaryTests(PoliticsBase):
    def midnight(self, n):
        self.clk.set(game_ts(2026, 10, 5 + n))
        ticks.advance_world()

    def test_each_office_is_paid_daily_by_its_government_and_without_cash_it_becomes_a_debt(self):
        president, mayor = self.voters[:2]
        services.seed_mandate(president.pk, Office.PRESIDENT, 0, scenario="teste")
        services.seed_mandate(mayor.pk, Office.MAYOR, self.capital, scenario="teste")
        self.fund_union(1_000_000)
        before = self.money(president)
        self.midnight(1)
        self.assertEqual(self.money(president) - before, 47_500)                                  # 10 × R$ 50 menos 5% de imposto de renda
        debt = Obligation.objects.get(status=ObligationStatus.OPEN.value)
        self.assertEqual((debt.amount_due, debt.nature, debt.debtor.kind), (35_000, Nature.POLITICAL_SALARY.value, AccountKind.MUNICIPALITY.value))
        self.assertEqual(RemunerationRequest.objects.filter(nature=Nature.POLITICAL_SALARY.value).count(), 2)
        services.pay_salaries(game_ts(2026, 10, 6))
        self.assertEqual(RemunerationRequest.objects.filter(nature=Nature.POLITICAL_SALARY.value).count(), 2)          # idempotente
        self.assertEqual(services.political_due(president.pk, debt.competence_day), 50_000)

    def fund_union(self, cents):
        from ledger.tests.base import fund_account
        fund_account(ledger.union_account(), cents)

    def test_the_law_in_force_changes_the_salary(self):
        self.assertEqual([rules.salary_of(o) for o in (Office.PRESIDENT, Office.GOVERNOR, Office.MAYOR, Office.DEPUTY)], [50_000, 40_000, 35_000, 35_000])
        self.enact("salary_multiplier_mayor", {"multiplier": "2.5"})
        self.enact("minimum_wage", {"cents": 5_000})
        self.assertEqual(rules.salary_of(Office.MAYOR), 12_500)


class RegistryTests(PoliticsBase):
    def test_humans_and_bots_use_the_shared_registry(self):
        self.at(0)
        e = self.election(Office.MAYOR, self.capital)
        a = self.voters[0]
        seat = seats.seat_of(Office(e.office), e.territory)
        PlayerLocation.objects.filter(player=a).update(lot_id=Lot.objects.exclude(pk=seat).order_by("pk").values_list("pk", flat=True).first())
        res = registry.execute_action(a.pk, "register_candidacy", {"election": e.pk})
        self.assertEqual((res.code, res.detail["seat"], res.detail["traveling"]), ("NOT_AT_GOVERNMENT_SEAT", seat, False))       # D-15: só na sede
        self.assertTrue(registry.execute_action(a.pk, "travel", seat).ok)
        self.assertTrue(registry.execute_action(a.pk, "register_candidacy", {"election": e.pk}).detail["traveling"])
        self.go_to_seat(a, e)
        Journey.objects.filter(player=a).update(completed=True)
        self.assertTrue(registry.execute_action(a.pk, "register_candidacy", {"election": e.pk}).ok)
        self.assertEqual(registry.execute_action(a.pk, "register_candidacy", {"election": e.pk}).code, "ALREADY_CANDIDATE")
        self.assertEqual(registry.execute_action(a.pk, "vote", {"election": e.pk, "candidate": a.pk}).code, "VOTING_CLOSED")
        self.assertEqual(registry.execute_action(a.pk, "resign_office", None).code, "NO_OFFICE")
        self.at(3 * DAY)
        self.assertTrue(registry.execute_action(a.pk, "name_substitute", {"player": self.voters[1].pk}).ok)
        self.assertTrue(registry.execute_action(a.pk, "resign_office", None).ok)
        self.assertEqual(rules.holder(Office.MAYOR, self.capital), self.voters[1].pk)
        self.assertEqual(Candidacy.objects.count(), 1)

    def test_the_world_tick_runs_the_calendar(self):
        self.clk.set(T0 + 1_200)
        ticks.advance_world()
        self.assertTrue(Election.objects.exists())
        self.assertEqual(WorldClock.load().world_processed_until, T0 + 1_200)

    def test_the_ranks_follow_the_design(self):
        gains = [params.DAILY_SKILL_GAIN[o] for o in ("deputy", "mayor", "governor", "president")]
        self.assertEqual(gains, sorted(set(gains)))                                   # 06.13: menor, intermediário, maior; sem empate
        self.assertEqual((params.INACTIVITY_WINDOW_SECONDS // DAY, params.INACTIVITY_WARNING_DAYS), (7, (3, 5)))
        self.assertEqual(MandateKind.SCENARIO.value, "scenario")
