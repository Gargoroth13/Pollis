"""Exército e milícias, primeira fatia (design/19 §19.1-19.4, §19.7, §19.9, §19.37)."""
from unittest import mock

from budget.audit import audit_budget
from companies import jobs, services as company_services
from geography.models import City, Lot, State
from ledger import services as ledger
from ledger.constants import Nature
from ledger.models import Entry
from military import params, services as s
from military.audit import audit_military
from military.constants import LeaderChange, Rank
from military.models import Barracks, LeadershipEvent, Militia, Soldier
from players import registry
from politics import rules as politics, services as politics_services
from politics.constants import Office
from politics.tests.test_politics import PoliticsBase


class MilitaryBase(PoliticsBase):
    def setUp(self):
        super().setUp()
        self.addCleanup(self._audit_military)
        self.president = self.person("presidente")
        self.assertTrue(politics_services.seed_mandate(self.president.pk, Office.PRESIDENT, 0, scenario="teste").ok)
        cities = list(City.objects.order_by("state_id", "pk"))
        self.home = cities[0]
        from ledger.tests.base import fund_account
        fund_account(ledger.union_account(), 10_000_00)

    def person(self, name):
        p = self.citizen(name)
        self.fund(p, 200_000)
        return p

    def _audit_military(self):
        report = audit_military()
        self.assertTrue(report.ok, report.findings)

    def base_in(self, city, soldiers=(), vacancies=5):
        res = s.seed_barracks(city.pk, scenario="teste", soldiers=[p.pk for p in soldiers], vacancies=vacancies)
        self.assertTrue(res.ok, res)
        return res.detail["barracks"]

    def do(self, player, action, target=None):
        return registry.execute_action(player.pk, action, target)


