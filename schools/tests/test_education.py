"""Fase escolar, efeito da qualidade, preço dos cursos, escola particular e ampliação (mandato do GD de 2026-12-27, parte 4)."""
from decimal import Decimal
from unittest import mock

from budget import authority
from budget.constants import Level
from budget.govs import account_of
from companies import construction, services as companies
from companies.tests.test_retail import RetailBase
from core import experimental, ticks
from ledger import services as ledger
from ledger.audit import audit_ledger
from ledger.tests.base import fund_account
from players import registry
from players.models import Player
from schools import expansion, learning, params, private, services, university
from schools.audit import audit_schools
from schools.models import Enrollment, QualityDay, School, SchoolExpansion, TuitionPayment
from skills.models import PlayerSkill

D = Decimal


class EducationBase(RetailBase):
    def setUp(self):
        super().setUp()
        self.student = self.new_player("aluna")
        self.city = services.current_enrollment(self.student.pk).school.neighborhood.city_id
        self.public = services.current_enrollment(self.student.pk).school
        providers = dict(authority._providers)
        authority.clear_office_providers()
        self.addCleanup(authority._providers.update, providers)
        self.addCleanup(authority.clear_office_providers)
        authority.register_office_provider("t", lambda level, t: self.other.pk if (level, t) == (Level.MUNICIPALITY, self.city) else None)
        self.treasury = account_of(Level.MUNICIPALITY, self.city)

    def do(self, player, action, **target):
        return registry.execute_action(player.pk, action, target or None)

    def days(self, n=1):
        for _ in range(n):
            self.clk.advance(days=1)
            ticks.advance_world()

    def clean(self):
        for report in (audit_schools(), audit_ledger()):
            self.assertTrue(report.ok, report.findings)

    def quality(self, school, value, days=7):
        from ledger.money import competence_day_of
        today = competence_day_of(self.clk.now())
        QualityDay.objects.filter(school=school).delete()
        for d in range(days):
            QualityDay.objects.create(school=school, day=today - d, materials_snapshot=0, base_quality=value, quality=value, computed_at=0)


class LearningTests(EducationBase):
    def test_the_four_models_and_their_points(self):
        for model, (low, high) in {"A": ("0.8", "1.2"), "B": ("0.5", "1.5"), "C": ("0.25", "2"), "D": ("1", "1.5")}.items():
            found = [learning.multiplier(q, model).value for q in (D(0), params.QUALITY_NEUTRAL, params.QUALITY_FULL, D(9_999))]
            self.assertEqual(found, [D(low), D(1), D(high), D(high)], model)
        with experimental.experiment({learning.MODEL_PARAM: "C"}):
            self.assertEqual(learning.multiplier(D(0)).value, D("0.25"))
        with self.assertRaises(ValueError):
            with experimental.experiment({learning.MODEL_PARAM: "E"}):
                pass

    def test_a_better_school_teaches_more(self):
        self.assertEqual(learning.factor_for(self.student, self.clk.now())["factor"].value, D("0.5"))        # escola sem material
        self.quality(self.public, params.QUALITY_FULL)
        self.assertEqual(learning.factor_for(self.student, self.clk.now())["factor"].value, D("1.5"))
        before = PlayerSkill.objects.get(player=self.student, skill="intelligence").level
        self.assertTrue(self.do(self.student, "study").ok)
        good = PlayerSkill.objects.get(player=self.student, skill="intelligence").level - before
        self.quality(self.public, 0)
        before = PlayerSkill.objects.get(player=self.student, skill="intelligence").level
        self.assertTrue(self.do(self.student, "study").ok)
        self.assertEqual(good / (PlayerSkill.objects.get(player=self.student, skill="intelligence").level - before), 3)

    def test_the_school_phase_ends_by_itself_and_demands_nothing(self):
        with experimental.experiment({learning.PHASE_PARAM: 2}):
            self.days(1)
            self.assertIsNotNone(services.current_enrollment(self.student.pk))
            self.days(2)
            Player.objects.filter(pk=self.student.pk).update(nutrition=100, health=100, energy=100, hospitalized_until=None, health_critical=False, processed_until=self.clk.now())
            self.assertIsNone(services.current_enrollment(self.student.pk))
            self.assertEqual(Enrollment.objects.get(player=self.student).end_reason, "completed")
            self.assertEqual(learning.factor_for(Player.objects.get(pk=self.student.pk), self.clk.now())["where"], "alone")
            res = self.do(self.student, "study")
            self.assertTrue(res.ok, res)
            self.assertEqual(self.do(self.student, "change_school", school=self.public.pk).code, "NOT_ENROLLED")
            self.clean()


