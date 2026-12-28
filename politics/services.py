"""
Mandatos, sucessão e eleições (design/06). O calendário anda sozinho no tick de 10 minutos do mundo, pelo instante DEVIDO de cada passo (não pelo do tick):

  mandato termina ─▶ janela de 7 dias: 3 de candidatura + 4 de votação (06.6) ─▶ posse. O titular fica no cargo até a posse do sucessor.
  um candidato ─▶ eleito ao fim da inscrição, sem votação. Nenhum ─▶ o titular fica e outra janela abre na hora.
  empate ─▶ sorteio com semente registrada; Presidente: nova votação só entre os empatados (06.8).
  cargo perdido (renúncia, AFK, outro cargo) ─▶ o substituto indicado cumpre o RESTO do mandato; sem substituto apto ─▶ eleição extraordinária (06.24, 06.26).
  cargo sem titular e sem eleição aberta ─▶ abre uma janela regular; até lá fica VAGO (sem interino, sem NPC).

Ninguém é nomeado por este módulo além do que o design prevê. Um governo já em exercício no início do cenário entra por `seed_mandate` (09 §37), explícito e auditável.

PROTOCOLO: jogadores envolvidos em ordem crescente → empresa (fim do emprego) → contas. A eleição é travada depois dos jogadores.
"""
from __future__ import annotations

import hashlib
from typing import Callable, Any, Dict, Iterable, List, Optional, Tuple

from django.db import transaction
from django.db.models import Count

from budget import authority as budget_authority
from budget.constants import Level
from companies import jobs
from core import clock as game_clock
from core.readscope import memo
from core.prepared import prepared
from core import ticks
from core.timeline import TickKind
from geography.models import City, State
from history import news
from history.constants import Office as NewsOffice
from ledger import remuneration
from ledger import services as ledger
from ledger.constants import AccountKind, Nature, Policy
from ledger.models import RemunerationRequest
from ledger.money import competence_day_of
from legislation import authority as legislation_authority
from players.models import Player
from players.services import ActionResult
from rankings.records import record_presidential_result

from . import params, rules, seats
from .constants import NORMAL_LOSS, ElectionKind, ElectionStatus, EndReason, MandateKind, Office
from .models import Candidacy, Election, Mandate, ProvisionalPresidency, ServiceCredit, SubstituteNomination, Vote
from .rules import refuse

CALENDAR_TICK, SALARY_TICK, PROVIDER = "politics_calendar", "politics_salaries", "politics"
MAX_STEPS = 10_000                                  # técnico: trava contra laço no avanço do calendário


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@memo
def _exists(player_id: Any) -> bool:
    return _is_int(player_id) and bool(_player_pk(player_id))


@prepared
def _player_pk(player_id):
    return Player.objects.filter(pk=player_id).values_list("pk")


def _lock_players(ids: Iterable[int]) -> None:
    list(Player.objects.select_for_update().filter(pk__in=sorted(set(ids))).order_by("pk"))


def _office(value: Any) -> Optional[Office]:
    try:
        return Office(value)
    except ValueError:
        return None


# --- posse e perda do cargo ---------------------------------------------------------------------------------------------------------

def substitute_of(mandate: Mandate) -> Optional[int]:
    return mandate.nominations.order_by("-id").values_list("player_id", flat=True).first()


def _open_mandates_of(player_ids: Iterable[int]) -> List[Mandate]:
    return list(Mandate.objects.filter(holder_id__in=list(player_ids), ended_at__isnull=True))


def _involved(player_ids: Iterable[int]) -> set:
    """Quem mais pode ser tocado se estas pessoas assumirem: o substituto do cargo que cada uma deixa (06.24, regra 5)."""
    out = set(player_ids)
    out |= {s for s in (substitute_of(m) for m in _open_mandates_of(player_ids)) if s is not None}
    return out


def _end(mandate: Mandate, reason: EndReason, at: int) -> None:
    mandate.ended_at, mandate.end_reason = at, reason.value
    mandate.save(update_fields=["ended_at", "end_reason"])


_office_taken_hooks: Dict[str, Callable[[int, int], None]] = {}


def register_office_taken_hook(name: str, fn: Callable[[int, int], None]) -> None:
    """Outro sistema reage à posse (o militar deixa o Exército, 19 §19.1). Roda na mesma transação, com o jogador travado."""
    if name in _office_taken_hooks:
        raise ValueError(f"hook de posse duplicado: {name}")
    _office_taken_hooks[name] = fn


