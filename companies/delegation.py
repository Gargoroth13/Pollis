"""
Administradores: o que o Dono deixa outra pessoa decidir pela empresa (mandato do GD de 2026-12-27, 4.7; muda a regra anterior, em que só o Dono agia).

  QUEM      um funcionário contratado como Administrador, com diploma de Administração. Nada é delegado a quem está fora da empresa; sair do cargo encerra a delegação na hora.
  O QUÊ     permissões separadas (`Permission`): contratar, demitir, definir salários, produção, estoque, compras, vendas e anúncios. Abrir vaga pede contratar E definir salários, porque a vaga já traz o salário.
  QUANTO    um limite por dia, em dinheiro, para o que ele compromete: compra, ordem de compra e contrato de fornecimento em que a empresa paga (o contrato conta pelo valor inteiro, no dia do aceite ou da proposta).
  SÓ O DONO transferir a empresa, distribuir lucro, aportar, melhorar, localizar, comprar e vender imóveis, empréstimos, aluguéis, romper contrato, nomear outro administrador e renunciar ao próprio salário.

Cada ato de um administrador fica em `DelegatedAct`, com quem, o quê e quanto. Os serviços perguntam a `refusal` no lugar de comparar com o Dono e chamam `record` depois de agir; o Dono passa sempre e nada
fica registrado aqui em nome dele.
"""
from __future__ import annotations

import enum
from typing import Any, Dict, FrozenSet, List, Optional

from django.db import transaction
from django.db.models import Sum

from core import clock as game_clock
from core.prepared import prepared
from ledger.money import competence_day_of
from players.models import Player
from players.services import ActionResult

from .constants import PositionKind, PositionStatus
from .models import Company, CompanyAdministrator, DelegatedAct, Position


class Permission(str, enum.Enum):
    HIRE = "hire"
    DISMISS = "dismiss"
    SALARIES = "salaries"
    PRODUCTION = "production"
    STOCK = "stock"
    PURCHASES = "purchases"
    SALES = "sales"
    OFFERS = "offers"


MAX_LIMIT_CENTS = 10 ** 12
KEYS = frozenset({"company", "player", "permissions", "daily_limit_cents"})


def _refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


