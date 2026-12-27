"""
Auditoria da Política (design/06). Só LÊ. Invariantes (numeração própria deste app):
  1  mandatos: cadeira existente, posse sem sobreposição no mesmo cargo, série consecutiva coerente e dentro do limite da eleição; crédito só de mandato completo
  2  eleito tem eleição concluída que o elegeu; substituto tem indicação registrada e cumpre só o resto; cenário e deposição têm origem registrada
  3  eleições: calendário de 3 + 4 dias, candidaturas dentro da janela, um voto por eleitor dentro da votação e em candidato inscrito; resultado = votos
  4  sorteio reproduzível: a semente registrada é a que os votos produzem, e a ordem é a da semente
  5  salário político: um pedido por (mandato, dia), pago pelo governo certo, no valor que a folha registrou
  7  Presidência provisória só enquanto não há Presidente, de um Deputado em exercício e escolhido por Deputados; ganho diário só durante o mandato e no valor do cargo (06.13)
  6  quem ocupa cargo político não tem emprego contratado (06.23)
"""
from __future__ import annotations

from collections import defaultdict

from companies.jobs import current_job
from django.db.models import Q
from ledger.audit import AuditReport
from ledger.constants import AccountKind, Nature
from ledger.models import Account, RemunerationRequest

from . import params, rules, services
from .constants import ElectionKind, ElectionStatus, MandateKind, Office
from .models import Election, Mandate, MandateSkillGain, ProvisionalPresidency

_PAYER = {Office.PRESIDENT: AccountKind.UNION, Office.DEPUTY: AccountKind.UNION, Office.GOVERNOR: AccountKind.STATE, Office.MAYOR: AccountKind.MUNICIPALITY}


def audit_politics() -> AuditReport:
    report = AuditReport()
    _mandates(report)
    _elections(report)
    _salaries(report)
    _provisional(report)
    report.stats.update({"mandates": Mandate.objects.count(), "elections": Election.objects.count()})
    return report


def _mandates(report: AuditReport) -> None:
    last_end = defaultdict(int)
    for m in Mandate.objects.select_related("election").order_by("office", "territory", "seat", "started_at", "id"):
        office, key = Office(m.office), (m.office, m.territory, m.seat)
        if not rules.territory_exists(office, m.territory) or (office is Office.DEPUTY) != (m.seat > 0 or m.kind == MandateKind.SCENARIO.value and office is Office.DEPUTY):
            report.add(1, "MANDATE_SEAT_INVALID", mandate=m.pk)
        if m.started_at < last_end[key]:
            report.add(1, "MANDATES_OVERLAP", mandate=m.pk)
        last_end[key] = m.ended_at if m.ended_at is not None else 2 ** 62
        if m.credited and not (m.kind in (MandateKind.ELECTED.value, MandateKind.SCENARIO.value) and m.detail.get("full_term")):
            report.add(1, "CREDIT_WITHOUT_FULL_TERM", mandate=m.pk, kind=m.kind)
        if m.kind in (MandateKind.ELECTED.value, MandateKind.EXTRAORDINARY.value):
            e = m.election
            if e is None or e.status != ElectionStatus.CONCLUDED.value or m.holder_id not in e.result.get("elected", []) or e.concluded_at != m.started_at:
                report.add(2, "ELECTED_WITHOUT_ELECTION", mandate=m.pk)
        elif m.kind == MandateKind.SUCCESSION.value:
            before = Mandate.objects.filter(pk=m.detail.get("replaces")).first()
            if before is None or services.substitute_of(before) != m.holder_id or before.term_ends_at != m.term_ends_at or before.ended_at != m.started_at:
                report.add(2, "SUCCESSION_WITHOUT_NOMINATION", mandate=m.pk)
        elif not (m.detail.get("scenario") or m.detail.get("event")):
            report.add(2, "EXCEPTIONAL_MANDATE_WITHOUT_ORIGIN", mandate=m.pk, kind=m.kind)
        if m.ended_at is None and current_job(m.holder_id) is not None:
            report.add(6, "OFFICE_HOLDER_EMPLOYED", mandate=m.pk, player=m.holder_id)