def _take_office(player_id: int, office: Office, territory: int, seat: int, kind: MandateKind, at: int, term_ends_at: int, *, election: Optional[Election] = None,
                 full_term: bool = False, **detail) -> Mandate:
    """Posse. Quem já ocupava outro cargo o deixa (regra 5) e o emprego contratado acaba (06.23). Quem chama já travou os jogadores."""
    previous = Mandate.objects.filter(holder_id=player_id, ended_at__isnull=True).first()
    if previous is not None:
        _lose(previous, EndReason.OTHER_OFFICE, at)
    left_job = jobs.leave_for_office(player_id, at)
    if office is Office.PRESIDENT:                                        # a provisória acaba na posse, não no próximo passo do calendário (a posse pode vir de uma renúncia ou deposição)
        ProvisionalPresidency.objects.filter(ended_at=None).update(ended_at=at)
    for name in sorted(_office_taken_hooks):
        _office_taken_hooks[name](player_id, at)
    return Mandate.objects.create(
        office=office.value, territory=territory, seat=seat, holder_id=player_id, kind=kind.value, started_at=at, term_ends_at=term_ends_at, election=election,
        consecutive=rules.consecutive_if_starting(player_id, office, territory), detail={"full_term": full_term, "left_job": left_job, **detail})


def _lose(mandate: Mandate, reason: EndReason, at: int) -> Optional[Mandate]:
    """
    Perda normal do cargo (06.24): o substituto apto assume pelo resto do mandato; sem ele, ou se quem saiu já era substituto (06.26), eleição extraordinária.
    Mandato já vencido (o titular só esperava o sucessor): a eleição regular está aberta e o cargo fica vago até ela terminar.
    """
    _end(mandate, reason, at)
    if at >= mandate.term_ends_at:
        return None
    office = Office(mandate.office)
    heir = substitute_of(mandate) if mandate.kind != MandateKind.SUCCESSION.value else None
    if heir is not None and Mandate.objects.filter(holder_id=heir, ended_at__isnull=True).exists():
        heir = None                                                       # indisponível: já ocupa um cargo
    if heir is not None and not rules.missing(rules.eligibility(heir, office, mandate.territory, rules.rules_in_force(office), at)):
        return _take_office(heir, office, mandate.territory, mandate.seat, MandateKind.SUCCESSION, at, mandate.term_ends_at, replaces=mandate.pk)
    _open_election(office, mandate.territory, ElectionKind.EXTRAORDINARY, at, seat_numbers=[mandate.seat], term_ends_at=mandate.term_ends_at)
    return None


# --- abertura de eleições --------------------------------------------------------------------------------------------------------------

def _open_election(office: Office, territory: int, kind: ElectionKind, at: int, *, seat_numbers: Optional[List[int]] = None, term_ends_at: Optional[int] = None) -> Election:
    if seat_numbers is None:
        seat_numbers = list(range(1, rules.deputies_seats() + 1)) if office is Office.DEPUTY else [0]
    return Election.objects.create(
        office=office.value, territory=territory, kind=kind.value, seats=len(seat_numbers), seat_numbers=seat_numbers, opened_at=at,
        registration_ends_at=at + params.REGISTRATION_SECONDS, voting_ends_at=at + params.REGISTRATION_SECONDS + params.VOTING_SECONDS, term_ends_at=term_ends_at,
        rules=rules.rules_in_force(office))


def _territories() -> List[Tuple[Office, int]]:
    return ([(Office.PRESIDENT, 0), (Office.DEPUTY, 0)] + [(Office.GOVERNOR, s) for s in State.objects.order_by("pk").values_list("pk", flat=True)]
            + [(Office.MAYOR, c) for c in City.objects.order_by("pk").values_list("pk", flat=True)])


def _credit_finished(at: int) -> None:
    """Mandato estatutário completo, cumprido até o fim: vira experiência (06.3). Deposição, substituição e mandato parcial nunca contam."""
    for m in Mandate.objects.filter(ended_at__isnull=True, credited=False, term_ends_at__lte=at, kind__in=(MandateKind.ELECTED.value, MandateKind.SCENARIO.value)):
        if m.detail.get("full_term"):
            m.credited = True
            m.save(update_fields=["credited"])