class ArmyTests(MilitaryBase):
    def test_a_player_fills_an_open_vacancy_and_a_vacancy_is_used_once(self):
        base, a, b = self.base_in(self.home, vacancies=1), self.person("a"), self.person("b")
        self.assertTrue(self.do(a, "enlist", {"barracks": base}).ok)
        self.assertEqual(self.do(b, "enlist", {"barracks": base}).code, "NO_VACANCY")
        self.assertEqual(self.do(a, "enlist", {"barracks": base}).code, "ALREADY_ENLISTED")

    def test_only_the_president_opens_vacancies_and_only_within_the_treasury(self):
        base = self.base_in(self.home, vacancies=0)
        self.assertEqual(self.do(self.person("x"), "set_army_vacancies", {"barracks": base, "quantity": 1}).code, "NOT_PRESIDENT")
        self.assertTrue(self.do(self.president, "set_army_vacancies", {"barracks": base, "quantity": 2}).ok)
        self.assertEqual(Barracks.objects.get(pk=base).vacancies, 2)
        poor = self.do(self.president, "set_army_vacancies", {"barracks": base, "quantity": 100_000})
        self.assertEqual(poor.code, "BUDGET_CAPACITY_EXCEEDED")
        self.assertEqual(poor.detail["required"], 7 * poor.detail["daily_payroll_cents"])           # D-18b
        self.assertGreater(poor.detail["required"], poor.detail["union_cash_cents"])

    def test_owner_politician_and_employee_cannot_enlist_and_a_soldier_cannot_found_a_company(self):
        base, owner, soldier = self.base_in(self.home), self.person("dono"), self.person("sold")
        self.assertTrue(company_services.found_company(owner.pk, "retail", "Loja", 0).ok)
        self.assertEqual(self.do(owner, "enlist", {"barracks": base}).code, "OWNS_COMPANY")
        self.assertEqual(self.do(self.president, "enlist", {"barracks": base}).code, "HOLDS_POLITICAL_OFFICE")
        with mock.patch.object(jobs, "current_job", return_value=object()):
            self.assertEqual(s.enlist(self.person("emp").pk, {"barracks": base}).code, "HAS_JOB")
        self.assertTrue(self.do(soldier, "enlist", {"barracks": base}).ok)
        self.assertEqual(company_services.found_company(soldier.pk, "retail", "Outra", 0).code, "IS_A_SOLDIER")

    def test_a_soldier_leaves_the_army_when_taking_office_not_before(self):
        soldier = self.person("cabo")
        self.base_in(self.home, [soldier])
        self.assertTrue(politics_services.seed_mandate(soldier.pk, Office.MAYOR, self.home.pk, scenario="teste").ok)
        row = Soldier.objects.get(player=soldier)
        self.assertEqual((row.end_reason, s.soldier_of(soldier.pk)), ("political_office", None))

    def test_chain_of_command_and_one_holder_per_post(self):
        a, b, c, d, e = (self.person(n) for n in "abcde")
        self.base_in(self.home, [a, b, c])
        state = State.objects.create(name="Outro Estado", x=900, y=900)                                    # militar de fora do Estado do General
        away = Barracks.objects.create(lot=Lot.objects.filter(category="rural").first(), city=City.objects.create(state=state, index=1, name="Longe", x=900, y=900), scenario="teste", created_at=self.clk.now())
        Soldier.objects.create(player=d, barracks=away, enlisted_at=self.clk.now())
        outsider = {"player": e.pk, "rank": "marshal"}
        self.assertEqual(self.do(self.president, "appoint_officer", outsider).code, "NOT_A_SOLDIER")
        self.assertEqual(self.do(a, "appoint_officer", {"player": b.pk, "rank": "marshal"}).code, "NOT_PRESIDENT")
        self.assertTrue(self.do(self.president, "appoint_officer", {"player": a.pk, "rank": "marshal"}).ok)
        self.assertEqual(self.do(self.president, "appoint_officer", {"player": b.pk, "rank": "marshal"}).code, "POST_TAKEN")
        self.assertEqual(self.do(self.president, "appoint_officer", {"player": b.pk, "rank": "general"}).code, "NOT_MARSHAL")
        self.assertTrue(self.do(a, "appoint_officer", {"player": b.pk, "rank": "general"}).ok)
        self.assertEqual(self.do(a, "appoint_officer", {"player": c.pk, "rank": "general"}).code, "POST_TAKEN")
        self.assertEqual(self.do(b, "appoint_officer", {"player": d.pk, "rank": "captain"}).code, "OUTSIDE_COMMAND")
        self.assertTrue(self.do(b, "appoint_officer", {"player": c.pk, "rank": "captain"}).ok)
        self.assertEqual(self.do(b, "appoint_officer", {"player": a.pk, "rank": "captain"}).code, "NOT_A_PROMOTION")
        self.assertTrue(self.do(a, "leave_army").ok)
        self.assertIsNone(s.commander(Rank.MARSHAL))

    def test_daily_pay_follows_the_rank_and_comes_from_the_union_once_a_day(self):
        a, b = self.person("a"), self.person("b")
        self.base_in(self.home, [a, b])
        self.assertTrue(self.do(self.president, "appoint_officer", {"player": a.pk, "rank": "marshal"}).ok)
        at = self.clk.now() + 86_400
        self.clk.set(at)
        self.assertEqual(s.pay_soldiers(at)["count"], 2)
        s.pay_soldiers(at)                                                              # idempotente
        rows = Entry.objects.filter(nature="military_pay")
        self.assertEqual({e.from_account_id for e in rows}, {ledger.union_account().pk})
        self.assertEqual(rows.count(), 2)
        from ledger.models import RemunerationRequest
        dues = dict(RemunerationRequest.objects.filter(nature=Nature.MILITARY_PAY.value).values_list("player_id", "due"))
        self.assertEqual(dues[a.pk], params.RANK_MULTIPLIER[Rank.MARSHAL] * dues[b.pk])
        self.assertTrue(audit_budget().ok, audit_budget().findings)

    def test_thirty_days_of_service_before_mobilization(self):
        a = self.person("a")
        self.base_in(self.home, [a])
        row = s.soldier_of(a.pk)
        self.assertFalse(s.operationally_eligible(row)["eligible"])
        view = s.operationally_eligible(row, self.clk.now() + 30 * 86_400)
        self.assertTrue(view["eligible"])
        self.assertEqual(set(view["checks"]), {"service", "health", "not_hospitalized", "not_in_operation"})


