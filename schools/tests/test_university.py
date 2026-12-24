"""Universidade, diplomas e equipe da escola pública (03 §10-12, §17-23; D-09)."""
from decimal import Decimal

from budget import authority, fiscal
from budget.constants import Level
from budget.govs import account_of
from core import experimental, ticks
from ledger import services as ledger
from ledger.audit import audit_ledger
from ledger.models import Obligation
from ledger.money import competence_day_of
from ledger.tests.base import fund_account, install_test_role
from players import registry
from players.models import Player
from politics import rules as politics
from schools import params, quality, staff, university
from schools.audit import audit_schools
from schools.models import CourseEnrollment, Diploma, School, TeacherWork
from skills.models import PlayerSkill

from .base import SchoolBase

DAY = 86_400


class Base(SchoolBase):
    def do(self, player, action, target=None):
        return registry.execute_action(player.pk, action, target)

    def skill(self, player, **levels):
        for k, v in levels.items():
            PlayerSkill.objects.filter(player=player, skill=k).update(level=v)

    def days(self, n):
        for _ in range(n):
            self.clk.advance(days=1)
            ticks.advance_world()


class UniversityTests(Base):
    def test_requirements_are_the_ones_of_the_design(self):
        need = {k: {s.value: n for s, n in c.requirements} for k, c in university.COURSES.items()}
        self.assertEqual(need, {"medicine": {"intelligence": 100}, "engineering": {"intelligence": 100, "physical": 100}, "law": {"intelligence": 100, "charisma": 100}})
        res = self.do(self.player, "enroll_course", {"course": "medicine"})
        self.assertEqual((res.code, res.detail["requirements"][0]["need"]), ("REQUIREMENTS_NOT_MET", 100))
        self.assertEqual(self.do(self.player, "enroll_course", {"course": "xadrez"}).code, "UNKNOWN_COURSE")

    def test_the_diploma_comes_with_time_even_without_studying_and_is_forever(self):
        self.skill(self.player, intelligence=100, charisma=100)
        self.assertTrue(self.do(self.player, "enroll_course", {"course": "law"}).ok)
        self.assertEqual(self.do(self.player, "enroll_course", {"course": "medicine"}).code, "ALREADY_IN_A_COURSE")
        self.days(params.COURSE_DAYS)
        self.assertEqual(politics.diplomas_of(self.player.pk), frozenset())                       # falta a virada seguinte
        self.days(1)
        self.assertEqual(politics.diplomas_of(self.player.pk), frozenset({"law"}))
        self.assertEqual(self.do(self.player, "enroll_course", {"course": "law"}).code, "ALREADY_GRADUATED")
        self.assertIsNone(university.active_course(self.player.pk))
        self.assertTrue(audit_schools().ok, audit_schools().findings)

    def test_leaving_keeps_the_progress_and_coming_back_continues(self):
        self.skill(self.player, intelligence=100)
        self.do(self.player, "enroll_course", {"course": "medicine"})
        self.days(10)
        self.assertEqual(self.do(self.player, "leave_course").detail["seconds_kept"], 10 * DAY)
        self.days(5)
        back = self.do(self.player, "enroll_course", {"course": "medicine"})
        self.assertEqual((back.detail["resumed"], back.detail["seconds_left"]), (True, 20 * DAY))
        self.days(21)
        self.assertTrue(Diploma.objects.filter(player=self.player, course="medicine").exists())

    def test_studying_in_a_course_develops_its_skills_only(self):
        self.skill(self.player, intelligence=100)
        self.do(self.player, "enroll_course", {"course": "medicine"})
        res = self.do(self.player, "study")
        self.assertTrue(res.ok, res)
        self.assertEqual(set(res.detail["hooks"]["skills"]["gains"]), {"intelligence"})

    def test_a_president_needs_the_diploma(self):
        checks = {c["key"]: c for c in politics.eligibility(self.player.pk, politics.Office.PRESIDENT, 0, politics.rules_in_force(politics.Office.PRESIDENT), self.clk.now())}
        self.assertFalse(checks["diploma"]["ok"])
        CourseEnrollment.objects.create(player=self.player, course="engineering", first_enrolled_at=0, seconds=params.COURSE_DAYS * DAY)
        Diploma.objects.create(player=self.player, course="engineering", at=0)
        checks = {c["key"]: c for c in politics.eligibility(self.player.pk, politics.Office.PRESIDENT, 0, politics.rules_in_force(politics.Office.PRESIDENT), self.clk.now())}
        self.assertEqual((checks["diploma"]["ok"], checks["diploma"]["have"]), (True, ["engineering"]))


