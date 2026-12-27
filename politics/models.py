"""
Mandatos, substitutos, eleições, candidaturas e votos (design/06). O histórico é público e permanente (06.30): mandato não se apaga, encerra-se.

`territory`: 0 para o país (Presidente, Deputados), id do Estado (Governador) ou da cidade (Prefeito). `seat`: 0 nos cargos executivos; na Câmara, a cadeira.
"""
from django.db import models
from django.db.models import Q

from budget.constants import Level

from .constants import ElectionKind, ElectionStatus, EndReason, MandateKind, Office


def _choices(enum_cls):
    return [(m.value, m.name) for m in enum_cls]


class PoliticsImmutableError(Exception):
    code = "POLITICS_IMMUTABLE"


class _Immutable(models.Model):
    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PoliticsImmutableError(f"{type(self).__name__} é imutável")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PoliticsImmutableError(f"{type(self).__name__} é imutável")


class Mandate(models.Model):
    """
    Um período de posse. `term_ends_at` é o fim ESTATUTÁRIO; o titular segue no cargo até a posse do sucessor (06.6), então `ended_at` pode ser depois dele.
    `credited`: concluiu um mandato estatutário completo por eleição (06.3): é o que vale como experiência.
    """

    office = models.CharField(max_length=10, choices=_choices(Office))
    territory = models.BigIntegerField(default=0)
    seat = models.PositiveIntegerField(default=0)
    holder = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="mandates")
    kind = models.CharField(max_length=14, choices=_choices(MandateKind))
    started_at = models.BigIntegerField()
    term_ends_at = models.BigIntegerField()
    ended_at = models.BigIntegerField(null=True, blank=True)
    end_reason = models.CharField(max_length=18, choices=_choices(EndReason), blank=True, default="")
    consecutive = models.PositiveIntegerField()                # nº deste mandato na série consecutiva do jogador no cargo e território
    credited = models.BooleanField(default=False)
    election = models.ForeignKey("Election", null=True, blank=True, on_delete=models.PROTECT, related_name="mandates")
    last_played_at = models.BigIntegerField(null=True, blank=True)        # última ação de jogo (de qualquer tipo) desde a posse; precisão de uma hora (06.27)
    detail = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["holder"], condition=Q(ended_at__isnull=True), name="mandate_one_office_per_player"),          # 06.2
            models.UniqueConstraint(fields=["office", "territory", "seat"], condition=Q(ended_at__isnull=True), name="mandate_one_holder_per_seat"),
            models.CheckConstraint(condition=Q(ended_at__isnull=True, end_reason="") | (Q(ended_at__isnull=False) & ~Q(end_reason="")), name="mandate_end_has_reason"),
            models.CheckConstraint(condition=Q(term_ends_at__gt=models.F("started_at")), name="mandate_term_positive"),
        ]
        indexes = [models.Index(fields=["office", "territory", "ended_at"], name="mandate_office_open")]


class PoliticalAct(_Immutable):
    """Um ato relevante do cargo (06.27; `activity`). `fingerprint`: a decisão tomada; repetida na janela, não vira outro ato."""

    mandate = models.ForeignKey(Mandate, on_delete=models.PROTECT, related_name="acts")
    action = models.CharField(max_length=40)
    fingerprint = models.CharField(max_length=40)
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["mandate", "fingerprint", "at"], name="politicalact_by_decision"), models.Index(fields=["mandate", "at"], name="politicalact_by_time")]


class MandateWarning(_Immutable):
    """Aviso de inatividade ao titular (3º e 5º dia sem ato relevante)."""

    mandate = models.ForeignKey(Mandate, on_delete=models.PROTECT, related_name="warnings")
    days = models.PositiveSmallIntegerField()
    neglected = models.JSONField(default=list, blank=True)
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]


class MandateSkillGain(_Immutable):
    """O ganho diário de Inteligência e Carisma de quem governa (06.13): um por jogador e dia."""

    mandate = models.ForeignKey(Mandate, on_delete=models.PROTECT, related_name="skill_gains")
    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    competence_day = models.IntegerField()
    points = models.DecimalField(max_digits=6, decimal_places=2)
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["player", "competence_day"], name="mandateskillgain_once_a_day")]