def _pos(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 63


def _grant(actor_id: int, company_id: int) -> Optional[CompanyAdministrator]:
    """A delegação em vigor: só vale enquanto a pessoa ocupa o cargo de Administrador nesta empresa."""
    row = CompanyAdministrator.objects.filter(company_id=company_id, player_id=actor_id, revoked_at=None).first()
    if row is None or not Position.objects.filter(company_id=company_id, holder_id=actor_id, kind=PositionKind.ADMINISTRATOR.value, status=PositionStatus.FILLED.value).exists():
        return None
    return row


def committed_today(row: CompanyAdministrator, now: int) -> int:
    return DelegatedAct.objects.filter(company_id=row.company_id, player_id=row.player_id, competence_day=competence_day_of(now)).aggregate(s=Sum("cents"))["s"] or 0


def refusal(actor_id: Any, company_id: Any, *permissions: Permission, cents: int = 0) -> Optional[ActionResult]:
    """None = pode: é o Dono, ou um administrador com TODAS as permissões pedidas e limite para `cents`."""
    from .services import owner_of
    owner = owner_of(company_id)
    if owner == actor_id and owner is not None:
        return None
    row = _grant(actor_id, company_id) if owner is not None and _pos(actor_id) else None                  # empresa em liquidação não tem Dono nem administrador
    if row is None:
        return _refuse("NOT_OWNER", company=company_id)
    missing = sorted(p.value for p in permissions if p.value not in row.permissions)
    if missing:
        return _refuse("PERMISSION_NOT_GRANTED", company=company_id, missing=missing)
    if cents:
        left = row.daily_limit_cents - committed_today(row, game_clock.now())
        if cents > left:
            return _refuse("ADMINISTRATOR_LIMIT", required=cents, available=max(0, left))
    return None


def record(actor_id: int, company_id: int, permission: Permission, action: str, *, cents: int = 0, reference: str = "") -> None:
    """Chamado depois do ato, na mesma transação. O Dono não gera registro."""
    from .services import owner_of
    if owner_of(company_id) == actor_id:
        return
    now = game_clock.now()
    DelegatedAct.objects.create(company_id=company_id, player_id=actor_id, permission=permission.value, action=action, cents=cents, reference=str(reference)[:80], competence_day=competence_day_of(now), at=now)


@prepared
def _grants(player_id):
    return CompanyAdministrator.objects.filter(player_id=player_id, revoked_at=None).order_by("pk").values_list("company_id", "permissions")


def companies_run_by(player_id: int, permission: Optional[Permission] = None) -> List[int]:
    """Empresas em que ele é administrador agora (com a permissão pedida)."""
    return [c for c, granted in _grants(player_id) if (permission is None or permission.value in granted) and _grant(player_id, c) is not None]


# --- o Dono concede e revoga ---------------------------------------------------------------------------------------------------------------

def grant_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    from .services import owner_of
    if not isinstance(target, dict) or set(target) != KEYS or not _pos(target["company"]) or not _pos(target["player"]) or not isinstance(target["permissions"], (list, tuple)) \
            or not isinstance(target["daily_limit_cents"], int) or isinstance(target["daily_limit_cents"], bool) or not 0 <= target["daily_limit_cents"] <= MAX_LIMIT_CENTS:
        return _refuse("INVALID_PARAMS", expected=sorted(KEYS))
    known = {p.value for p in Permission}
    if not target["permissions"] or any(not isinstance(p, str) or p not in known for p in target["permissions"]):
        return _refuse("INVALID_PERMISSIONS", allowed=sorted(known))
    if not Company.objects.filter(pk=target["company"]).exists():
        return _refuse("COMPANY_NOT_FOUND", company=target["company"])
    if owner_of(target["company"]) != actor_id:
        return _refuse("NOT_OWNER", company=target["company"])
    if not Position.objects.filter(company_id=target["company"], holder_id=target["player"], kind=PositionKind.ADMINISTRATOR.value, status=PositionStatus.FILLED.value).exists():
        return _refuse("NOT_AN_ADMINISTRATOR", player=target["player"])
    row = CompanyAdministrator.objects.filter(company_id=target["company"], player_id=target["player"], revoked_at=None).first()
    if row is not None and (sorted(set(target["permissions"])), target["daily_limit_cents"]) == (row.permissions, row.daily_limit_cents):
        return _refuse("NOTHING_CHANGES")
    return None


def grant(actor_id: Any, target: Any) -> ActionResult:
    """Concede ou troca as permissões. A concessão anterior é encerrada, nunca reescrita: o histórico mostra o que valia em cada momento."""
    with transaction.atomic():
        if isinstance(target, dict) and _pos(target.get("company")):
            list(Player.objects.select_for_update().filter(pk=actor_id))
            list(Company.objects.select_for_update().filter(pk=target["company"]))
        refused = grant_refusal(actor_id, target)
        if refused is not None:
            return refused
        now, chosen = game_clock.now(), sorted(set(target["permissions"]))
        CompanyAdministrator.objects.filter(company_id=target["company"], player_id=target["player"], revoked_at=None).update(revoked_at=now)
        CompanyAdministrator.objects.create(company_id=target["company"], player_id=target["player"], permissions=chosen, daily_limit_cents=target["daily_limit_cents"], granted_by_id=actor_id, granted_at=now)
        return ActionResult(True, "OK", {"company": target["company"], "player": target["player"], "permissions": chosen, "daily_limit_cents": target["daily_limit_cents"]})


def revoke_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    from .services import owner_of
    if not isinstance(target, dict) or set(target) != {"company", "player"} or not all(_pos(v) for v in target.values()):
        return _refuse("INVALID_PARAMS", expected=["company", "player"])
    if owner_of(target["company"]) != actor_id:
        return _refuse("NOT_OWNER", company=target["company"])
    return None if CompanyAdministrator.objects.filter(company_id=target["company"], player_id=target["player"], revoked_at=None).exists() else _refuse("NOTHING_GRANTED", player=target["player"])


def revoke(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        if isinstance(target, dict) and _pos(target.get("company")):
            list(Company.objects.select_for_update().filter(pk=target["company"]))
        refused = revoke_refusal(actor_id, target)
        if refused is not None:
            return refused
        CompanyAdministrator.objects.filter(company_id=target["company"], player_id=target["player"], revoked_at=None).update(revoked_at=game_clock.now())
        return ActionResult(True, "OK", {"company": target["company"], "player": target["player"]})


def view(company_id: int, limit: int = 50) -> Dict[str, Any]:
    rows = CompanyAdministrator.objects.filter(company_id=company_id, revoked_at=None).order_by("pk")
    now = game_clock.now()
    return {"administrators": [{"player": r.player_id, "permissions": r.permissions, "daily_limit_cents": r.daily_limit_cents, "used_today_cents": committed_today(r, now), "active": _grant(r.player_id, company_id) is not None}
                               for r in rows],
            "acts": [{"player": a.player_id, "action": a.action, "permission": a.permission, "cents": a.cents, "reference": a.reference, "at": a.at}
                     for a in DelegatedAct.objects.filter(company_id=company_id).order_by("-pk")[:limit]]}


def diplomas(player_id: Optional[int]) -> FrozenSet[str]:
    from politics.rules import diplomas_of
    return frozenset() if player_id is None else diplomas_of(player_id)


# Profissões que exigem diploma (4.5): regra do GD. Quem já ocupava o cargo antes da regra continua até sair.
DIPLOMA_OF_KIND: Dict[PositionKind, str] = {PositionKind.TEACHER: "pedagogy", PositionKind.ADMINISTRATOR: "administration", PositionKind.ECONOMIST: "economics", PositionKind.ARCHITECT: "architecture"}


def diploma_refusal(player_id: int, kind: str) -> Optional[ActionResult]:
    needed = DIPLOMA_OF_KIND.get(PositionKind(kind))
    return None if needed is None or needed in diplomas(player_id) else _refuse("DIPLOMA_REQUIRED", player=player_id, accepted=[needed])


def audit(report) -> None:
    """16: todo ato delegado tinha, no instante dele, uma concessão em vigor com a permissão; e o dia não passou do maior limite que valeu nele."""
    per_day: Dict[tuple, int] = {}
    for a in DelegatedAct.objects.order_by("pk").iterator():
        rows = [g for g in CompanyAdministrator.objects.filter(company_id=a.company_id, player_id=a.player_id, granted_at__lte=a.at) if g.revoked_at is None or g.revoked_at >= a.at]
        if not any(a.permission in g.permissions for g in rows):
            report.add(16, "ACT_WITHOUT_PERMISSION", act=a.pk)
        key = (a.company_id, a.player_id, a.competence_day)
        per_day[key] = per_day.get(key, 0) + a.cents
        if rows and per_day[key] > max(g.daily_limit_cents for g in CompanyAdministrator.objects.filter(company_id=a.company_id, player_id=a.player_id)):
            report.add(16, "ACT_OVER_LIMIT", act=a.pk, day=a.competence_day)