def _open_due(at: int) -> int:
    """Abre as janelas regulares: mandato vencido, ou cargo vago sem nenhuma eleição em curso."""
    running = set(Election.objects.filter(status__in=rules.OPEN).values_list("office", "territory", "kind"))
    held: Dict[Tuple[str, int], int] = {}
    for office, territory, ends in Mandate.objects.filter(ended_at__isnull=True).values_list("office", "territory", "term_ends_at"):
        held[(office, territory)] = max(ends, held.get((office, territory), 0))
    opened = 0
    for office, territory in _territories():
        key = (office.value, territory)
        kinds = {k for o, t, k in running if (o, t) == key}
        ends = held.get(key)
        if kinds & {ElectionKind.REGULAR.value, ElectionKind.RUNOFF.value} or (ends is None and kinds) or (ends is not None and ends > at):
            continue
        if office is not Office.DEPUTY and kinds:                         # extraordinária em curso no mesmo cargo: ela já elege o próximo
            continue
        _open_election(office, territory, ElectionKind.REGULAR, at if ends is None else max(ends, _last_window_end(office, territory)))
        opened += 1
    return opened


def _last_window_end(office: Office, territory: int) -> int:
    return Election.objects.filter(office=office.value, territory=territory, concluded_at__isnull=False).order_by("-concluded_at") \
        .values_list("concluded_at", flat=True).first() or 0


# --- candidatura e voto -----------------------------------------------------------------------------------------------------------------

CANDIDACY_KEYS = frozenset({"election"})
VOTE_KEYS = frozenset({"election", "candidate"})
SUBSTITUTE_KEYS = frozenset({"player"})


def _params(target: Any, keys: frozenset) -> bool:
    return isinstance(target, dict) and set(target) == keys


def candidacy_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not _exists(player_id):
        return refuse("PLAYER_NOT_FOUND", player=repr(player_id)[:40])
    if not _params(target, CANDIDACY_KEYS) or not _is_int(target["election"]):
        return refuse("INVALID_PARAMS", expected=sorted(CANDIDACY_KEYS))
    election = Election.objects.filter(pk=target["election"]).first()
    if election is None:
        return refuse("ELECTION_NOT_FOUND", election=target["election"])
    now = game_clock.now() if now is None else now
    if election.status != ElectionStatus.REGISTRATION.value or not election.opened_at <= now < election.registration_ends_at:
        return refuse("REGISTRATION_CLOSED", status=election.status, registration_ends_at=election.registration_ends_at)
    other = rules.open_candidacy(player_id)
    if other is not None:
        return refuse("ALREADY_CANDIDATE", election=other.election_id, office=other.election.office)        # 06.5: uma candidatura por vez
    checks = rules.eligibility(player_id, Office(election.office), election.territory, election.rules, now)
    failed = rules.missing(checks)
    if failed:
        return refuse("NOT_ELIGIBLE", missing=failed, requirements=checks)
    where = seats.presence(player_id, Office(election.office), election.territory, now)                          # 06.5, D-15: presencialmente, na sede do governo do cargo
    return None if where["ok"] else refuse("NOT_AT_GOVERNMENT_SEAT", **where)


def register_candidacy(player_id: Any, target: Any) -> ActionResult:
    """Inscrição de candidatura (06.5). Recusas: ver `candidacy_refusal`. Exige estar na sede do governo do cargo (D-15)."""
    first = candidacy_refusal(player_id, target)
    if first is not None:
        return first
    with transaction.atomic():
        _lock_players([player_id])
        Election.objects.select_for_update().filter(pk=target["election"]).first()
        now = game_clock.now()
        refusal = candidacy_refusal(player_id, target, now)
        if refusal is not None:
            return refusal
        election = Election.objects.get(pk=target["election"])
        checks = rules.eligibility(player_id, Office(election.office), election.territory, election.rules, now)
        row = Candidacy.objects.create(election=election, player_id=player_id, at=now, explained={"requirements": checks})
        return ActionResult(True, "OK", {"candidacy": row.pk, "election": election.pk, "office": election.office, "territory": election.territory,
                                         "voting_starts_at": election.registration_ends_at, "requirements": checks})