class CoursePriceTests(EducationBase):
    def test_the_mayor_sets_the_price_within_the_law_and_the_city_receives(self):
        self.assertEqual(self.do(self.boss, "set_course_price", city=self.city, course="pedagogy", price_cents=5_000).code, "NOT_OFFICE_HOLDER")
        self.assertEqual(self.do(self.other, "set_course_price", city=self.city, course="pedagogy", price_cents=600_000).code, "COURSE_PRICE_OUTSIDE_LAW")
        self.assertTrue(self.do(self.other, "set_course_price", city=self.city, course="pedagogy", price_cents=5_000).ok)
        PlayerSkill.objects.filter(player=self.student).update(level=100)
        self.assertEqual(self.do(self.student, "enroll_course", course="pedagogy").code, "INSUFFICIENT_FUNDS")
        self.fund(self.student, 60)
        before = ledger.balance_of(self.treasury.pk)
        self.assertEqual(self.do(self.student, "enroll_course", course="pedagogy").detail["paid_cents"], 5_000)
        self.assertEqual(ledger.balance_of(self.treasury.pk) - before, 5_000)
        self.do(self.student, "leave_course")
        self.assertEqual(self.do(self.student, "enroll_course", course="pedagogy").detail["paid_cents"], 0)          # retomar não custa
        self.clean()


class PrivateSchoolTests(EducationBase):
    def open_school(self, tuition=1_000):
        self.fund(self.boss, 100_000)
        university.grant_diploma(self.boss.pk, "pedagogy", scenario="teste", at=0)
        with mock.patch("companies.legal.max_companies_of_type", return_value=5):
            res = companies.found_company(self.boss.pk, "school", "Colégio Novo", 0)
        self.assertTrue(res.ok, res)
        school = private.school_of(res.detail["company"])
        if tuition:
            self.assertTrue(self.do(self.boss, "set_school_tuition", school=school.pk, daily_cents=tuition).ok)
        return school

    def test_only_an_educator_founds_one_and_it_is_a_company(self):
        self.fund(self.boss, 100_000)
        self.assertEqual(companies.founding_refusal(self.boss.pk, "school", "X", 0).code, "DIPLOMA_REQUIRED")
        school = self.open_school(tuition=0)
        self.assertEqual((school.kind, school.owner_id, school.company.type, school.stars), ("private", self.boss.pk, "school", 1))
        self.assertEqual(self.do(self.student, "change_school", school=school.pk).code, "TUITION_NOT_SET")

    def test_tuition_is_paid_every_day_and_who_cannot_pay_goes_to_a_public_school(self):
        school = self.open_school()
        self.assertEqual(self.do(self.student, "change_school", school=school.pk).code, "INSUFFICIENT_FUNDS")
        self.fund(self.student, 20)
        self.assertTrue(self.do(self.student, "change_school", school=school.pk).ok)
        skills = dict(PlayerSkill.objects.filter(player=self.student).values_list("skill", "level"))
        self.assertEqual(TuitionPayment.objects.count(), 1)
        self.days(1)
        self.assertEqual((TuitionPayment.objects.count(), ledger.balance_of(ledger.player_account(self.student.pk).pk)), (2, 0))
        self.days(1)
        self.assertEqual(services.current_enrollment(self.student.pk).school.kind, "public")
        self.assertEqual(Enrollment.objects.get(school=school).end_reason, "expelled")
        self.assertEqual(dict(PlayerSkill.objects.filter(player=self.student).values_list("skill", "level")), skills)
        self.clean()

    def test_bankruptcy_closes_the_school_and_moves_everyone(self):
        school = self.open_school()
        self.fund(self.student, 20)
        self.assertTrue(self.do(self.student, "change_school", school=school.pk).ok)
        private.close(school.company_id, self.clk.now())
        self.assertEqual((services.current_enrollment(self.student.pk).school.kind, Enrollment.objects.get(school=school).end_reason), ("public", "closed"))
        self.assertEqual(self.do(self.student, "change_school", school=school.pk).code, "SCHOOL_CLOSED")
        self.clean()

    def test_its_teachers_are_company_employees_with_a_diploma_and_raise_quality(self):
        school = self.open_school()
        self.assertTrue(companies.fund_company(self.boss.pk, school.company_id, 100_000).ok)
        teacher = self.new_player("mestra")
        position = self.do(self.boss, "open_position", company=school.company_id, kind="teacher", salary_cents=800, requirements={}).detail["position"]
        self.assertEqual(self.do(teacher, "apply_position", position=position).code, "DIPLOMA_REQUIRED")
        university.grant_diploma(teacher.pk, "pedagogy", scenario="teste", at=0)
        application = self.do(teacher, "apply_position", position=position).detail["application"]
        self.assertTrue(self.do(self.boss, "approve_application", application=application).ok)
        PlayerSkill.objects.filter(player=teacher).update(level=100)
        res = self.do(teacher, "work")
        self.assertTrue(res.ok, res)
        self.days(1)
        self.assertGreater(QualityDay.objects.filter(school=school).latest("day").teacher_bonus, 0)
        self.clean()

    def test_materials_go_from_the_company_stock_to_the_school(self):
        from companies import stock
        school = self.open_school()
        self.assertTrue(stock.credit_stock(school.company_id, "school_supplies", 10, origin="t", key="s", reference_kind="t", reference_id=1).ok)
        self.assertEqual(stock.credit_stock(school.company_id, "bread", 1, origin="t", key="b", reference_kind="t", reference_id=1).code, "NO_VALID_USE")
        self.assertEqual(self.do(self.student, "supply_private_school", school=school.pk, quantity=1).code, "NOT_OWNER")
        self.assertTrue(self.do(self.boss, "supply_private_school", school=school.pk, quantity=10).ok)
        self.assertEqual((School.objects.get(pk=school.pk).materials, stock.quantity_of(school.company_id, "school_supplies")), (10, 0))
        self.clean()


