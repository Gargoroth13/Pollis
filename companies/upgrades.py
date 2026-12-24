"""
Melhoria de empresa: uma estrela por vez (02 §14, §25.1; D-01 do GD, 2026-12-24).

  custo      50%, 100%, 200% e 400% do custo de fundação do tipo para chegar a 2★, 3★, 4★ e 5★ `[PROV]`, do CAIXA da empresa para a União (`COMPANY_UPGRADE`)
  requisitos empresa em operação e regular (25 §25.2 bloqueia melhorar na inadimplência), localizada no prédio que a estrela pretendida pede (10 §16) e caixa disponível

A trilha `CompanyUpgrade` é única por (empresa, estrela): duas melhorias simultâneas nunca cobram duas vezes nem pulam estrela. Estrela não diminui.
PROTOCOLO: jogador → empresa → registro monetário.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from django.db import transaction

from core import clock as game_clock
from core.breakdown import Calc, Explained
from ledger import services as ledger
from ledger.constants import Nature
from players.models import Player
from players.services import ActionResult

from . import finance, gates, params
from .constants import FOUNDING_COST_CENTS, CompanyStatus, CompanyType
from .models import Company, CompanyUpgrade
from .services import company_account, owner_of

REFERENCE_KIND = "company_upgrade"


def _refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


def cost_of(company_type: str, stars: int) -> Optional[Explained]:
    """Custo para CHEGAR a `stars`; None se essa estrela não se compra."""
    rate = params.UPGRADE_COST_RATE.get(stars)
    if rate is None:
        return None
    return Calc("founding_cost", FOUNDING_COST_CENTS[CompanyType(company_type)]).mul(f"rate_to_{stars}_stars", rate).result()


def upgrade_refusal(player_id: int, company_id: Any) -> Optional[ActionResult]:
    """Recusas que só LEEM: INVALID_PARAMS, COMPANY_NOT_FOUND, NOT_OWNER, COMPANY_NOT_OPERATING, MAX_STARS, COMPANY_IN_DEFAULT, as do prédio (10 §16) e INSUFFICIENT_FUNDS."""
    if not isinstance(company_id, int) or isinstance(company_id, bool) or not 0 < company_id < 2 ** 63:
        return _refuse("INVALID_PARAMS", company=repr(company_id)[:40])
    company = Company.objects.filter(pk=company_id).first()
    if company is None:
        return _refuse("COMPANY_NOT_FOUND", company=company_id)
    if company.status != CompanyStatus.OPERATING.value:
        return _refuse("COMPANY_NOT_OPERATING", company=company_id, status=company.status)
    if owner_of(company_id) != player_id:
        return _refuse("NOT_OWNER", company=company_id)
    target = company.stars + 1
    cost = cost_of(company.type, target)
    if cost is None:
        return _refuse("MAX_STARS", stars=company.stars)
    refusal = finance.default_refusal(company_id) or gates.stars_refusal(company_id, target)
    if refusal is not None:
        return refusal
    available = ledger.available_of(company_account(company_id).pk)
    if available < int(cost.value):
        return _refuse("INSUFFICIENT_FUNDS", required=int(cost.value), available=available, stars=target, explained=cost.to_dict())
    return None


def upgrade_company(player_id: int, company_id: Any) -> ActionResult:
    """Compra a próxima estrela. Recusas: PLAYER_NOT_FOUND e as de `upgrade_refusal`."""
    with transaction.atomic():
        if not list(Player.objects.select_for_update().filter(pk=player_id)):
            return _refuse("PLAYER_NOT_FOUND", player=player_id)
        if isinstance(company_id, int) and not isinstance(company_id, bool) and 0 < company_id < 2 ** 63:
            list(Company.objects.select_for_update().filter(pk=company_id))
        refusal = upgrade_refusal(player_id, company_id)
        if refusal is not None:
            return refusal
        company, now = Company.objects.get(pk=company_id), game_clock.now()
        target = company.stars + 1
        cost = cost_of(company.type, target)
        cents, key = int(cost.value), f"{REFERENCE_KIND}:{company_id}:{target}"
        paid = ledger.transfer(company_account(company_id).pk, ledger.union_account().pk, cents, Nature.COMPANY_UPGRADE, key=key, reference_kind=REFERENCE_KIND, reference_id=f"{company_id}:{target}",
                               at=now, actor=f"player:{player_id}", category=REFERENCE_KIND, operation="upgrade_company", explained=cost.to_dict())
        if not paid.ok:
            return _refuse(paid.code, **{**paid.detail, "required": cents})
        CompanyUpgrade.objects.create(company=company, stars=target, cost=cents, ledger_key=key, actor=player_id, at=now, explained=cost.to_dict())
        Company.objects.filter(pk=company_id).update(stars=target)
        return ActionResult(True, "OK", {"company": company_id, "stars": target, "cost": cents, "cost_explained": cost})


def progression() -> List[Dict[str, Any]]:
    """Medida da D-01: por estrela, quantas empresas a alcançaram, em quanto tempo desde a fundação e a concentração por Dono e por tipo."""
    out = []
    for stars in sorted(params.UPGRADE_COST_RATE):
        rows = list(CompanyUpgrade.objects.filter(stars=stars).select_related("company").order_by("at"))
        days = sorted((r.at - r.company.founded_at) / 86_400 for r in rows)
        owners, types = {}, {}
        for r in rows:
            owners[r.actor] = owners.get(r.actor, 0) + 1
            types[r.company.type] = types.get(r.company.type, 0) + 1
        out.append({"stars": stars, "companies": len(rows), "days_first": round(days[0], 2) if days else None, "days_median": round(days[len(days) // 2], 2) if days else None,
                    "largest_owner_share": round(max(owners.values()) / len(rows), 4) if rows else None, "by_type": types, "paid_cents": sum(r.cost for r in rows)})
    return out