class ProvisionalPresidency(models.Model):
    """Presidência vaga sem sucessor: a escolha da Câmara e o Deputado que responde pelo essencial até um Presidente tomar posse (`provisional`)."""

    player = models.ForeignKey("players.Player", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    opened_at = models.BigIntegerField()
    chosen_at = models.BigIntegerField(null=True, blank=True)
    ended_at = models.BigIntegerField(null=True, blank=True)
    how = models.CharField(max_length=80, blank=True, default="")          # majority | most_votes | draw:<semente>
    votes_cast = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["id"]


class ProvisionalVote(_Immutable):
    presidency = models.ForeignKey(ProvisionalPresidency, on_delete=models.PROTECT, related_name="votes")
    deputy = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    choice = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["presidency", "deputy"], name="provisionalvote_once")]


class SubstituteNomination(_Immutable):
    """06.24: cada titular indica o seu; a última indicação vale e o histórico fica. `player` nulo = retirou a indicação."""

    mandate = models.ForeignKey(Mandate, on_delete=models.PROTECT, related_name="nominations")
    player = models.ForeignKey("players.Player", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]


class Election(models.Model):
    """Uma janela eleitoral. `rules` congela, na abertura, os parâmetros legais que valem para ela (06.9: sem retroatividade)."""

    office = models.CharField(max_length=10, choices=_choices(Office))
    territory = models.BigIntegerField(default=0)
    kind = models.CharField(max_length=14, choices=_choices(ElectionKind))
    seats = models.PositiveIntegerField()
    seat_numbers = models.JSONField(default=list)              # cadeiras em disputa (06.19); executivo: [0]
    status = models.CharField(max_length=14, choices=_choices(ElectionStatus), default=ElectionStatus.REGISTRATION.value)
    opened_at = models.BigIntegerField()
    registration_ends_at = models.BigIntegerField()
    voting_ends_at = models.BigIntegerField()
    term_ends_at = models.BigIntegerField(null=True, blank=True)       # extraordinária: fim do mandato original; regular: nulo (mandato novo completo)
    rules = models.JSONField(default=dict)
    previous = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="next_rounds")
    concluded_at = models.BigIntegerField(null=True, blank=True)
    result = models.JSONField(default=dict, blank=True)        # votos, empatados, semente do sorteio e eleitos

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["office", "territory"], condition=Q(status__in=("registration", "voting"), kind__in=("regular", "runoff")),
                                    name="election_one_regular_open"),
            models.CheckConstraint(condition=Q(seats__gt=0), name="election_seats_positive"),
        ]
        indexes = [models.Index(fields=["status", "registration_ends_at"], name="election_status_reg"),
                   models.Index(fields=["status", "voting_ends_at"], name="election_status_vote")]


class Candidacy(_Immutable):
    election = models.ForeignKey(Election, on_delete=models.PROTECT, related_name="candidacies")
    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="candidacies")
    at = models.BigIntegerField()
    explained = models.JSONField(default=dict, blank=True)     # requisitos conferidos na inscrição (20)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["election", "player"], name="candidacy_unique_player")]


class Vote(_Immutable):
    """06.7: um voto por jogador e eleição, individual e definitivo. A contagem é pública; a escolha de cada um, não (só a auditoria a lê)."""

    election = models.ForeignKey(Election, on_delete=models.PROTECT, related_name="votes")
    voter = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="votes")
    candidacy = models.ForeignKey(Candidacy, on_delete=models.PROTECT, related_name="votes")
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["election", "voter"], name="vote_one_per_election")]


class ServiceCredit(_Immutable):
    """06.3: crédito EXPLÍCITO de mandatos concluídos dado pelo cenário de teste a uma conta designada. Excepcional, registrado e auditável."""

    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="service_credits")
    office = models.CharField(max_length=10, choices=_choices(Office))
    terms = models.PositiveIntegerField()
    scenario = models.CharField(max_length=60)
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=Q(terms__gt=0) & ~Q(scenario=""), name="servicecredit_valid")]


class GovernmentSeat(models.Model):
    """A sede de um governo (`10`, locais institucionais; D-15): o lote onde se está para se candidatar. Escolhida uma vez; não se compra nem se vende."""

    level = models.CharField(max_length=12, choices=_choices(Level))
    territory = models.BigIntegerField()                    # 0 = União
    lot = models.ForeignKey("geography.Lot", on_delete=models.PROTECT, related_name="government_seats")
    since = models.BigIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["level", "territory"], name="government_seat_one_per_government")]