class ExpansionTests(EducationBase):
    def test_a_school_grows_with_quality_money_and_a_builder(self):
        fund_account(self.treasury, 10_000_000)
        price, self.audit_companies_at_end = 50_000, False                          # a obra é concluída à mão, sem os Trabalhos
        self.assertEqual(self.do(self.other, "open_school_expansion", school=self.public.pk, price_cents=price).code, "SCHOOL_QUALITY_TOO_LOW")
        good = mock.patch.object(expansion, "quality_average", return_value={"average": expansion.quality_needed(1).value, "days": 7})
        good.start()
        self.addCleanup(good.stop)
        self.assertEqual(self.do(self.boss, "open_school_expansion", school=self.public.pk, price_cents=price).code, "NOT_OFFICE_HOLDER")
        self.assertEqual(self.do(self.other, "open_school_expansion", school=self.public.pk, price_cents=10 ** 9).code, "PRICE_ABOVE_CEILING")
        res = self.do(self.other, "open_school_expansion", school=self.public.pk, price_cents=price)
        self.assertTrue(res.ok, res)
        pk = res.detail["expansion"]
        self.assertEqual(ledger.reserved_of(self.treasury.pk), price)
        self.fund(self.boss, 100_000)
        builder = companies.found_company(self.boss.pk, "construction", "Obras", 0).detail["company"]
        self.assertEqual(construction.start_construction(self.boss.pk, builder, "school_expansion_2").code, "SCHOOL_CONTRACT_REQUIRED")
        self.assertTrue(self.do(self.boss, "take_school_expansion", expansion=pk, company=builder).ok)
        self.assertEqual(self.do(self.other, "cancel_school_expansion", expansion=pk).code, "CONTRACT_IN_FORCE")
        job = construction.active_job(builder)
        from companies.models import ConstructionJob
        ConstructionJob.objects.filter(pk=job.pk).update(status="completed", completed_at=self.clk.now(), progress=100)
        expansion.completed(ConstructionJob.objects.get(pk=job.pk))
        self.assertEqual((School.objects.get(pk=self.public.pk).stars, SchoolExpansion.objects.get().status), (2, "completed"))
        self.assertEqual(ledger.balance_of(companies.company_account(builder).pk), price)
        self.clean()

    def test_a_cancelled_or_failed_expansion_gives_the_money_back(self):
        fund_account(self.treasury, 1_000_000)
        good = mock.patch.object(expansion, "quality_average", return_value={"average": D(1_000), "days": 7})
        good.start()
        self.addCleanup(good.stop)
        pk = self.do(self.other, "open_school_expansion", school=self.public.pk, price_cents=50_000).detail["expansion"]
        self.assertEqual(self.do(self.other, "open_school_expansion", school=self.public.pk, price_cents=50_000).code, "EXPANSION_RUNNING")
        self.assertTrue(self.do(self.other, "cancel_school_expansion", expansion=pk).ok)
        self.assertEqual((ledger.reserved_of(self.treasury.pk), School.objects.get(pk=self.public.pk).stars), (0, 1))
        self.clean()