class StaffTests(Base):
    def setUp(self):
        super().setUp()
        install_test_role(self)
        ctx = experimental.experiment({staff.BUDGET_PARAM: {"model": "daily_allowance"}})              # P-10: o modelo de orçamento da escola só existe em ensaio
        ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.mayor, self.director, self.teacher = (self.new_player(n) for n in ("prefeito", "diretora", "professor"))
        self.school = School.objects.select_related("neighborhood").filter(kind="public").order_by("pk").first()
        self.city = self.school.neighborhood.city_id
        self.treasury = account_of(Level.MUNICIPALITY, self.city)
        fund_account(self.treasury, 1_000_000)
        before = dict(authority._providers)
        authority.clear_office_providers()
        self.addCleanup(authority._providers.update, before)
        self.addCleanup(authority.clear_office_providers)
        authority.register_office_provider("t", lambda level, t: self.mayor.pk if (level, t) == (Level.MUNICIPALITY, self.city) else None)

    def hire(self):
        self.assertTrue(self.do(self.mayor, "set_school_allowance", {"school": self.school.pk, "daily_cents": 100_000}).ok)
        self.assertTrue(self.do(self.mayor, "appoint_director", {"school": self.school.pk, "player": self.director.pk, "salary_cents": 1_000}).ok)
        position = self.do(self.director, "open_teacher_position", {"school": self.school.pk, "salary_cents": 800}).detail["position"]
        application = self.do(self.teacher, "apply_teacher", {"position": position}).detail["application"]
        res = self.do(self.director, "hire_teacher", {"application": application})
        self.assertTrue(res.ok, res)
        return position

    def test_the_teacher_is_paid_by_the_city_and_raises_only_the_next_day_quality(self):
        self.hire()
        self.skill(self.teacher, intelligence=100)
        before, cash = quality.quality_of(self.school.pk)["quality"], ledger.balance_of(self.treasury.pk)
        res = self.do(self.teacher, "work")
        self.assertTrue(res.ok, res)
        self.assertEqual(cash - ledger.balance_of(self.treasury.pk), 800)
        today = competence_day_of(self.clk.now())
        self.assertEqual(fiscal.flows(self.treasury.pk, today, today).expense_by_category, {"education": 800})
        gain = TeacherWork.objects.get().contribution
        self.assertGreater(gain, 0)
        self.assertEqual(quality.quality_of(self.school.pk)["quality"], before)
        self.days(1)
        self.assertEqual(quality.quality_of(self.school.pk)["teacher_bonus"], gain)
        self.days(1)
        self.assertEqual(quality.quality_of(self.school.pk)["teacher_bonus"], 0)
        for report in (audit_schools(), audit_ledger()):
            self.assertTrue(report.ok, report.findings)

    def test_without_an_approved_budget_model_nobody_is_hired(self):
        with experimental.experiment({}):
            for action, target in (("set_school_allowance", {"school": self.school.pk, "daily_cents": 1}), ("appoint_director", {"school": self.school.pk, "player": self.director.pk, "salary_cents": 1})):
                self.assertEqual(self.do(self.mayor, action, target).code, "SCHOOL_BUDGET_RULES_PENDING")

    def test_the_formula_has_diminishing_returns(self):
        points = [staff.teacher_contribution(Decimal(n), Decimal(0)).value for n in (1, 100, 200, 1000)]
        self.assertEqual(points[1], params.TEACHER_BASE_PER_WORK)
        self.assertEqual(points, sorted(points))
        self.assertLess(points[3], 2 * params.TEACHER_BASE_PER_WORK)
        self.assertLess(points[2] - points[1], points[1] - points[0])

    def test_each_one_decides_only_what_is_his(self):
        self.assertEqual(self.do(self.mayor, "appoint_director", {"school": self.school.pk, "player": self.director.pk, "salary_cents": 1_000}).code, "ALLOWANCE_NOT_SET")
        self.assertEqual(self.do(self.teacher, "set_school_allowance", {"school": self.school.pk, "daily_cents": 1}).code, "NOT_OFFICE_HOLDER")
        position = self.hire()
        self.assertEqual(self.do(self.mayor, "open_teacher_position", {"school": self.school.pk, "salary_cents": 1}).code, "NOT_DIRECTOR")
        self.assertEqual(self.do(self.mayor, "dismiss_school_staff", {"position": position}).code, "NOT_DIRECTOR")
        self.assertEqual(self.do(self.teacher, "apply_teacher", {"position": position}).code, "POSITION_NOT_OPEN")
        self.assertTrue(self.do(self.director, "dismiss_school_staff", {"position": position}).ok)
        self.assertIsNone(staff.job_of(self.teacher.pk))
        self.assertTrue(self.do(self.director, "resign_school").ok)

    def test_the_allowance_limits_the_payroll(self):
        self.do(self.mayor, "set_school_allowance", {"school": self.school.pk, "daily_cents": 6_000})
        self.assertTrue(self.do(self.mayor, "appoint_director", {"school": self.school.pk, "player": self.director.pk, "salary_cents": 1_000}).ok)       # custa até R$ 50 por dia (piso)
        position = self.do(self.director, "open_teacher_position", {"school": self.school.pk, "salary_cents": 800}).detail["position"]
        application = self.do(self.teacher, "apply_teacher", {"position": position}).detail["application"]
        self.assertEqual(self.do(self.director, "hire_teacher", {"application": application}).code, "ALLOWANCE_EXCEEDED")

    def test_an_empty_treasury_owes_the_wage_and_never_creates_money(self):
        self.hire()
        from ledger.constants import Nature
        ledger.transfer(self.treasury.pk, ledger.union_account().pk, ledger.balance_of(self.treasury.pk), Nature.GOV_TRANSFER, key="x", reference_kind="t", reference_id="1")
        self.assertTrue(self.do(self.teacher, "work").ok)
        self.assertEqual(Obligation.objects.get(debtor=self.treasury).amount_due, 800)
        self.assertTrue(audit_ledger().ok)

    def test_office_and_army_end_or_block_the_school_job(self):
        self.hire()
        staff.leave_for_office(self.teacher.pk, self.clk.now())
        self.assertIsNone(staff.job_of(self.teacher.pk))
        self.assertIsNotNone(staff.job_of(self.director.pk))
        self.assertEqual(Player.objects.filter(school_positions__status="filled").count(), 1)