def vote_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not _exists(player_id):
        return refuse("PLAYER_NOT_FOUND", player=repr(player_id)[:40])
    if not _params(target, VOTE_KEYS) or not all(_is_int(v) for v in target.values()):
        return refuse("INVALID_PARAMS", expected=sorted(VOTE_KEYS))
    election = Election.objects.filter(pk=target["election"]).first()
    if election is None:
        return refuse("ELECTION_NOT_FOUND", election=target["election"])
    now = game_clock.now() if now is None else now
    if election.status != ElectionStatus.VOTING.value or now >= election.voting_ends_at:
        return refuse("VOTING_CLOSED", status=election.status, voting_ends_at=election.voting_ends_at)
    if not rules.resides_in(player_id, Office(election.office), election.territory):
        return refuse("NOT_A_VOTER_HERE", office=election.office, territory=election.territory)                 # 06.7
    if Vote.objects.filter(election=election, voter_id=player_id).exists():
        return refuse("ALREADY_VOTED", election=election.pk)
    if not Candidacy.objects.filter(election=election, player_id=target["candidate"]).exists():
        return refuse("CANDIDATE_NOT_FOUND", candidate=target["candidate"])
    return None


def vote(player_id: Any, target: Any) -> ActionResult:
    """Um voto por eleição, definitivo (06.7). A contagem fica pública na hora (06.8). Recusas: ver `vote_refusal`."""
    first = vote_refusal(player_id, target)
    if first is not None:
        return first
    with transaction.atomic():
        _lock_players([player_id])
        Election.objects.select_for_update().filter(pk=target["election"]).first()
        now = game_clock.now()
        refusal = vote_refusal(player_id, target, now)
        if refusal is not None:
            return refusal
        candidacy = Candidacy.objects.get(election_id=target["election"], player_id=target["candidate"])
        Vote.objects.create(election_id=target["election"], voter_id=player_id, candidacy=candidacy, at=now)
        return ActionResult(True, "OK", {"election": target["election"], "candidate": target["candidate"]})


# --- substituto e renúncia ----------------------------------------------------------------------------------------------------------------

def substitute_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not _exists(player_id):
        return refuse("PLAYER_NOT_FOUND", player=repr(player_id)[:40])
    if not _params(target, SUBSTITUTE_KEYS) or not (target["player"] is None or _is_int(target["player"])):
        return refuse("INVALID_PARAMS", expected=sorted(SUBSTITUTE_KEYS))
    mandate = rules.mandate_of(player_id)
    if mandate is None:
        return refuse("NO_OFFICE")
    heir = target["player"]
    if heir is None:
        return None if substitute_of(mandate) is not None else refuse("NO_SUBSTITUTE_NAMED")
    if heir == player_id or not _exists(heir):
        return refuse("INVALID_SUBSTITUTE", player=heir)
    if substitute_of(mandate) == heir:
        return refuse("ALREADY_SUBSTITUTE", player=heir)
    office = Office(mandate.office)
    checks = rules.eligibility(heir, office, mandate.territory, rules.rules_in_force(office), game_clock.now() if now is None else now)
    failed = rules.missing(checks)
    return refuse("SUBSTITUTE_NOT_ELIGIBLE", missing=failed, requirements=checks) if failed else None


def name_substitute(player_id: Any, target: Any) -> ActionResult:
    """O titular indica ou troca o seu substituto (06.24), com histórico. `player` nulo retira a indicação."""
    first = substitute_refusal(player_id, target)
    if first is not None:
        return first
    with transaction.atomic():
        _lock_players([player_id])
        refusal = substitute_refusal(player_id, target)
        if refusal is not None:
            return refusal
        mandate = rules.mandate_of(player_id)
        SubstituteNomination.objects.create(mandate=mandate, player_id=target["player"], at=game_clock.now())
        return ActionResult(True, "OK", {"mandate": mandate.pk, "office": mandate.office, "substitute": target["player"]})


def resign_refusal(player_id: Any) -> Optional[ActionResult]:
    if not _exists(player_id):
        return refuse("PLAYER_NOT_FOUND", player=repr(player_id)[:40])
    return None if rules.mandate_of(player_id) is not None else refuse("NO_OFFICE")


def resign(player_id: Any) -> ActionResult:
    """Renúncia: sucessão normal (06.24). Salário já devido continua devido (24 §24.9)."""
    first = resign_refusal(player_id)
    if first is not None:
        return first
    with transaction.atomic():
        _lock_players(_involved([player_id]))
        mandate = rules.mandate_of(player_id)
        if mandate is None:
            return refuse("NO_OFFICE")
        heir = _lose(mandate, EndReason.RESIGNED, game_clock.now())
        return ActionResult(True, "OK", {"office": mandate.office, "territory": mandate.territory, "successor": None if heir is None else heir.holder_id})


