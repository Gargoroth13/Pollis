"""
Escolas (design/03): escola (pública/particular), matrícula do aluno, materiais (estoque da escola, com trilha imutável) e a qualidade
de cada dia (retrato dos materiais do ciclo anterior + bônus dos professores).
"""
from django.db import models
from django.db.models import Q

from .constants import MAX_STARS, MIN_STARS, EnrollmentEnd, MaterialOperation, SchoolKind, StaffKind, StaffStatus


def _choices(enum_cls):
    return [(m.value, m.name) for m in enum_cls]


class SchoolsImmutableError(Exception):
    code = "SCHOOLS_IMMUTABLE"


class _Immutable(models.Model):
    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise SchoolsImmutableError(f"{type(self).__name__} é imutável")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise SchoolsImmutableError(f"{type(self).__name__} é imutável")


class School(models.Model):
    """
    Escola (03 §3). Pública (sem dono: orçamento do governo, P1.09) ou particular (dono = diretor, 03 §6). `materials` é CACHE do
    estoque: a verdade auditável é a soma de `MaterialMovement`. `initial` marca a escola pública de origem do bairro (uma só).
    """

    neighborhood = models.ForeignKey("geography.Neighborhood", on_delete=models.PROTECT, related_name="schools")
    kind = models.CharField(max_length=10, choices=_choices(SchoolKind))
    name = models.CharField(max_length=80)
    stars = models.PositiveSmallIntegerField()
    owner = models.ForeignKey("players.Player", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    company = models.OneToOneField("companies.Company", on_delete=models.PROTECT, null=True, blank=True, related_name="school")       # a escola particular É uma empresa (4.3)
    initial = models.BooleanField(default=False)
    founded_stars = models.PositiveSmallIntegerField(default=1)                        # com quantas nasceu; o resto veio de ampliações (auditável)
    closed_at = models.BigIntegerField(null=True, blank=True)                          # a particular fecha com a falência da empresa
    materials = models.BigIntegerField(default=0)
    created_at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=Q(stars__gte=MIN_STARS, stars__lte=MAX_STARS), name="school_stars_valid"),
            models.CheckConstraint(condition=Q(materials__gte=0), name="school_materials_non_negative"),
            models.CheckConstraint(
                condition=(Q(kind=SchoolKind.PUBLIC.value, owner__isnull=True) | Q(kind=SchoolKind.PRIVATE.value, owner__isnull=False)),
                name="school_owner_matches_kind"),
            models.CheckConstraint(condition=Q(initial=False) | Q(kind=SchoolKind.PUBLIC.value), name="school_initial_is_public"),
            models.UniqueConstraint(fields=["neighborhood"], condition=Q(initial=True), name="school_one_initial_per_neighborhood"),
        ]
        indexes = [models.Index(fields=["neighborhood", "kind"], name="school_neighborhood_kind")]


class Enrollment(models.Model):
    """Matrícula do aluno (03 §2). No máximo UMA ativa por jogador; as encerradas ficam como histórico contínuo."""

    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="enrollments")
    started_at = models.BigIntegerField()
    ended_at = models.BigIntegerField(null=True, blank=True)
    end_reason = models.CharField(max_length=12, blank=True, default="", choices=[("", "")] + _choices(EnrollmentEnd))

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["player"], condition=Q(ended_at__isnull=True), name="enrollment_one_active_per_player"),
            models.CheckConstraint(condition=Q(ended_at__isnull=True) | Q(ended_at__gte=models.F("started_at")),
                                   name="enrollment_end_after_start"),
            models.CheckConstraint(condition=(Q(ended_at__isnull=True, end_reason="") | (Q(ended_at__isnull=False) & ~Q(end_reason=""))),
                                   name="enrollment_end_reason_iff_ended"),
        ]
        indexes = [models.Index(fields=["school", "ended_at"], name="enrollment_school_active")]