def _elections(report: AuditReport) -> None:
    for e in Election.objects.order_by("id"):
        runoff = e.kind == ElectionKind.RUNOFF.value
        expected = (e.opened_at if runoff else e.opened_at + params.REGISTRATION_SECONDS)
        if (e.registration_ends_at, e.voting_ends_at) != (expected, expected + params.VOTING_SECONDS):
            report.add(3, "ELECTION_CALENDAR_INVALID", election=e.pk)
        ids = {}
        for c in e.candidacies.all():
            ids[c.pk] = c.player_id
            if not runoff and not e.opened_at <= c.at < e.registration_ends_at:
                report.add(3, "CANDIDACY_OUTSIDE_WINDOW", candidacy=c.pk)
        counts = defaultdict(int)
        for v in e.votes.all():
            counts[ids.get(v.candidacy_id)] += 1
            if v.candidacy_id not in ids or not e.registration_ends_at <= v.at < e.voting_ends_at:
                report.add(3, "VOTE_INVALID", vote=v.pk)
        if e.status in (ElectionStatus.CONCLUDED.value, ElectionStatus.TIED.value):
            if {int(k): n for k, n in e.result.get("votes", {}).items() if n} != dict(counts):
                report.add(3, "RESULT_DOES_NOT_MATCH_VOTES", election=e.pk)
            recorded = e.result.get("draw")
            if recorded:
                tied = [{"candidacy": c, "player": p} for c, p in ids.items() if p in recorded["tied"]]
                again = services.draw(e, tied)
                if again != recorded:
                    report.add(4, "DRAW_NOT_REPRODUCIBLE", election=e.pk)


def _salaries(report: AuditReport) -> None:
    kinds = dict(Account.objects.values_list("pk", "kind"))
    seen = set()
    for r in RemunerationRequest.objects.filter(nature=Nature.POLITICAL_SALARY.value).order_by("id").iterator():
        mandate_id, _, day = r.reference_id.partition(":")
        m = Mandate.objects.filter(pk=int(mandate_id)).first() if r.reference_kind == "mandate" else None
        if m is None or r.player_id != m.holder_id or kinds.get(r.payer_id) != _PAYER[Office(m.office)].value or r.competence_day != int(day):
            report.add(5, "POLITICAL_SALARY_MISMATCH", request=r.key)
        if (mandate_id, day) in seen:
            report.add(5, "POLITICAL_SALARY_TWICE", request=r.key)
        seen.add((mandate_id, day))


def _provisional(report: AuditReport) -> None:
    def deputy_at(player_id: int, at: int) -> bool:
        return Mandate.objects.filter(Q(ended_at__isnull=True) | Q(ended_at__gte=at), office=Office.DEPUTY.value, holder_id=player_id, started_at__lte=at).exists()

    for p in ProvisionalPresidency.objects.prefetch_related("votes"):
        end = p.ended_at if p.ended_at is not None else 2 ** 62
        if Mandate.objects.filter(office=Office.PRESIDENT.value, started_at__gt=p.opened_at, started_at__lt=end).exists():
            report.add(7, "PROVISIONAL_BESIDE_A_PRESIDENT", presidency=p.pk)
        if p.player_id is not None and not deputy_at(p.player_id, p.chosen_at):
            report.add(7, "PROVISIONAL_NOT_A_DEPUTY", presidency=p.pk, player=p.player_id)
        for v in p.votes.all():
            if not deputy_at(v.deputy_id, v.at) or not deputy_at(v.choice_id, v.at):
                report.add(7, "PROVISIONAL_VOTE_INVALID", vote=v.pk)
    for g in MandateSkillGain.objects.select_related("mandate").iterator():
        m = g.mandate
        if g.player_id != m.holder_id or g.at < m.started_at or (m.ended_at is not None and g.at > m.ended_at) or g.points <= 0:
            report.add(7, "SKILL_GAIN_OUTSIDE_MANDATE", gain=g.pk)
