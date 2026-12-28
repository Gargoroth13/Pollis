"""Governo provisório, inatividade e progressão de quem governa (mandato do GD de 2026-12-27, 5.2 a 5.6)."""
from decimal import Decimal

from budget import authority, plans
from budget.constants import Level
from core import ticks
from core.models import WorldClock
from geography.models import City, State
from ledger.tests.base import fund_account
from budget.govs import account_of
from players import registry
from players.models import Player
from politics import activity, params, provisional, rules, services
from politics.audit import audit_politics
from politics.constants import EndReason, MandateKind, Office
from politics.models import Election, Mandate, MandateSkillGain, MandateWarning, PoliticalAct, ProvisionalPresidency
from skills.models import PlayerSkill

from .test_politics import PoliticsBase

DAY = 86_400


class ContinuityBase(PoliticsBase):
    def setUp(self):
        super().setUp()
        WorldClock.load()
        WorldClock.objects.update(world_processed_until=self.clk.now())
        self.state = State.objects.order_by("pk").first()
        self.town = City.objects.filter(state=self.state).order_by("pk").first()
        self.people = [self.new_player(f"cidadao{i}") for i in range(6)]

    def seat(self, player, office, territory=0, seat=0):
        res = services.seed_mandate(player.pk, office, territory, scenario="teste", seat=seat)
        self.assertTrue(res.ok, res)
        return Mandate.objects.get(holder=player, ended_at=None)

    def do(self, who, action, **target):
        return registry.execute_action(who.pk, action, target or None)

    def days(self, n=1, keep_alive=()):
        for _ in range(n):
            self.clk.advance(days=1)
            ticks.advance_world()
            Player.objects.filter(pk__in=[p.pk for p in keep_alive]).update(nutrition=100, health=100, energy=100, hospitalized_until=None, health_critical=False, processed_until=self.clk.now())
            for p in keep_alive:
                self.assertTrue(self.do(p, "work").ok or self.do(p, "study").ok)