# --- apuração ---------------------------------------------------------------------------------------------------------------------------------

def tally(election: Election) -> List[Dict[str, Any]]:
    """Apuração pública, contínua (06.8): candidatos do mais ao menos votado; empate em ordem de inscrição (não decide nada)."""
    rows = Candidacy.objects.filter(election=election).annotate(n=Count("votes")).order_by("-n", "id")
    return [{"candidacy": c.pk, "player": c.player_id, "votes": c.n} for c in rows]


def draw(election: Election, tied: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Sorteio auditável (06.8). A semente é o resumo criptográfico de TODOS os votos da eleição (ninguém a conhece antes do fim e qualquer auditor a recalcula);
    a ordem é a dos resumos de semente + candidatura.
    """
    material = "|".join(f"{v}:{c}:{at}" for v, c, at in Vote.objects.filter(election=election).order_by("id").values_list("voter_id", "candidacy_id", "at"))
    seed = hashlib.sha256(f"{election.pk}|{election.voting_ends_at}|{material}".encode()).hexdigest()
    order = sorted(tied, key=lambda r: hashlib.sha256(f"{seed}:{r['candidacy']}".encode()).hexdigest())
    return {"seed": seed, "tied": sorted(r["player"] for r in tied), "order": [r["player"] for r in order]}


def _decide(election: Election) -> Tuple[List[int], Dict[str, Any], List[Dict[str, Any]]]:
    """(eleitos, resultado, empatados que exigem nova votação)."""
    board = tally(election)
    result: Dict[str, Any] = {"votes": {str(r["player"]): r["votes"] for r in board}, "total": sum(r["votes"] for r in board)}
    if len(board) <= election.seats:
        return [r["player"] for r in board], result, []
    cut = board[election.seats - 1]["votes"]
    safe, tied = [r for r in board if r["votes"] > cut], [r for r in board if r["votes"] == cut]
    left = election.seats - len(safe)
    if len(tied) > left:
        if election.office == Office.PRESIDENT.value:
            return [], result, tied
        result["draw"] = draw(election, tied)
        return [r["player"] for r in safe] + result["draw"]["order"][:left], result, []
    return [r["player"] for r in safe + tied], result, []


def _jurisdiction(office: Office, territory: int) -> Optional[str]:
    if office is Office.GOVERNOR:
        return State.objects.values_list("name", flat=True).get(pk=territory)
    return City.objects.values_list("name", flat=True).get(pk=territory) if office is Office.MAYOR else None


def _conclude(election_id: int, at: int) -> None:
    """Encerra a eleição no instante `at` e dá posse aos eleitos."""
    election = Election.objects.get(pk=election_id)
    office, territory = Office(election.office), election.territory
    winners, result, runoff = _decide(election)
    with transaction.atomic():
        incumbents = list(Mandate.objects.filter(office=office.value, territory=territory, ended_at__isnull=True))
        _lock_players(_involved(winners) | {m.holder_id for m in incumbents})
        election = Election.objects.select_for_update().get(pk=election_id)
        election.concluded_at, election.result = at, {**result, "elected": winners}
        if runoff:
            election.status = ElectionStatus.TIED.value
            election.save()
            nxt = Election.objects.create(
                office=office.value, territory=territory, kind=ElectionKind.RUNOFF.value, seats=1, seat_numbers=[0], status=ElectionStatus.VOTING.value, opened_at=at,
                registration_ends_at=at, voting_ends_at=at + params.VOTING_SECONDS, term_ends_at=election.term_ends_at, rules=election.rules, previous=election)
            for row in sorted(runoff, key=lambda r: r["candidacy"]):
                Candidacy.objects.create(election=nxt, player_id=row["player"], at=at, explained={"runoff_of": election.pk})
            return
        if not winners:
            election.status = ElectionStatus.NO_CANDIDATES.value              # 06.6: o titular fica e outra janela abre imediatamente
            election.save()
            _open_election(office, territory, ElectionKind(election.kind), at, seat_numbers=None if election.kind == ElectionKind.REGULAR.value else election.seat_numbers,
                           term_ends_at=election.term_ends_at)
            return
        election.status = ElectionStatus.CONCLUDED.value
        election.save()
        remainder = election.term_ends_at is not None and election.term_ends_at > at
        if election.term_ends_at is not None and not remainder and office is Office.DEPUTY:
            return                                                            # a legislatura acabou durante a extraordinária: vale a eleição regular da Câmara
        seats = election.seat_numbers
        for mandate in incumbents:
            if mandate.seat in seats or (office is Office.DEPUTY and election.kind == ElectionKind.REGULAR.value):
                _end(mandate, EndReason.COMPLETED, at)
        ends = election.term_ends_at if remainder else rules.add_months(at, election.rules["term_months"])
        kind = MandateKind.EXTRAORDINARY if remainder else MandateKind.ELECTED
        for seat, player_id in zip(seats, winners):
            _take_office(player_id, office, territory, seat, kind, at, ends, election=election, full_term=not remainder)
        _publish(election, office, territory, winners, result, at)


def _publish(election: Election, office: Office, territory: int, winners: List[int], result: Dict[str, Any], at: int) -> None:
    if office is Office.DEPUTY:
        if election.kind == ElectionKind.REGULAR.value:
            news.chamber_elected(election.pk, len(winners), at)
        return
    winner = winners[0]
    name = Player.objects.select_related("user").get(pk=winner).user.username
    votes = result["votes"].get(str(winner), 0)
    place = _jurisdiction(office, territory)
    if votes:
        news.election_concluded(NewsOffice(office.value), election.pk, name, votes, result["total"], at, place)
        if office is Office.PRESIDENT:
            record_presidential_result(winner, str(election.pk), votes, result["total"], at)                 # 14 §14.4.4
    else:
        news.election_unopposed(NewsOffice(office.value), election.pk, name, at, place)


# --- calendário --------------------------------------------------------------------------------------------------------------------------------

def _next_step(at: int) -> Optional[Tuple[int, int]]:
    """(instante devido, eleição) do passo mais antigo já vencido até `at`."""
    due = [(e.registration_ends_at, e.pk) for e in Election.objects.filter(status=ElectionStatus.REGISTRATION.value, registration_ends_at__lte=at)]
    due += [(e.voting_ends_at, e.pk) for e in Election.objects.filter(status=ElectionStatus.VOTING.value, voting_ends_at__lte=at)]
    return min(due) if due else None


def advance(at: int) -> int:
    """Avança o calendário eleitoral até `at`, na ordem dos instantes devidos. Idempotente. Devolve quantos passos deu."""
    steps = 0
    for _ in range(MAX_STEPS):
        step = _next_step(at)
        if step is None:
            _credit_finished(at)
            opened = _open_due(at)
            steps += opened
            if not opened or _next_step(at) is None:
                return steps
            continue
        due, election_id = step
        _credit_finished(due)
        election = Election.objects.get(pk=election_id)
        if election.status == ElectionStatus.REGISTRATION.value and election.candidacies.count() >= 2:
            Election.objects.filter(pk=election_id).update(status=ElectionStatus.VOTING.value)
        else:
            _conclude(election_id, due)
        steps += 1
    raise RuntimeError("calendário eleitoral não convergiu")


# --- salário político (06.11; 11 §11.2.3) --------------------------------------------------------------------------------------------------------

def _payer(office: Office, territory: int) -> int:
    if office is Office.GOVERNOR:
        return ledger.get_or_create_account(AccountKind.STATE, territory).pk
    if office is Office.MAYOR:
        return ledger.get_or_create_account(AccountKind.MUNICIPALITY, territory).pk
    return ledger.union_account().pk


def pay_salaries(at: int) -> Dict[str, Any]:
    """Um dia de salário de cada cargo ocupado na virada do dia. Sem caixa vira obrigação pendente do governo pagador. Idempotente por (mandato, dia)."""
    from companies import legal, payroll
    payroll.ensure_limits_provider()
    day, keys = competence_day_of(at), []
    for m in Mandate.objects.filter(ended_at__isnull=True, started_at__lt=at).order_by("id"):
        office = Office(m.office)
        due = rules.salary_of(office)
        if due <= 0:
            continue                                                          # salário mínimo zero por lei: não há o que pagar
        key = f"political_salary:{m.pk}:{day}"
        done = remuneration.submit_remuneration(
            key=key, player_id=m.holder_id, payer_id=_payer(office, m.territory), nature=Nature.POLITICAL_SALARY, due=due, earned_at=at, policy=Policy.PENDING,
            reference_kind="mandate", reference_id=f"{m.pk}:{day}", tax_rate=legal.income_tax_rate(), competence_day=day)
        if not done.ok:
            raise RuntimeError(f"salário político do mandato {m.pk}: {done.code} {done.detail}")
        keys.append(key)
    if not keys:
        return {"day": day, "count": 0}
    paid = remuneration.liquidate_remuneration(batch=f"political_salaries:{day}", at=at, keys=keys)
    if not paid.ok:
        raise RuntimeError(f"folha política do dia {day}: {paid.code} {paid.detail}")
    return {"day": day, "count": paid.detail["count"]}


def political_due(player_id: int, day: int) -> int:
    """`P_dia` (11 §11.1.0). A folha política nasce na virada do dia, antes de qualquer outra remuneração dele, então o pedido já existe."""
    return sum(due for due, in _political_requests(player_id, day))


@prepared
def _political_requests(player_id, day):
    return RemunerationRequest.objects.filter(player_id=player_id, competence_day=day, nature=Nature.POLITICAL_SALARY.value).order_by().values_list("due")


# --- cenário e deposição ---------------------------------------------------------------------------------------------------------------------------

def seed_mandate(player_id: int, office: Office, territory: int, *, scenario: str, seat: int = 0, term_ends_at: Optional[int] = None) -> ActionResult:
    """
    Governo já em exercício no início de um cenário (09 §37; 21): ferramenta do cenário, nunca ação de jogador. É a única posse sem eleição além das previstas no 06;
    fica registrada com o nome do cenário. Recusas: SCENARIO_REQUIRED, PLAYER_NOT_FOUND, TERRITORY_NOT_FOUND, ALREADY_IN_OFFICE, SEAT_TAKEN.
    """
    if not scenario:
        return refuse("SCENARIO_REQUIRED")
    if not _exists(player_id):
        return refuse("PLAYER_NOT_FOUND", player=player_id)
    if not rules.territory_exists(office, territory):
        return refuse("TERRITORY_NOT_FOUND", office=office.value, territory=territory)
    with transaction.atomic():
        _lock_players([player_id])
        if rules.mandate_of(player_id) is not None:
            return refuse("ALREADY_IN_OFFICE", player=player_id)
        if Mandate.objects.filter(office=office.value, territory=territory, seat=seat, ended_at__isnull=True).exists():
            return refuse("SEAT_TAKEN", office=office.value, territory=territory, seat=seat)
        now = game_clock.now()
        full = rules.add_months(now, rules.rules_in_force(office)["term_months"])
        ends = full if term_ends_at is None else term_ends_at
        mandate = _take_office(player_id, office, territory, seat, MandateKind.SCENARIO, now, ends, full_term=ends >= full, scenario=scenario)
        return ActionResult(True, "OK", {"mandate": mandate.pk, "term_ends_at": ends})


def grant_service_credit(player_id: int, office: Office, terms: int, *, scenario: str) -> ActionResult:
    """Crédito explícito de serviço anterior (06.3), só para cenários de teste."""
    if not scenario or not _is_int(terms) or terms <= 0:
        return refuse("INVALID_PARAMS")
    if not _exists(player_id):
        return refuse("PLAYER_NOT_FOUND", player=player_id)
    row = ServiceCredit.objects.create(player_id=player_id, office=office.value, terms=terms, scenario=scenario, at=game_clock.now())
    return ActionResult(True, "OK", {"credit": row.pk})


def depose_president(new_president_id: int, event_id: Any, at: int) -> Mandate:
    """
    Deposição por milícia (06.25): o líder vencedor assume sem requisitos de candidatura, com mandato novo e completo que conta para o limite consecutivo e não dá
    experiência. O substituto do deposto NÃO assume. A Câmara é dissolvida e nova eleição é convocada; Governadores e Prefeitos ficam. Chamado por `19` (Militar).
    """
    with transaction.atomic():
        old = Mandate.objects.filter(office=Office.PRESIDENT.value, ended_at__isnull=True).first()
        _lock_players(_involved([new_president_id]) | ({old.holder_id} if old else set()))
        name = "Presidência vaga"
        if old is not None:
            name = Player.objects.select_related("user").get(pk=old.holder_id).user.username
            _end(old, EndReason.DEPOSED, at)
        Election.objects.filter(office__in=(Office.PRESIDENT.value, Office.DEPUTY.value), status__in=rules.OPEN).update(status=ElectionStatus.CANCELLED.value, concluded_at=at)
        ends = rules.add_months(at, rules.rules_in_force(Office.PRESIDENT)["term_months"])
        mandate = _take_office(new_president_id, Office.PRESIDENT, 0, 0, MandateKind.DEPOSITION, at, ends, event=str(event_id))
        for deputy in Mandate.objects.filter(office=Office.DEPUTY.value, ended_at__isnull=True):
            _end(deputy, EndReason.CHAMBER_DISSOLVED, at)
        _open_election(Office.DEPUTY, 0, ElectionKind.REGULAR, at)
        news.government_change(event_id, name, Player.objects.select_related("user").get(pk=new_president_id).user.username, at)
        return mandate


# --- integração ------------------------------------------------------------------------------------------------------------------------------------

def hire_guard(player_id: int) -> Optional[ActionResult]:
    """06.23: quem ocupa cargo político não é funcionário de empresa privada (a propriedade de empresas continua)."""
    mandate = rules.mandate_of(player_id)
    return None if mandate is None else refuse("HOLDS_POLITICAL_OFFICE", player=player_id, office=mandate.office)


def _budget_holder(level: Level, territory: int) -> Optional[int]:
    office = {Level.UNION: Office.PRESIDENT, Level.STATE: Office.GOVERNOR, Level.MUNICIPALITY: Office.MAYOR}[level]
    return rules.holder(office, 0 if level is Level.UNION else territory)


def register_providers() -> None:
    budget_authority.register_office_provider(PROVIDER, _budget_holder)
    legislation_authority.register_provider(PROVIDER, legislation_authority.OfficeProvider(
        president=lambda: rules.holder(Office.PRESIDENT), deputies=rules.deputies,
        suggesters=lambda: frozenset(Mandate.objects.filter(office__in=(Office.GOVERNOR.value, Office.MAYOR.value), ended_at__isnull=True)
                                     .values_list("holder_id", flat=True))))


def register() -> None:
    from players.registry import register_action_recorder
    from . import activity, provisional
    register_providers()
    provisional.register()
    register_action_recorder(activity.RECORDER, activity.record)
    ticks.register(ticks.WORLD, TickKind.DAILY, "politics_activity", priority=41)(lambda tick, ctx: activity.daily(tick.at))
    jobs.register_hire_guard(PROVIDER, hire_guard)
    remuneration.register_political_due_provider(political_due)
    ticks.register(ticks.WORLD, TickKind.TEN_MINUTES, CALENDAR_TICK, priority=20)(lambda tick, ctx: (advance(tick.at), provisional.advance(tick.at)))      # antes do legislativo (30)
    ticks.register(ticks.WORLD, TickKind.DAILY, SALARY_TICK, priority=40)(lambda tick, ctx: pay_salaries(tick.at))         # antes da folha das empresas (50)


# --- leitura pública (06.30) ---------------------------------------------------------------------------------------------------------------------------

def election_view(election_id: int) -> Optional[Dict[str, Any]]:
    e = Election.objects.filter(pk=election_id).first()
    if e is None:
        return None
    return {"election": e.pk, "office": e.office, "territory": e.territory, "kind": e.kind, "status": e.status, "seats": e.seats, "opened_at": e.opened_at,
            "registration_ends_at": e.registration_ends_at, "voting_ends_at": e.voting_ends_at, "rules": e.rules, "candidates": tally(e), "result": e.result}


def open_elections(office: Optional[str] = None) -> List[Dict[str, Any]]:
    rows = Election.objects.filter(status__in=rules.OPEN).order_by("id")
    rows = rows if office is None else rows.filter(office=office)
    return [{"election": e.pk, "office": e.office, "territory": e.territory, "status": e.status, "seats": e.seats, "registration_ends_at": e.registration_ends_at,
             "voting_ends_at": e.voting_ends_at} for e in rows]


def office_view(office: Office, territory: int = 0) -> Dict[str, Any]:
    rows = Mandate.objects.filter(office=office.value, territory=territory, ended_at__isnull=True).order_by("seat")
    return {"office": office.value, "territory": territory, "vacant": not rows.exists(), "daily_salary_cents": rules.salary_of(office),
            "holders": [{"player": m.holder_id, "seat": m.seat, "since": m.started_at, "term_ends_at": m.term_ends_at, "kind": m.kind, "consecutive": m.consecutive,
                         "substitute": substitute_of(m)} for m in rows]}
