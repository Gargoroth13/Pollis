"""
Comunicação entre jogadores (R-07, mandato do GD de 2026-12-30; 19 §19.11: as partes de uma Requisição Especial podem conversar).

  send_message     {"recipient", "text", "contract": null | id}
  talk_requisition {"requisition", "talk": null | id, "text"}
  block_player     {"player"}      unblock_player  {"player"}      report_message  {"message", "reason"}

PRIVACIDADE: só remetente e destinatário leem. Quem foi bloqueado recebe a mesma recusa de quem escreve a alguém que bloqueou: não fica sabendo quem fechou a porta. O administrador lê só o que foi
denunciado, pela cópia na denúncia. Texto de jogador é DADO: a tela o mostra escapado, e nenhum Bot o interpreta.
SPAM: limites por hora, por conversa sem resposta, por conversas novas no dia e o mesmo texto repetido. Tempo de jogo, como todo o resto.
CONTRATO: só fala "sobre" um contrato quem representa uma das partes, com quem representa a outra.
REQUISIÇÃO: conversa dentro da página da negociação, com os DOIS lados anônimos (19 §19.11). Ninguém vê nome: só "quem pediu" e "interessado nº N". Por isso ela não passa pela lista de conversas, e um
bloqueio entre as duas pessoas não a impede: a recusa revelaria quem está do outro lado.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Set

from django.db import transaction
from django.db.models import Count, Max, Q

from companies.models import Position
from contracts.models import Contract
from core import clock as game_clock
from military.models import Requisition
from players.models import Player
from players.services import ActionResult

from . import params
from .models import Block, Message, Report, Talk

DAY = 86_400


def refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


def _positive(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 63


# --- contexto -------------------------------------------------------------------------------------------------------------------------------

def _represents(kind: str, entity: int) -> Set[int]:
    """Quem fala por uma parte de contrato: a pessoa; o Dono da empresa; quem ocupa o cargo do governo."""
    if kind == "player":
        return {entity}
    if kind == "company":
        return set(Position.objects.filter(company_id=entity, kind="owner", holder__isnull=False).values_list("holder_id", flat=True))
    from budget.authority import holder_of
    from budget.constants import Level
    from ledger.models import Account
    account = Account.objects.filter(pk=entity, kind__in=[x.value for x in Level]).first()
    holder = None if account is None else holder_of(Level(account.kind), account.owner_id)
    return set() if holder is None else {holder}


def contract_sides(c: Contract) -> List[Set[int]]:
    return [_represents(c.party_a_kind, c.party_a_id), _represents(c.party_b_kind, c.party_b_id)]


def _contract_refusal(contract: Any, sender: int, recipient: int) -> Optional[ActionResult]:
    if contract is None:
        return None
    c = Contract.objects.filter(pk=contract).first() if _positive(contract) else None
    if c is None:
        return refuse("NOT_PART_OF_THE_NEGOTIATION")                     # um contrato que não existe e um que não é dele dão a mesma resposta
    a, b = contract_sides(c)
    return None if (sender in a and recipient in b) or (sender in b and recipient in a) else refuse("NOT_PART_OF_THE_NEGOTIATION")


# --- enviar -------------------------------------------------------------------------------------------------------------------------------------

def between(a: int, b: int) -> Q:
    """A conversa ABERTA dos dois. A anônima de uma requisição fica de fora: juntá-las diria quem é quem."""
    return Q(talk__isnull=True) & (Q(sender_id=a, recipient_id=b) | Q(sender_id=b, recipient_id=a))


def unanswered(sender: int, recipient: int) -> int:
    """Quantas seguidas `sender` mandou desde a última resposta de `recipient`."""
    answered = Message.objects.filter(talk__isnull=True, sender_id=recipient, recipient_id=sender).aggregate(m=Max("pk"))["m"] or 0
    return Message.objects.filter(talk__isnull=True, sender_id=sender, recipient_id=recipient, pk__gt=answered).count()


def _flooding(sender: int, now: int) -> bool:
    return Message.objects.filter(sender_id=sender, at__gt=now - params.HOUR_SECONDS).count() >= params.MAX_PER_HOUR


def _spam_refusal(sender: int, recipient: int, text: str, now: int) -> Optional[ActionResult]:
    if _flooding(sender, now):
        return refuse("TOO_MANY_MESSAGES", most=params.MAX_PER_HOUR)
    waiting = unanswered(sender, recipient)
    if waiting >= params.MAX_UNANSWERED:
        return refuse("WAIT_FOR_AN_ANSWER", sent=waiting)
    last = Message.objects.filter(talk__isnull=True, sender_id=sender, recipient_id=recipient).order_by("-pk").first()
    if last is not None and last.text == text and waiting:
        return refuse("REPEATED_MESSAGE")
    if last is None and not Message.objects.filter(talk__isnull=True, sender_id=recipient, recipient_id=sender).exists():
        started = Message.objects.filter(talk__isnull=True, sender_id=sender, at__gt=now - DAY).values("recipient").annotate(first=Count("pk"))
        fresh = sum(not Message.objects.filter(between(sender, r["recipient"]), at__lte=now - DAY).exists() for r in started)
        if fresh >= params.MAX_NEW_PEOPLE_PER_DAY:
            return refuse("TOO_MANY_NEW_CONVERSATIONS", most=params.MAX_NEW_PEOPLE_PER_DAY)
    return None


def _text_refusal(text: Any) -> Optional[ActionResult]:
    return refuse("INVALID_TEXT", maximum=params.MAX_TEXT) if not isinstance(text, str) or not text.strip() or len(text) > params.MAX_TEXT or "\x00" in text else None


def send_refusal(actor_id: int, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    now = game_clock.now() if now is None else now
    if not isinstance(target, dict) or not {"recipient", "text"} <= set(target) <= {"recipient", "text", "contract"} or not _positive(target["recipient"]):
        return refuse("INVALID_PARAMS", expected=["recipient", "text"], optional=["contract"])
    bad = _text_refusal(target["text"])
    if bad is not None:
        return bad
    text, other = target["text"], target["recipient"]
    if other == actor_id:
        return refuse("CANNOT_MESSAGE_YOURSELF")
    if not Player.objects.filter(pk=other).exists():
        return refuse("PLAYER_NOT_FOUND", player=other)
    if Block.objects.filter(Q(owner_id=other, blocked_id=actor_id) | Q(owner_id=actor_id, blocked_id=other)).exists():
        return refuse("CANNOT_MESSAGE_PLAYER")
    return _contract_refusal(target.get("contract"), actor_id, other) or _spam_refusal(actor_id, other, text.strip(), now)


def send(actor_id: int, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))                    # os limites do remetente se decidem com ele travado
        now = game_clock.now()
        refusal = send_refusal(actor_id, target, now)
        if refusal is not None:
            return refusal
        m = Message.objects.create(sender_id=actor_id, recipient_id=target["recipient"], text=target["text"].strip(), contract_id=target.get("contract"), at=now)
        return ActionResult(True, "OK", {"message": m.pk, "recipient": m.recipient_id})


# --- a conversa anônima da requisição (19 §19.11) ----------------------------------------------------------------------------------------------

def can_supply(player_id: int) -> bool:
    """Quem pode responder a uma requisição: Dono de Matriz ou Indústria em operação."""
    return Position.objects.filter(kind="owner", holder_id=player_id, company__status="operating", company__type__in=("matrix", "industrial")).exists()


def _talk_target(actor_id: int, target: Any):
    """(requisição, conversa ou None, é o líder?, recusa)."""
    if not isinstance(target, dict) or not {"requisition", "text"} <= set(target) <= {"requisition", "talk", "text"} or not _positive(target["requisition"]):
        return None, None, False, refuse("INVALID_PARAMS", expected=["requisition", "text"], optional=["talk"])
    bad = _text_refusal(target["text"])
    r = Requisition.objects.select_related("militia").filter(pk=target["requisition"], status="open").first()
    if bad is not None or r is None or r.militia.leader_id is None:
        return None, None, False, bad or refuse("REQUISITION_NOT_OPEN")
    if r.militia.leader_id == actor_id:
        talk = Talk.objects.filter(pk=target["talk"], requisition=r).first() if _positive(target.get("talk")) else None
        return r, talk, True, None if talk is not None else refuse("CHOOSE_WHO_TO_ANSWER")
    if target.get("talk") is not None and not Talk.objects.filter(pk=target["talk"], requisition=r, seller_id=actor_id).exists():
        return None, None, False, refuse("NOT_PART_OF_THE_NEGOTIATION")
    if not can_supply(actor_id):
        return None, None, False, refuse("NOT_PART_OF_THE_NEGOTIATION")
    return r, Talk.objects.filter(requisition=r, seller_id=actor_id).first(), False, None


def talk_refusal(actor_id: int, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    now = game_clock.now() if now is None else now
    _, talk, leader, refusal = _talk_target(actor_id, target)
    if refusal is not None:
        return refusal
    if _flooding(actor_id, now):
        return refuse("TOO_MANY_MESSAGES", most=params.MAX_PER_HOUR)
    mine = [] if talk is None else [m for m in Message.objects.filter(talk=talk).order_by("-pk")[:params.MAX_UNANSWERED]]
    side = lambda m: m.sender_id != talk.seller_id                                                                                                    # noqa: E731
    if len(mine) == params.MAX_UNANSWERED and all(side(m) == leader for m in mine):
        return refuse("WAIT_FOR_AN_ANSWER", sent=params.MAX_UNANSWERED)
    return refuse("REPEATED_MESSAGE") if mine and side(mine[0]) == leader and mine[0].text == target["text"].strip() else None


def talk(actor_id: int, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))
        if isinstance(target, dict) and _positive(target.get("requisition")):
            list(Requisition.objects.select_for_update(of=("self",)).filter(pk=target["requisition"]))          # o número do interessado sai em ordem
        refusal = talk_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        r, found, leader, _ = _talk_target(actor_id, target)
        now = game_clock.now()
        if found is None:
            found = Talk.objects.create(requisition=r, seller_id=actor_id, number=Talk.objects.filter(requisition=r).count() + 1, at=now)
        Message.objects.create(sender_id=actor_id, recipient_id=found.seller_id if leader else r.militia.leader_id, text=target["text"].strip(), talk=found, at=now)
        return ActionResult(True, "OK", {"requisition": r.pk, "talk": found.pk, "number": found.number})


def talks(player_id: int) -> List[Dict[str, Any]]:
    """As negociações em que ele fala: como interessado, ou como quem pediu. Sem nenhum nome."""
    rows = Talk.objects.filter(Q(seller_id=player_id) | Q(requisition__militia__leader_id=player_id)).select_related("requisition__militia", "requisition__product").order_by("-pk")[:50]
    return [{"talk": t.pk, "number": t.number, "requisition": t.requisition_id, "product": t.requisition.product.key, "open": t.requisition.status == "open", "leader": t.seller_id != player_id,
             "messages": [{"mine": (m.sender_id == t.seller_id) == (t.seller_id == player_id), "from": f"interessado nº {t.number}" if m.sender_id == t.seller_id else "quem pediu", "at": m.at, "text": m.text, "id": m.pk}
                          for m in t.messages.order_by("pk")]} for t in rows]


def read_talks(player_id: int) -> int:
    return Message.objects.filter(talk__isnull=False, recipient_id=player_id, read_at__isnull=True).update(read_at=game_clock.now())


# --- bloquear e denunciar ------------------------------------------------------------------------------------------------------------------------

def block_refusal(actor_id: int, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"player"} or not _positive(target["player"]):
        return refuse("INVALID_PARAMS", expected=["player"])
    if target["player"] == actor_id:
        return refuse("CANNOT_BLOCK_YOURSELF")
    if not Player.objects.filter(pk=target["player"]).exists():
        return refuse("PLAYER_NOT_FOUND", player=target["player"])
    return refuse("ALREADY_BLOCKED") if Block.objects.filter(owner_id=actor_id, blocked_id=target["player"]).exists() else None


def block(actor_id: int, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))
        refusal = block_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        Block.objects.create(owner_id=actor_id, blocked_id=target["player"], at=game_clock.now())
        return ActionResult(True, "OK", {"blocked": target["player"]})


def unblock_refusal(actor_id: int, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"player"} or not _positive(target["player"]):
        return refuse("INVALID_PARAMS", expected=["player"])
    return None if Block.objects.filter(owner_id=actor_id, blocked_id=target["player"]).exists() else refuse("NOT_BLOCKED")


def unblock(actor_id: int, target: Any) -> ActionResult:
    refusal = unblock_refusal(actor_id, target)
    if refusal is not None:
        return refusal
    Block.objects.filter(owner_id=actor_id, blocked_id=target["player"]).delete()
    return ActionResult(True, "OK", {"unblocked": target["player"]})


def report_refusal(actor_id: int, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"message", "reason"} or not _positive(target["message"]):
        return refuse("INVALID_PARAMS", expected=["message", "reason"])
    if not isinstance(target["reason"], str) or not target["reason"].strip() or len(target["reason"]) > params.MAX_REASON:
        return refuse("INVALID_REASON", maximum=params.MAX_REASON)
    m = Message.objects.filter(pk=target["message"], recipient_id=actor_id).first()
    if m is None:
        return refuse("MESSAGE_NOT_FOUND")                                              # a de outra pessoa também: não se confirma que ela existe
    return refuse("ALREADY_REPORTED") if Report.objects.filter(message=m).exists() else None


def report(actor_id: int, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))
        refusal = report_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        m = Message.objects.get(pk=target["message"])
        rows = list(Message.objects.filter(Q(talk=m.talk) if m.talk_id else between(m.sender_id, m.recipient_id), pk__lte=m.pk).order_by("-pk")[:params.CONTEXT_BEFORE_REPORT + 1])
        r = Report.objects.create(message=m, reporter_id=actor_id, reason=target["reason"].strip(), at=game_clock.now(),
                                  evidence=[{"message": x.pk, "sender": x.sender_id, "at": x.at, "text": x.text} for x in reversed(rows)])
        return ActionResult(True, "OK", {"report": r.pk})


def decide(user, report_id: int, upheld: bool, note: str = "") -> bool:
    """Decisão do administrador. Só registra: punição a jogador não existe no jogo e não se inventa aqui."""
    if not getattr(user, "is_staff", False):
        raise PermissionError("só a administração decide denúncias")
    return bool(Report.objects.filter(pk=report_id, status=Report.OPEN).update(status=Report.UPHELD if upheld else Report.DISMISSED, decided_at=game_clock.now(), decided_by=user, note=note[:params.MAX_REASON]))


# --- ler ----------------------------------------------------------------------------------------------------------------------------------------------

def unread(player_id: int) -> int:
    return Message.objects.filter(recipient_id=player_id, read_at__isnull=True).count()


def conversations(player_id: int, limit: int = 50) -> List[Dict[str, Any]]:
    """Com quem ele fala, da conversa mais recente para a mais antiga, com a última mensagem e quantas não leu."""
    last: Dict[int, int] = {}
    for side, other in (("sender_id", "recipient_id"), ("recipient_id", "sender_id")):
        for who, pk in Message.objects.filter(talk__isnull=True, **{side: player_id}).order_by().values_list(other).annotate(m=Max("pk")):
            last[who] = max(last.get(who, 0), pk)
    waiting = dict(Message.objects.filter(talk__isnull=True, recipient_id=player_id, read_at__isnull=True).order_by().values_list("sender_id").annotate(n=Count("pk")))
    rows = {m.pk: m for m in Message.objects.filter(pk__in=last.values())}
    blocked = set(Block.objects.filter(owner_id=player_id).values_list("blocked_id", flat=True))
    return [{"player": who, "last": rows[pk], "unread": waiting.get(who, 0), "blocked": who in blocked} for who, pk in sorted(last.items(), key=lambda x: -x[1])[:limit]]


def history(player_id: int, other: int, *, before: Optional[int] = None, limit: int = 50) -> List[Message]:
    """A conversa dos dois, da mais antiga para a mais nova, em páginas para trás (`before` = id)."""
    rows = Message.objects.filter(between(player_id, other))
    return list(reversed((rows if before is None else rows.filter(pk__lt=before)).order_by("-pk")[:limit]))


def about(player_id: int, contract: int, limit: int = 100) -> List[Message]:
    """O que ESTE jogador escreveu e recebeu sobre um contrato."""
    return list(Message.objects.filter(Q(sender_id=player_id) | Q(recipient_id=player_id), contract_id=contract).order_by("pk")[:limit])


def mark_read(player_id: int, other: int) -> int:
    return Message.objects.filter(talk__isnull=True, sender_id=other, recipient_id=player_id, read_at__isnull=True).update(read_at=game_clock.now())