class ProvisionalTests(ContinuityBase):
    def test_the_governor_answers_for_the_essential_of_a_vacant_city_and_only_for_it(self):
        governor, president = self.people[0], self.people[1]
        self.seat(president, Office.PRESIDENT)
        self.assertEqual(authority.provisional_of(Level.MUNICIPALITY, self.town.pk), president.pk)               # sem Governador, o Presidente
        self.seat(governor, Office.GOVERNOR, self.state.pk)
        self.assertEqual(authority.provisional_of(Level.MUNICIPALITY, self.town.pk), governor.pk)
        self.assertIsNone(authority.authority_refusal(governor.pk, Level.MUNICIPALITY, self.town.pk, essential=True))
        self.assertEqual(authority.authority_refusal(governor.pk, Level.MUNICIPALITY, self.town.pk).code, "PROVISIONAL_POWERS_LIMITED")
        self.assertEqual(self.do(governor, "set_hospital_policy", city=self.town.pk, copay_percent=10, reserve_days=1).code, "PROVISIONAL_POWERS_LIMITED")
        self.assertEqual(self.do(governor, "buy_hospital_food", city=self.town.pk, offer=1, quantity=1).code, "OFFER_NOT_OPEN")              # passou da porta de autoridade
        self.seat(self.people[2], Office.MAYOR, self.town.pk)
        self.assertEqual(authority.authority_refusal(governor.pk, Level.MUNICIPALITY, self.town.pk, essential=True).code, "NOT_OFFICE_HOLDER")

    def test_the_last_budget_stays_in_force_while_the_office_is_vacant(self):
        mayor = self.people[0]
        self.seat(mayor, Office.MAYOR, self.town.pk)
        fund_account(account_of(Level.MUNICIPALITY, self.town.pk), 100_000)
        lines = {"education": 40_000, "health": 30_000, "infrastructure": 10_000}
        self.assertTrue(self.do(mayor, "set_budget_plan", city=self.town.pk, lines=lines).ok)
        res = self.do(mayor, "confirm_budget_plan", city=self.town.pk)
        self.assertTrue(res.ok, res)
        from budget.constants import Area
        self.clk.advance(days=30)
        self.assertIsNone(plans.area_headroom(self.town.pk, Area.HEALTH))                                       # com Prefeito: ele que confirme outro
        Mandate.objects.filter(holder=mayor).update(ended_at=self.clk.now(), end_reason=EndReason.RESIGNED.value)
        self.assertEqual(plans.area_headroom(self.town.pk, Area.HEALTH), 30_000)

    def test_the_chamber_picks_one_of_its_own_and_the_president_ends_it(self):
        president, deputies = self.people[0], self.people[1:4]
        self.seat(president, Office.PRESIDENT)
        for i, d in enumerate(deputies, 1):
            self.seat(d, Office.DEPUTY, seat=i)
        self.assertEqual(self.do(deputies[0], "choose_provisional_president", deputy=deputies[1].pk).code, "NO_PROVISIONAL_CHOICE")
        services._lose(Mandate.objects.get(holder=president), EndReason.RESIGNED, self.clk.now())
        provisional.advance(self.clk.now())
        self.assertEqual(self.do(president, "choose_provisional_president", deputy=deputies[1].pk).code, "NOT_DEPUTY")
        self.assertEqual(self.do(deputies[0], "choose_provisional_president", deputy=president.pk).code, "CANDIDATE_NOT_FOUND")
        self.assertIsNone(self.do(deputies[0], "choose_provisional_president", deputy=deputies[1].pk).detail["decided"])
        self.assertEqual(self.do(deputies[2], "choose_provisional_president", deputy=deputies[1].pk).detail["decided"], deputies[1].pk)        # 2 de 3: maioria absoluta
        self.assertEqual((provisional.acting_president(), rules.mandate_of(deputies[1].pk).office), (deputies[1].pk, "deputy"))                  # continua Deputado
        self.assertEqual(authority.authority_refusal(deputies[1].pk, Level.UNION, 0).code, "PROVISIONAL_POWERS_LIMITED")
        self.assertTrue(Election.objects.filter(office="president", kind="extraordinary", status="registration").exists())                        # a eleição corre ao mesmo tempo
        self.seat(self.people[4], Office.PRESIDENT)
        provisional.advance(self.clk.now())
        self.assertIsNotNone(ProvisionalPresidency.objects.get().ended_at)
        self.assertTrue(audit_politics().ok, audit_politics().findings)

    def test_a_president_who_takes_office_between_two_calendar_steps_ends_it_at_once(self):
        """Achado pela auditoria num ensaio (2026-12-28): a posse vinda de uma renúncia deixava o provisório aberto até o passo seguinte."""
        president, deputies = self.people[0], self.people[1:3]
        self.seat(president, Office.PRESIDENT)
        for i, d in enumerate(deputies, 1):
            self.seat(d, Office.DEPUTY, seat=i)
        services._lose(Mandate.objects.get(holder=president), EndReason.RESIGNED, self.clk.now())
        provisional.advance(self.clk.now())
        self.assertTrue(ProvisionalPresidency.objects.filter(ended_at=None).exists())
        self.clk.advance(seconds=61)
        services._take_office(self.people[4].pk, Office.PRESIDENT, 0, 0, MandateKind.DEPOSITION, self.clk.now(), self.clk.now() + 90 * 86_400, event="teste")
        self.assertEqual(ProvisionalPresidency.objects.get().ended_at, self.clk.now())
        self.assertTrue(audit_politics().ok, audit_politics().findings)

    def test_silence_is_decided_by_a_recorded_draw_and_qualified_deputies_come_first(self):
        president, deputies = self.people[0], self.people[1:4]
        self.seat(president, Office.PRESIDENT)
        for i, d in enumerate(deputies, 1):
            self.seat(d, Office.DEPUTY, seat=i)
        services._lose(Mandate.objects.get(holder=president), EndReason.RESIGNED, self.clk.now())
        provisional.advance(self.clk.now())
        from unittest import mock
        with mock.patch.object(rules, "missing", side_effect=lambda checks: checks), mock.patch.object(rules, "eligibility", side_effect=lambda p, *a: [] if p == deputies[2].pk else ["x"]):
            self.assertEqual(provisional.electable(self.clk.now()), [deputies[2].pk])
            provisional.advance(self.clk.now() + params.PROVISIONAL_CHOICE_SECONDS)
        row = ProvisionalPresidency.objects.get()
        self.assertEqual((row.player_id, row.how.split(":")[0]), (deputies[2].pk, "draw"))

    def test_with_nobody_left_commitments_go_on_and_elections_repeat(self):
        president = self.people[0]
        self.seat(president, Office.PRESIDENT)
        services._lose(Mandate.objects.get(holder=president), EndReason.RESIGNED, self.clk.now())
        self.days(17)
        self.assertIsNone(provisional.acting_president())
        self.assertGreaterEqual(Election.objects.filter(office="president", status="no_candidates").count(), 2)                                   # janelas sucessivas, sem governante inventado
        self.assertTrue(Election.objects.filter(office="president", status__in=("registration", "voting")).exists())
        self.assertFalse(ProvisionalPresidency.objects.exists())


