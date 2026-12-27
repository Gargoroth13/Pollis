"""
Cargos com efeito DIÁRIO (design/02 §9, §11.2): Engenheiro e Advogado (suporte) e Vendedor do Varejo.

Os dois trabalham (consomem Energia, recebem o salário do cargo, desenvolvem a skill relevante) e cada trabalho soma uma
contribuição ao efeito DIÁRIO da empresa (§9.1-9.2: "o bônus/efeito é diário e é reiniciado a cada novo ciclo diário"):

  - **Engenheiro** → bônus de eficiência produtiva do dia: a produção por trabalho dos funcionários de produção é multiplicada por
    `1 + bônus do dia` (`production.produce_on_work`). O §9.1 não põe teto artificial: o limite é estrutural (estrela × nº de
    Engenheiros × Energia).
  - **Advogado** → multiplicador de risco de Burnout dos funcionários da empresa (`1 − redução do dia`; piso de 1% aplicado por
    `players.rules`, §9.2), sobre os ganhos de Trabalhar e Estudar (não sobre o Lazer). Provedor registrado em `players.hooks`: vale
    para jogadores reais e Bots pelo mesmo caminho e aparece no detalhamento do Burnout da ação (20).

O Vendedor (§11.2) usa o mesmo registro: sua contribuição é a CAPACIDADE DE VENDA do dia (`retail.py` a consome).

Cada contribuição é um `SupportWork` imutável; o efeito do dia é a SOMA por (empresa, cargo, dia): reinicia sozinho no dia seguinte.
`contribution = base × fator de skill × fator de especialização` (mesma curva `[PROV]` da produção; números em `params`).

Quem se beneficia do Advogado: os OCUPANTES de cargos da empresa que não são o Dono (os "funcionários", 02 §9.2; o Dono não é um
emprego contratado, §16) — `[PROV]`, registrado em CHANGELOG_DEV. O efeito do dia vale para as ações que acontecem depois da
contribuição (a ordem das ações dentro do dia importa; a própria ação do Advogado usa o efeito acumulado até então).

PROTOCOLO: o hook roda com o jogador travado e trava a empresa (como os demais hooks de Trabalho) antes de gravar.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, Optional

from django.db.models import Count

from core.breakdown import Calc, Explained
from ledger.money import competence_day_of
from players.actions import Action
from players.hooks import (ActionHookContext, ActionHookRefusal, register_action_hook, register_block_provider,
                           register_burnout_risk_provider)
from players.models import Player
from skills.services import get_levels, specialization_value
from core.prepared import prepared

from . import capacity, params, production
from .constants import DAILY_EFFECT_KINDS, SUPPORT_POSITION_KINDS, PositionKind
from .jobs import current_job, relevant_skill
from .models import Company, SupportWork, WorkWage

SUPPORT_VALUES = DAILY_EFFECT_KINDS
ACTION_HOOK = "companies_support"
RISK_PROVIDER = "companies_lawyer"
BLOCK_PROVIDER = "companies_support"
LIMITED_KINDS = tuple(sorted(SUPPORT_POSITION_KINDS))    # os cargos de suporte com limite por estrela (02 §9)
_BASE = {PositionKind.ENGINEER.value: params.ENGINEER_BONUS_PER_WORK, PositionKind.LAWYER.value: params.LAWYER_REDUCTION_PER_WORK,
         PositionKind.SALESPERSON.value: params.SALES_CAPACITY_PER_WORK, PositionKind.ADMINISTRATOR.value: params.ADMINISTRATOR_CAPACITY_PER_WORK,
         PositionKind.ECONOMIST.value: params.ECONOMIST_CAPACITY_PER_WORK}


def specialization_key_of(kind: str, company_id: int, now: int) -> Optional[str]:
    """Especialização do cargo de suporte (02 §13): o Engenheiro, no produto da empresa; o Advogado, na própria atividade `[PROV]`."""
    if kind == PositionKind.ENGINEER.value:
        return production.active_product_key(company_id, now)
    if kind == PositionKind.LAWYER.value:
        return params.LAWYER_SPECIALIZATION_KEY
    if kind == PositionKind.SALESPERSON.value:
        return params.SALES_SPECIALIZATION_KEY
    if kind in (PositionKind.ADMINISTRATOR.value, PositionKind.ECONOMIST.value):
        return f"support:{kind}"
    return None


def contribution_of(kind: str, level: Decimal, specialization: Decimal, at: Optional[int] = None,
                    administration: Optional[Explained] = None) -> Explained:
    """Contribuição de UM trabalho ao efeito do dia (02 §9), com os fatores (20). `administration`: só o Vendedor (25 §25.1; ver `capacity`)."""
    skill = production.skill_factor(level, at)
    calc = (Calc(f"{kind}_base_per_work", _BASE[kind])
            .mul("skill_effect", skill.value, detail=skill)
            .mul("specialization_effect", 1 + Decimal(specialization) * params.SPECIALIZATION_PRODUCTION_PER_POINT))
    if administration is not None:
        calc.mul("administrative_efficiency", administration.value, detail=administration)
    return calc.result(at)


@prepared
def _contributions(company_id, kind, day):
    return SupportWork.objects.filter(company_id=company_id, kind=kind, competence_day=day).order_by().values_list("contribution")


def daily_total(company_id: int, kind: str, day: int) -> Dict[str, Any]:
    """Soma do dia da empresa para o cargo: {"works": n, "total": Decimal}."""
    rows = _contributions(company_id, str(getattr(kind, "value", kind)), day)
    return {"works": len(rows), "total": sum((c for c, in rows), Decimal(0))}


def daily_slots(company_id: int, kind: str, day: int) -> Dict[int, int]:
    """Vagas de suporte JÁ UTILIZADAS no dia: {id da vaga: nº de trabalhos}. Uma vaga encerrada (demissão) continua aqui."""
    rows = SupportWork.objects.filter(company_id=company_id, kind=kind, competence_day=day).values("position_id").annotate(n=Count("id"))
    return {r["position_id"]: r["n"] for r in rows}


def daily_slot_refusal(job, now: int) -> Optional[str]:
    """
    Limite diário do cargo de suporte (A-02; GD 2026-11-27): as vagas de Engenheiro/Advogado JÁ UTILIZADAS no dia continuam contando
    para o limite da estrela mesmo depois de uma demissão. Contratar substituto continua permitido; só que, se as vagas usadas no
    dia já esgotaram o limite, o substituto começa a contribuir no dia seguinte. Só LÊ.
    """
    if job is None or job.kind not in LIMITED_KINDS:
        return None
    used = daily_slots(job.company_id, job.kind, competence_day_of(now))
    if job.pk in used:
        return None                                           # a própria vaga já conta; segue trabalhando
    limit = params.SUPPORT_LIMIT_PER_STAR[Company.objects.values_list("stars", flat=True).get(pk=job.company_id)]
    return "SUPPORT_DAILY_LIMIT_REACHED" if len(used) >= limit else None


def block_provider(player: Player, action: Action, now: int, activity) -> Optional[str]:
    """Provedor de bloqueio (players.hooks): mostra no estado/Action Registry o limite diário do cargo de suporte."""
    return daily_slot_refusal(current_job(player.pk), now) if action is Action.WORK else None


def engineering_bonus(company_id: int, now: int) -> Explained:
    """Bônus de produção do dia: `total` do Engenheiro (0 sem trabalho). O multiplicador da produção é `1 + valor`."""
    day = competence_day_of(now)
    d = daily_total(company_id, PositionKind.ENGINEER.value, day)
    return (Calc("engineering_bonus_base", 0).add("engineer_works_today", d["total"]).result(now)
            if d["works"] else Calc("engineering_bonus_base", 0).result(now))


def lawyer_risk(company_id: int, now: int) -> Optional[Explained]:
    """Multiplicador de risco de Burnout do dia (1 − redução); None se nenhum Advogado trabalhou hoje. O piso de 1% é de `players`."""
    day = competence_day_of(now)
    d = daily_total(company_id, PositionKind.LAWYER.value, day)
    if not d["works"]:
        return None
    return Calc("burnout_risk_base", 1).add("lawyer_reduction_today", -d["total"]).result(now)


def status_of(company_id: int, now: int) -> Dict[str, Any]:
    """Estado dos cargos de suporte da empresa no dia (20)."""
    day = competence_day_of(now)
    return {"day": day, "engineer": daily_total(company_id, PositionKind.ENGINEER.value, day),
            "lawyer": daily_total(company_id, PositionKind.LAWYER.value, day),
            "engineering_bonus": engineering_bonus(company_id, now), "burnout_risk": lawyer_risk(company_id, now)}


def risk_provider(player: Player, action: Action, now: int) -> Optional[Explained]:
    """Provedor de risco de Burnout (players.hooks): o Advogado reduz Trabalhar e Estudar dos funcionários da empresa."""
    if action not in (Action.WORK, Action.STUDY):
        return None
    job = current_job(player.pk)
    if job is None:
        return None
    return lawyer_risk(job.company_id, now)


def record_support_work(ctx: ActionHookContext) -> Optional[Dict[str, Any]]:
    """Hook de `perform_action`: o Trabalho de Engenheiro/Advogado registra a contribuição do dia."""
    if ctx.action is not Action.WORK:
        return None
    player_id = ctx.player.pk
    job = current_job(player_id)
    if job is None or job.kind not in SUPPORT_VALUES:
        return None
    Company.objects.select_for_update().get(pk=job.company_id)                              # protocolo: jogador → empresa
    refused = daily_slot_refusal(job, ctx.now)                      # recalculado SOB o lock: duas contratações simultâneas não furam o limite
    if refused is not None:
        raise ActionHookRefusal(refused, company=job.company_id, kind=job.kind, source="support_hook")
    level = get_levels(player_id)[relevant_skill(job.kind)]
    key = specialization_key_of(job.kind, job.company_id, ctx.now)
    spec = specialization_value(player_id, key) if key else Decimal(0)
    selling = job.kind == PositionKind.SALESPERSON.value
    contribution = contribution_of(job.kind, level, spec, ctx.now, capacity.efficiency_of(job.company_id, ctx.now) if selling else None)
    sequence = WorkWage.objects.filter(player_id=player_id).count() + 1                     # o MESMO nº do salário desta ação
    work = SupportWork.objects.create(
        company_id=job.company_id, player_id=player_id, position=job, kind=job.kind, sequence=sequence,
        competence_day=competence_day_of(ctx.now), at=ctx.now, level=level, specialization=spec,
        contribution=contribution.value, explained=contribution.to_dict())
    return {"company": job.company_id, "kind": job.kind, "contribution": contribution, "support_work": work.pk,
            "day": work.competence_day}


def register() -> None:
    register_action_hook(ACTION_HOOK, record_support_work)
    register_block_provider(BLOCK_PROVIDER, block_provider)
    register_burnout_risk_provider(RISK_PROVIDER, risk_provider)