class MaterialMovement(_Immutable):
    """Trilha imutável dos materiais da escola (03 §8-9): entradas por compra e decaimento diário."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="material_movements")
    delta = models.BigIntegerField()
    quantity_after = models.BigIntegerField()
    operation = models.CharField(max_length=10, choices=_choices(MaterialOperation))
    key = models.CharField(max_length=160, unique=True)
    reference_kind = models.CharField(max_length=40)
    reference_id = models.CharField(max_length=120)
    origin = models.CharField(max_length=60)
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=~Q(delta=0), name="materialmovement_delta_nonzero"),
            models.CheckConstraint(condition=Q(quantity_after__gte=0), name="materialmovement_after_non_negative"),
        ]
        indexes = [models.Index(fields=["school", "at"], name="materialmovement_school_at")]


class QualityDay(_Immutable):
    """
    Qualidade da escola num dia (03 §7, §12): Qualidade Base (retrato dos materiais do ciclo ANTERIOR) + bônus dos professores do
    dia anterior. Uma linha por escola e dia de competência; imutável.
    """

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="quality_days")
    day = models.IntegerField()
    materials_snapshot = models.BigIntegerField()
    base_quality = models.DecimalField(max_digits=32, decimal_places=6)
    teacher_bonus = models.DecimalField(max_digits=32, decimal_places=6, default=0)
    quality = models.DecimalField(max_digits=32, decimal_places=6)
    explained = models.JSONField(default=dict, blank=True)
    computed_at = models.BigIntegerField()

    class Meta:
        ordering = ["day", "school_id"]
        constraints = [models.UniqueConstraint(fields=["school", "day"], name="qualityday_unique")]


class CourseEnrollment(models.Model):
    """Curso universitário de um jogador (03 §17-22): uma linha por curso, para sempre; `seconds` é o tempo já cumprido antes de `active_since`. Um só em andamento por jogador."""

    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="courses")
    course = models.CharField(max_length=30)
    first_enrolled_at = models.BigIntegerField()
    seconds = models.BigIntegerField(default=0)
    active_since = models.BigIntegerField(null=True, blank=True)
    city = models.ForeignKey("geography.City", null=True, blank=True, on_delete=models.PROTECT, related_name="+")          # a universidade: a da cidade onde se matriculou
    price_cents = models.BigIntegerField(default=0)                                                                    # pago uma vez, na primeira matrícula

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["player", "course"], name="course_once_per_player"),
                       models.UniqueConstraint(fields=["player"], condition=Q(active_since__isnull=False), name="course_one_active_per_player"),
                       models.CheckConstraint(condition=Q(seconds__gte=0), name="course_seconds_non_negative")]


class Diploma(_Immutable):
    """Diploma permanente (03 §23)."""

    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="diplomas")
    course = models.CharField(max_length=30)
    at = models.BigIntegerField()
    scenario = models.CharField(max_length=80, blank=True, default="")       # formação anterior ao início do jogo, dada pelo cenário (P-16); vazio = cursou

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["player", "course"], name="diploma_once_per_course")]


class CoursePrice(_Immutable):
    """O preço que um Prefeito fixou para um curso da universidade da cidade (P-08). Só se acrescenta: o último vale."""

    city = models.ForeignKey("geography.City", on_delete=models.PROTECT, related_name="course_prices")
    course = models.CharField(max_length=30)
    price_cents = models.BigIntegerField()
    set_by = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=Q(price_cents__gte=0), name="courseprice_non_negative")]


class StaffPosition(models.Model):
    """Cargo na escola pública (03 §5.1, §10): o Diretor nomeado e os professores contratados. O salário é o de cada Trabalhar, como nas empresas."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="staff")
    kind = models.CharField(max_length=10, choices=_choices(StaffKind))
    salary = models.BigIntegerField()
    status = models.CharField(max_length=8, choices=_choices(StaffStatus))
    holder = models.ForeignKey("players.Player", null=True, blank=True, on_delete=models.PROTECT, related_name="school_positions")
    opened_by = models.BigIntegerField()
    opened_at = models.BigIntegerField()
    filled_at = models.BigIntegerField(null=True, blank=True)
    closed_at = models.BigIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["holder"], condition=Q(status="filled"), name="school_staff_one_job"),
                       models.UniqueConstraint(fields=["school"], condition=Q(kind="director", status="filled"), name="school_one_director"),
                       models.CheckConstraint(condition=Q(salary__gt=0), name="school_staff_salary_positive"),
                       models.CheckConstraint(condition=~Q(status="filled") | Q(holder__isnull=False, filled_at__isnull=False), name="school_staff_filled_has_holder")]
        indexes = [models.Index(fields=["school", "status"], name="school_staff_by_school")]