class InactivityTests(ContinuityBase):
    def test_who_neither_governs_nor_plays_is_warned_twice_and_loses_the_office(self):
        m = self.seat(self.people[0], Office.GOVERNOR, self.state.pk)
        self.days(6)
        self.assertEqual(sorted(MandateWarning.objects.values_list("days", flat=True)), [3, 5])
        self.assertIsNone(Mandate.objects.get(pk=m.pk).ended_at)
        self.days(2)
        m.refresh_from_db()
        self.assertEqual((m.end_reason, m.credited), ("inactive", False))
        self.assertTrue(Election.objects.filter(office="governor", kind="extraordinary").exists())

    def test_who_plays_and_owes_nothing_stays_but_a_neglected_duty_costs_the_office(self):
        governor, mayor = self.people[0], self.people[1]
        a, b = self.seat(governor, Office.GOVERNOR, self.state.pk), self.seat(mayor, Office.MAYOR, self.town.pk)
        self.days(9, keep_alive=(governor, mayor))
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertIsNone(a.ended_at)                                                       # Governador não tem obrigação com prazo
        self.assertEqual(b.end_reason, "inactive")                                             # o Prefeito nunca confirmou o orçamento
        self.assertEqual(MandateWarning.objects.filter(mandate=b).latest("pk").neglected, [])

    def test_repeating_the_same_decision_is_not_governing(self):
        mayor = self.people[0]
        m = self.seat(mayor, Office.MAYOR, self.town.pk)
        choose = lambda copay: self.do(mayor, "set_hospital_policy", city=self.town.pk, copay_percent=copay, reserve_days=1)                       # noqa: E731
        for copay in (10, 20, 10, 20, 10):
            self.assertTrue(choose(copay).ok)
        self.assertEqual(PoliticalAct.objects.filter(mandate=m).count(), 2)
        self.assertEqual(choose(10).code, "NOTHING_CHANGES")                                  # e o que é recusado nunca conta
        before = PoliticalAct.objects.count()
        self.do(mayor, "leisure")
        self.assertEqual(PoliticalAct.objects.count(), before)

    def test_holders_gain_intelligence_and_charisma_once_a_day_by_rank(self):
        ranks = {Office.DEPUTY: (self.people[0], 0, 1), Office.MAYOR: (self.people[1], self.town.pk, 0), Office.GOVERNOR: (self.people[2], self.state.pk, 0), Office.PRESIDENT: (self.people[3], 0, 0)}
        for office, (p, territory, seat) in ranks.items():
            self.seat(p, office, territory, seat)
        before = {p.pk: dict(PlayerSkill.objects.filter(player=p).values_list("skill", "level")) for p, _, _ in ranks.values()}
        self.days(1)
        activity.daily(self.clk.now())                                                          # rodar de novo no mesmo dia não soma
        got = []
        for office, (p, _, _) in ranks.items():
            now = dict(PlayerSkill.objects.filter(player=p).values_list("skill", "level"))
            self.assertEqual(now["physical"], before[p.pk]["physical"])
            self.assertEqual(now["intelligence"] - before[p.pk]["intelligence"], now["charisma"] - before[p.pk]["charisma"])
            got.append(now["charisma"] - before[p.pk]["charisma"])
        self.assertEqual(got, [Decimal("1.0"), Decimal("1.5"), Decimal("2.0"), Decimal("3.0")])
        self.assertEqual(MandateSkillGain.objects.count(), 4)