class MilitiaTests(MilitaryBase):
    def setUp(self):
        super().setUp()
        self.leader, self.m1, self.m2, self.out = (self.person(n) for n in ("lider", "m1", "m2", "fora"))
        self.militia = s.seed_militia(self.leader.pk, "Os Livres", scenario="teste", members=[self.m1.pk]).detail["militia"]

    def test_founding_costs_money_that_leaves_the_economy(self):
        have = ledger.available_of(ledger.player_account(self.out.pk).pk)
        with mock.patch.object(params, "MILITIA_FOUNDING_COST_CENTS", have + 1):
            self.assertEqual(self.do(self.out, "found_militia", {"name": "Nova"}).code, "INSUFFICIENT_FUNDS")
        self.fund(self.out, params.MILITIA_FOUNDING_COST_CENTS)
        before = ledger.available_of(ledger.player_account(self.out.pk).pk)
        self.assertTrue(self.do(self.out, "found_militia", {"name": "Nova"}).ok)
        self.assertEqual(before - ledger.available_of(ledger.player_account(self.out.pk).pk), params.MILITIA_FOUNDING_COST_CENTS)
        self.assertEqual(self.do(self.out, "found_militia", {"name": "Outra"}).code, "ALREADY_IN_A_MILITIA")

    def test_joining_needs_the_leader(self):
        r = self.do(self.out, "request_militia", {"militia": self.militia})
        self.assertTrue(r.ok, r)
        self.assertEqual(self.do(self.out, "request_militia", {"militia": self.militia}).code, "ALREADY_REQUESTED")
        self.assertEqual(self.do(self.m1, "decide_militia_request", {"request": r.detail["request"], "approve": True}).code, "NOT_LEADER")
        self.assertTrue(self.do(self.leader, "decide_militia_request", {"request": r.detail["request"], "approve": True}).ok)
        self.assertEqual(s.member_count(self.militia), 3)

    def test_an_anonymous_militia_hides_who_but_not_how_many(self):
        self.assertTrue(self.do(self.leader, "set_militia_anonymity", {"anonymous": True}).ok)
        view = s.public_view(self.militia, self.out.pk)
        self.assertEqual((view["members"], view["member_ids"], view["leader"]), (2, None, None))
        self.assertEqual(s.public_view(self.militia, self.m1.pk)["leader"], self.leader.pk)
        from rankings import live
        from rankings.constants import Cat
        self.assertEqual([r["value"] for r in live.live_ranking(Cat.BIGGEST_ORGANIZATION)["entries"]], [2])

    def test_leadership_goes_to_the_named_successor_then_to_the_oldest_then_dormant(self):
        self.do(self.leader, "decide_militia_request", {"request": self.do(self.m2, "request_militia", {"militia": self.militia}).detail["request"], "approve": True})
        self.assertTrue(self.do(self.leader, "lead_militia", {"player": self.m2.pk, "act": "successor"}).ok)
        self.do(self.leader, "leave_militia")
        self.assertEqual(Militia.objects.get().leader_id, self.m2.pk)
        self.do(self.m2, "leave_militia")
        self.assertEqual(Militia.objects.get().leader_id, self.m1.pk)
        self.do(self.m1, "leave_militia")
        self.assertIsNone(Militia.objects.get().leader_id)                                  # dormente, não dissolvida
        self.assertEqual([e.kind for e in LeadershipEvent.objects.order_by("pk")],
                         [LeaderChange.SCENARIO.value, LeaderChange.SUCCESSOR.value, LeaderChange.OLDEST_MEMBER.value, LeaderChange.DORMANT.value])
        self.assertEqual(self.do(self.out, "request_militia", {"militia": self.militia}).code, "MILITIA_DORMANT")

    def test_a_donation_moves_existing_money_to_the_bank(self):
        before = ledger.available_of(ledger.player_account(self.out.pk).pk)
        self.assertTrue(self.do(self.out, "donate_militia", {"militia": self.militia, "amount_cents": 500}).ok)
        self.assertTrue(self.do(self.out, "donate_militia", {"militia": self.militia, "amount_cents": 500}).ok)
        self.assertEqual((ledger.available_of(s.bank_of(self.militia).pk), before - ledger.available_of(ledger.player_account(self.out.pk).pk)), (1_000, 1_000))
        self.assertEqual(self.do(self.out, "donate_militia", {"militia": self.militia, "amount_cents": 10 ** 15}).code, "INSUFFICIENT_FUNDS")

    def test_the_winning_leader_becomes_president_and_passes_the_militia_on(self):
        s.take_power(self.militia, "acao:1", self.clk.now())
        self.assertEqual(politics.holder(Office.PRESIDENT), self.leader.pk)
        self.assertEqual(Militia.objects.get().leader_id, self.m1.pk)
        self.assertIsNone(politics.mandate_of(self.president.pk))