class SchoolBudget(_Immutable):
    """Quanto o Prefeito deixa uma escola pública gastar num ciclo de 30 dias (P-10; mandato de 2026-12-27, 4.1). Só se acrescenta: no ciclo vale a última linha dele ou, sem ela, a do ciclo anterior."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="budgets")
    period = models.IntegerField()
    amount_cents = models.BigIntegerField()
    set_by = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=Q(amount_cents__gte=0), name="schoolbudget_non_negative")]
        indexes = [models.Index(fields=["school", "period"], name="schoolbudget_by_school")]


class SchoolTuition(_Immutable):
    """A mensalidade diária que o Dono da escola particular fixou (03 §6.1). A última vale."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="tuitions")
    daily_cents = models.BigIntegerField()
    set_by = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=Q(daily_cents__gt=0), name="schooltuition_positive")]


class TuitionPayment(_Immutable):
    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="tuition_payments")
    competence_day = models.IntegerField()
    amount_cents = models.BigIntegerField()
    ledger_key = models.CharField(max_length=200, unique=True)
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["player", "school", "competence_day"], name="tuition_once_a_day")]


class SchoolExpansion(models.Model):
    """Obra que leva a escola à estrela seguinte (4.9). O preço fica reservado na conta de quem paga até a obra acabar."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="expansions")
    to_stars = models.PositiveSmallIntegerField()
    price_cents = models.BigIntegerField()
    payer_account = models.ForeignKey("ledger.Account", on_delete=models.PROTECT, related_name="+")
    hold = models.ForeignKey("ledger.Hold", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=10, choices=[(s, s) for s in ("open", "building", "completed", "cancelled", "failed")])
    quality_average = models.DecimalField(max_digits=20, decimal_places=2)
    company = models.ForeignKey("companies.Company", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    job = models.OneToOneField("companies.ConstructionJob", null=True, blank=True, on_delete=models.PROTECT, related_name="school_expansion")
    opened_by = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    opened_at = models.BigIntegerField()
    deadline_at = models.BigIntegerField(null=True, blank=True)
    closed_at = models.BigIntegerField(null=True, blank=True)
    related_to_ruler = models.BooleanField(null=True, blank=True)
    ledger_key = models.CharField(max_length=120, blank=True, default="")

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["school"], condition=Q(status__in=("open", "building")), name="schoolexpansion_one_running")]


class SchoolPurchase(_Immutable):
    """Materiais que o Diretor comprou com o orçamento da escola."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="purchases")
    quantity = models.BigIntegerField()
    total_cents = models.BigIntegerField()
    ledger_key = models.CharField(max_length=200, unique=True)
    bought_by = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    competence_day = models.IntegerField()
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["school", "competence_day"], name="schoolpurchase_by_day")]


class StaffSalaryChange(_Immutable):
    position = models.ForeignKey(StaffPosition, on_delete=models.PROTECT, related_name="salary_changes")
    old_cents = models.BigIntegerField()
    new_cents = models.BigIntegerField()
    by = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]


class StaffApplication(models.Model):
    position = models.ForeignKey(StaffPosition, on_delete=models.PROTECT, related_name="applications")
    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    pending = models.BooleanField(default=True)
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["position", "player"], condition=Q(pending=True), name="school_application_once")]


class TeacherWork(_Immutable):
    """Um Trabalhar na escola: o salário pago e, para o professor, o bônus que vale no dia seguinte (03 §10-12)."""

    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    position = models.ForeignKey(StaffPosition, null=True, blank=True, on_delete=models.PROTECT, related_name="works")          # nulo: professor de escola particular, empregado da empresa
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="works")
    sequence = models.PositiveIntegerField()
    competence_day = models.IntegerField()
    contribution = models.DecimalField(max_digits=20, decimal_places=6)
    due = models.BigIntegerField()
    request_key = models.CharField(max_length=120, unique=True)
    at = models.BigIntegerField()
    explained = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["player", "sequence"], name="teacherwork_sequence")]
        indexes = [models.Index(fields=["school", "competence_day"], name="teacherwork_school_day")]
