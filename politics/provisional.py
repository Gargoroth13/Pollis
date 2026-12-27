"""
Governo provisório (mandato do GD de 2026-12-27, 5.2 a 5.4). Vale só quando a sucessão normal (06.24) falhou: cargo executivo VAGO, sem substituto apto, com eleição em curso.

  MUNICÍPIO vago   o Governador responde pelo essencial; sem Governador, o Presidente.
  ESTADO vago      o Presidente.
  PRESIDÊNCIA vaga a Câmara escolhe um dos Deputados (`choose`): quem cumpre os requisitos presidenciais tem prioridade; não havendo nenhum, qualquer Deputado. Decide a maioria absoluta dos que estão no
                   cargo ou, passado `CHOICE_SECONDS`, o mais votado; empate ou ninguém votou: sorteio com semente registrada. Ele continua Deputado. Termina quando um Presidente toma posse.
  SEM DEPUTADOS    ninguém governa: o que já foi contratado segue sozinho (folhas, títulos, contratos, obras, hospital) e as eleições extraordinárias se repetem até alguém se eleger. Nenhum NPC.

PODERES do provisório: só atos ESSENCIAIS (`essential=True` na porta de autoridade): comprar comida para o hospital, levar material às escolas, assinar compra pública de alimento ou de material escolar. Não abre
obra, não muda política nem preço, não emite título, não repassa verba. O último orçamento municipal confirmado continua valendo enquanto o cargo estiver vago (`budget.plans.area_headroom`).
"""
from __future__ import annotations

import hashlib
from collections import Counter
from typing import Any, Dict, List, Optional

from django.db import transaction

from budget.constants import Level
from core import clock as game_clock
from geography.models import City
from players.services import ActionResult

from . import params, rules
from .constants import Office
from .models import Mandate, ProvisionalPresidency, ProvisionalVote


def _refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


def running() -> Optional[ProvisionalPresidency]:
    return ProvisionalPresidency.objects.filter(ended_at=None).first()


def acting_president() -> Optional[int]:
    """Presidente em exercício, ou o provisório já escolhido."""
    holder = rules.holder(Office.PRESIDENT)
    if holder is not None:
        return holder
    row = running()
    return None if row is None else row.player_id


def responsible_for(level: Level, territory: int) -> Optional[int]:
    """Quem responde pelo ESSENCIAL de um governo sem titular; None se há titular ou se ninguém pode."""
    if level is Level.UNION:
        return None if rules.holder(Office.PRESIDENT) is not None else (lambda r: None if r is None else r.player_id)(running())
    if level is Level.STATE:
        return None if rules.holder(Office.GOVERNOR, territory) is not None else acting_president()
    if rules.holder(Office.MAYOR, territory) is not None:
        return None
    state = City.objects.filter(pk=territory).values_list("state_id", flat=True).first()
    return rules.holder(Office.GOVERNOR, state) or acting_president()


# --- a escolha da Câmara -----------------------------------------------------------------------------------------------------------------

def open_choice() -> Optional[ProvisionalPresidency]:
    row = running()
    return row if row is not None and row.player_id is None else None


def electable(now: int) -> List[int]:
    """Deputados que podem ser escolhidos: os que cumprem os requisitos presidenciais; se nenhum cumpre, todos."""
    members = rules.deputies()
    law = rules.rules_in_force(Office.PRESIDENT)
    able = [d for d in members if not rules.missing(rules.eligibility(d, Office.PRESIDENT, 0, law, now))]
    return able or members


def choice_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"deputy"} or not isinstance(target["deputy"], int) or isinstance(target["deputy"], bool):
        return _refuse("INVALID_PARAMS")
    row = open_choice()
    if row is None:
        return _refuse("NO_PROVISIONAL_CHOICE")
    if player_id not in rules.deputies():
        return _refuse("NOT_DEPUTY")
    if ProvisionalVote.objects.filter(presidency=row, deputy_id=player_id).exists():
        return _refuse("ALREADY_VOTED")
    allowed = electable(game_clock.now() if now is None else now)
    return None if target["deputy"] in allowed else _refuse("CANDIDATE_NOT_FOUND", allowed=allowed)


def choose(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        row = ProvisionalPresidency.objects.select_for_update().filter(ended_at=None, player_id=None).first()
        refusal = choice_refusal(player_id, target)
        if refusal is not None:
            return refusal
        now = game_clock.now()
        ProvisionalVote.objects.create(presidency=row, deputy_id=player_id, choice_id=target["deputy"], at=now)
        decided = _settle(row, now)
        return ActionResult(True, "OK", {"choice": target["deputy"], "decided": decided})


def _settle(row: ProvisionalPresidency, now: int) -> Optional[int]:
    """Maioria absoluta decide na hora; no prazo, o mais votado; empate ou silêncio, sorteio entre os elegíveis com a semente gravada."""
    seats, votes = rules.deputies(), Counter(row.votes.values_list("choice_id", flat=True))
    if not seats:
        return None
    top = max(votes.values(), default=0)
    leaders = sorted(p for p, n in votes.items() if n == top and p in seats)
    if len(leaders) == 1 and top * 2 > len(seats):
        chosen, how = leaders[0], "majority"
    elif now < row.opened_at + params.PROVISIONAL_CHOICE_SECONDS:
        return None
    elif len(leaders) == 1:
        chosen, how = leaders[0], "most_votes"
    else:
        pool = leaders or sorted(electable(now))
        seed = f"provisional:{row.pk}:{row.opened_at}"
        chosen, how = min(pool, key=lambda p: hashlib.sha256(f"{seed}:{p}".encode()).hexdigest()), f"draw:{seed}"
    row.player_id, row.chosen_at, row.how = chosen, now, how
    row.votes_cast = {str(k): v for k, v in sorted(votes.items())}
    row.save(update_fields=["player", "chosen_at", "how", "votes_cast"])
    return chosen


def advance(at: int) -> None:
    """A cada passo do calendário político: abre a escolha, decide no prazo, encerra quando não é mais preciso."""
    with transaction.atomic():
        row = ProvisionalPresidency.objects.select_for_update().filter(ended_at=None).first()
        vacant, seats = rules.holder(Office.PRESIDENT) is None, rules.deputies()
        if row is not None and (not vacant or (row.player_id is not None and row.player_id not in seats) or not seats):
            row.ended_at = at
            row.save(update_fields=["ended_at"])
            row = None
        if row is None and vacant and seats and Mandate.objects.filter(office=Office.PRESIDENT.value).exists():           # um país que ainda não teve Presidente segue a eleição comum
            row = ProvisionalPresidency.objects.create(opened_at=at)
        if row is not None and row.player_id is None:
            _settle(row, at)


def view() -> Dict[str, Any]:
    row = running()
    if row is None:
        return {"open": False, "president": None}
    return {"open": row.player_id is None, "president": row.player_id, "since": row.opened_at, "decides_by": row.opened_at + params.PROVISIONAL_CHOICE_SECONDS, "how": row.how,
            "votes": dict(Counter(row.votes.values_list("choice_id", flat=True))), "electable": electable(game_clock.now()) if row.player_id is None else []}


def register() -> None:
    from budget import authority
    authority.register_provisional_provider("politics", responsible_for)
