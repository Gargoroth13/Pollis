"""
Salários das Empresas (design/02 §16; 24 §24.12-24.13; 01 §1.7; decisões do GD em `02` §25.2).

  - **Funcionário**: o salário do cargo é devido a CADA ação de Trabalhar (24 §24.13: "o salário de trabalho nasce no ato";
    01 §1.7: o limite é diário, não por clique). Roda como hook de `perform_action` (mesma transação do Trabalho, mesmo caminho
    de jogadores e bots). Natureza `WAGE`, pagador = conta da empresa.
  - **Dono**: o salário do cargo Dono é devido POR DIA, na folha do tick diário do mundo, em UM lote (24 §24.13). Natureza
    `OWNER_SALARY`, pagador = conta da empresa, competência = dia do tick.
  - **Caixa insuficiente**: política `PENDING` (GD 2026-10-19): vira obrigação registrada e auditável (`ledger.Obligation`),
    nunca dinheiro novo, nunca paga duas vezes (chave idempotente do pedido; quitação do registro). No tick diário a empresa
    quita o que o caixa permite, da competência mais antiga para a mais nova (R4), ANTES de pagar a folha do dia. Um Trabalho NÃO
    fura a fila (A-04; 24 §24.9): com obrigação mais antiga em aberto o registro monetário quita primeiro as antigas, na ordem, e só
    paga o salário novo na hora se o caixa sobrar; do contrário o salário novo vira obrigação atrás das demais.
  - `W`, `S`, `T`: `limits_for` é o provedor registrado no registro monetário sob demanda (`ensure_limits_provider`), para não
    colidir com um provedor de outro sistema. W e T vêm da lei em vigor (`legal`; padrões do `11` §11.1); S vem de `skills`.

PROTOCOLO: o hook roda com o jogador já travado e trava a empresa antes do registro monetário. A folha (tick, sem jogador) trava, nesta
ordem, contadores (jogador, dia) e contas (id crescente) ANTES de liquidar — a mesma ordem de quem paga um Trabalho.
"""
from __future__ import annotations

from decimal import ROUND_DOWN, Decimal
from typing import Any, Callable, Dict, List, Optional, Tuple

from django.db import transaction

from core import clock as game_clock, ticks
from core.timeline import Tick, TickKind
from ledger import obligations, remuneration
from ledger import services as ledger
from ledger.constants import AccountKind, Nature, ObligationStatus, Policy
from ledger.models import Account, Obligation, RemunerationCounter
from ledger.money import competence_day_of
from players.actions import Action
from players.hooks import ActionHookContext, ActionHookRefusal, ActivityContext, register_action_hook, register_activity_provider
from players.models import Player
from players.services import ActionResult
from skills.constants import Skill

from . import finance, legal, params
from .constants import CompanyStatus, CompanyType, PositionKind, PositionStatus
from .jobs import current_job, relevant_skill
from .models import Company, OwnerPayReactivation, OwnerPayRenunciation, OwnerPayrollSuspension, Position, WorkWage
from .services import company_account

WAGE_HOOK = "companies_work_wage"
ACTIVITY_PROVIDER = "companies_job"
TICK_NAME = "companies_daily_payroll"


# --- limites W / S / T --------------------------------------------------------------------------------------------------

_wage_skills: Dict[str, Callable[[int], Optional[Skill]]] = {}


def register_wage_skill(name: str, fn: Callable[[int], Optional[Skill]]) -> None:
    """Empregador fora das empresas (escola pública): `fn(jogador)` → a skill relevante do cargo dele, ou None se ele não trabalha lá."""
    _wage_skills[name] = fn


def limits_for(player_id: int, nature: Nature, at: int) -> Tuple[int, int, Optional[int]]:
    """
    (W, S, T) em centavos (24 §24.12): `W` e `T` dos padrões das leis (11 §11.1); `S` = nível da skill relevante × 1,5 (01 §1.7) da
    skill do cargo: do emprego para `WAGE`, do cargo Dono para `OWNER_SALARY`. Outras naturezas são de outros sistemas (militar,
    político) e ainda não têm provedor: recusa explícita, nunca um valor inventado.
    """
    if nature == Nature.WAGE:
        job = current_job(player_id)
        elsewhere = next((s for s in (fn(player_id) for fn in _wage_skills.values()) if s is not None), None) if job is None else None
        if elsewhere is not None:
            s_cents = int((Decimal(salary_cap(player_id, elsewhere)) * 100).to_integral_value(rounding=ROUND_DOWN))
            return legal.minimum_wage(), s_cents, legal.wage_ceiling()
        if job is None:
            raise ValueError(f"limite de salário de trabalho sem emprego: jogador {player_id}")
        return caps_for(player_id, PositionKind(job.kind))
    if nature == Nature.OWNER_SALARY:
        return caps_for(player_id, PositionKind.OWNER)
    if nature == Nature.MILITARY_PAY:                                        # S pelo Físico (11 §11.1.0)
        s_cents = int((Decimal(salary_cap(player_id, Skill.PHYSICAL)) * 100).to_integral_value(rounding=ROUND_DOWN))
        return legal.minimum_wage(), s_cents, legal.wage_ceiling()
    if nature == Nature.POLITICAL_SALARY:                                    # não consome S; só o teto legal T (11 §11.1.0)
        return legal.minimum_wage(), 0, legal.wage_ceiling()
    raise ValueError(f"natureza sem provedor de limites nas Empresas: {nature.value}")


def salary_cap(player_id: int, skill: Skill) -> Decimal:
    from skills.services import salary_cap_for
    return salary_cap_for(player_id, skill).value


def caps_for(player_id: int, kind: PositionKind) -> Tuple[int, int, Optional[int]]:
    """(W, S, T) do jogador ocupando este tipo de cargo; também usado pela folha potencial (25 §25.3), antes de o vínculo existir."""
    s_reais = salary_cap(player_id, relevant_skill(kind))
    s_cents = int((Decimal(s_reais) * 100).to_integral_value(rounding=ROUND_DOWN))
    return legal.minimum_wage(), s_cents, legal.wage_ceiling()


def ensure_limits_provider() -> None:
    if not remuneration.limits_provider_registered():
        remuneration.register_limits_provider(limits_for)


# --- salário do Trabalho ------------------------------------------------------------------------------------------------

def activity_for(player: Player, action: Action, now: int) -> Optional[ActivityContext]:
    """Contexto do Trabalho de quem tem emprego (02 §6): a skill relevante do cargo é a que ele desenvolve (01 §1.1, §1.8)."""
    if action is not Action.WORK:
        return None
    job = current_job(player.pk)
    if job is None:
        return None
    from . import construction, production, support
    if job.kind == PositionKind.WORKER.value and job.company.type == CompanyType.CONSTRUCTION.value:
        project = construction.active_project_key(job.company_id)                # Construtora: especialização no projeto
        specialization = construction.specialization_key_of(project) if project else None
    elif job.kind == PositionKind.WORKER.value:
        specialization = production.active_product_key(job.company_id, now)      # 02 §13: especialização por produto trabalhado
    else:
        specialization = support.specialization_key_of(job.kind, job.company_id, now)    # Engenheiro: produto; Advogado: atividade
    return ActivityContext(skills=(relevant_skill(job.kind).value,), specialization_key=specialization)


def pay_work_wage(ctx: ActionHookContext) -> Optional[Dict[str, Any]]:
    """Hook de `perform_action`: o Trabalho de um funcionário gera o salário do cargo. Sem emprego: nada (Trabalho livre, P0.04)."""
    if ctx.action is not Action.WORK:
        return None
    player_id = ctx.player.pk
    job = current_job(player_id)
    if job is None:
        return None
    ensure_limits_provider()
    Company.objects.select_for_update().filter(pk=job.company_id).first()                        # protocolo: jogador → empresa
    if finance.suspended(job.company_id, ctx.now):                    # a insolvência pode ter chegado entre o bloqueio e a trava (25 §25.2)
        raise ActionHookRefusal("COMPANY_INSOLVENT", company=job.company_id, source="wage_hook")
    sequence = WorkWage.objects.filter(player_id=player_id).count() + 1
    key = f"work_wage:{player_id}:{sequence}"
    paid = remuneration.pay_remuneration_now(
        key=key, player_id=player_id, payer_id=company_account(job.company_id).pk, nature=Nature.WAGE, due=job.salary,
        earned_at=ctx.now, policy=Policy.PENDING, reference_kind="work_wage", reference_id=f"{player_id}:{sequence}",
        tax_rate=legal.income_tax_rate(), tax_territory=ledger.territory_str(legal.tax_city(job.company_id)))
    if not paid.ok:
        raise RuntimeError(f"salário de trabalho recusado pelo registro monetário: {paid.code} {paid.detail}")
    WorkWage.objects.create(player_id=player_id, position=job, company_id=job.company_id, sequence=sequence, due=job.salary,
                            request_key=key, at=ctx.now)
    d = paid.detail
    return {"company": job.company_id, "position": job.pk, "sequence": sequence, "due": job.salary,
            "recognized": d["recognized"], "discarded": d["discarded"], "paid": d["paid"], "pending": d["pending"], "tax": d["tax"], "net": d["net"],
            "explained": d["explained"]}


# --- folha diária do Dono -----------------------------------------------------------------------------------------------

def _lock_for_payroll(day: int, owner_by_company: Dict[int, int], debt_companies: List[int]) -> Dict[int, Account]:
    """Contadores (jogador, dia) e depois contas, em ordem crescente: a ordem de quem paga um Trabalho (sem deadlock)."""
    for player_id in sorted(set(owner_by_company.values())):
        RemunerationCounter.objects.get_or_create(player_id=player_id, competence_day=day)
    for player_id in sorted(set(owner_by_company.values())):
        RemunerationCounter.objects.select_for_update().get(player_id=player_id, competence_day=day)
    company_ids = sorted(set(owner_by_company) | set(debt_companies))
    ids = {ledger.get_or_create_account(AccountKind.COMPANY, c).pk for c in company_ids}
    ids |= {ledger.player_account(p).pk for p in set(owner_by_company.values())}
    creditors = Obligation.objects.filter(status=ObligationStatus.OPEN.value, debtor_id__in=ids).values_list("creditor_id", flat=True)
    ids |= set(creditors)
    ids.add(ledger.union_account().pk)
    return {a.pk: a for a in Account.objects.select_for_update().filter(pk__in=sorted(ids)).order_by("pk")}


def renunciation_refusal(player_id: int, company_id: Any) -> Optional[ActionResult]:
    if not _company_id_ok(company_id):
        return ActionResult(False, "INVALID_PARAMS", {"company": repr(company_id)[:40]})
    if not Company.objects.filter(pk=company_id).exists():
        return ActionResult(False, "COMPANY_NOT_FOUND", {"company": company_id})
    position = Position.objects.filter(company_id=company_id, kind=PositionKind.OWNER.value, holder_id=player_id, company__status=CompanyStatus.OPERATING.value).first()
    if position is None:
        return ActionResult(False, "NOT_OWNER", {"company": company_id})
    if position.salary == 0:
        return ActionResult(False, "NO_OWNER_SALARY", {"company": company_id})
    if has_renounced(company_id, player_id):
        return ActionResult(False, "ALREADY_RENOUNCED", {"company": company_id})
    return None


def _company_id_ok(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value < 2 ** 63


def has_renounced(company_id: int, player_id: int) -> bool:
    """Há renúncia em vigor (sem reativação posterior)?"""
    return running_renunciation(company_id, player_id) is not None


def running_renunciation(company_id: int, player_id: int) -> Optional[OwnerPayRenunciation]:
    return OwnerPayRenunciation.objects.filter(company_id=company_id, player_id=player_id, reactivation=None).first()


def reactivation_refusal(player_id: int, company_id: Any) -> Optional[ActionResult]:
    """P-04 (GD 2026-12-27): só depois de 7 dias de jogo da renúncia e com a empresa financeiramente REGULAR."""
    if not _company_id_ok(company_id):
        return ActionResult(False, "INVALID_PARAMS", {"company": repr(company_id)[:40]})
    if not Company.objects.filter(pk=company_id).exists():
        return ActionResult(False, "COMPANY_NOT_FOUND", {"company": company_id})
    if not Position.objects.filter(company_id=company_id, kind=PositionKind.OWNER.value, holder_id=player_id, company__status=CompanyStatus.OPERATING.value).exists():
        return ActionResult(False, "NOT_OWNER", {"company": company_id})
    row = running_renunciation(company_id, player_id)
    if row is None:
        return ActionResult(False, "NOT_RENOUNCED", {"company": company_id})
    now, free_at = game_clock.now(), row.at + params.OWNER_PAY_REACTIVATION_SECONDS
    if now < free_at:
        return ActionResult(False, "COOLDOWN_ACTIVE", {"company": company_id, "until": free_at, "remaining": free_at - now})
    return finance.default_refusal(company_id, now)


def reactivate_owner_pay(player_id: int, company_id: Any) -> ActionResult:
    """O Dono volta a ter remuneração, a partir da PRÓXIMA folha. Nada do período de renúncia nasce depois. Recusas: as de `reactivation_refusal`."""
    with transaction.atomic():
        if not list(Player.objects.select_for_update().filter(pk=player_id)):
            return ActionResult(False, "PLAYER_NOT_FOUND", {"player": player_id})
        if _company_id_ok(company_id):
            list(Company.objects.select_for_update().filter(pk=company_id))
        refusal = reactivation_refusal(player_id, company_id)
        if refusal is not None:
            return refusal
        position = Position.objects.get(company_id=company_id, kind=PositionKind.OWNER.value)
        OwnerPayReactivation.objects.create(renunciation=running_renunciation(company_id, player_id), salary=position.salary, at=game_clock.now())
        return ActionResult(True, "OK", {"company": company_id, "salary_per_day": position.salary})


def renounce_owner_pay(player_id: int, company_id: Any) -> ActionResult:
    """
    O Dono abre mão da própria remuneração FUTURA nesta empresa (D-11). Não toca em dívida já nascida, nem na de outros funcionários, nem na fila de credores, nem no lucro.
    Recusas: PLAYER_NOT_FOUND, INVALID_PARAMS, COMPANY_NOT_FOUND, NOT_OWNER, NO_OWNER_SALARY, ALREADY_RENOUNCED.
    """
    with transaction.atomic():
        if not list(Player.objects.select_for_update().filter(pk=player_id)):
            return ActionResult(False, "PLAYER_NOT_FOUND", {"player": player_id})
        if _company_id_ok(company_id):
            list(Company.objects.select_for_update().filter(pk=company_id))
        refusal = renunciation_refusal(player_id, company_id)
        if refusal is not None:
            return refusal
        now = game_clock.now()
        position = Position.objects.get(company_id=company_id, kind=PositionKind.OWNER.value)
        OwnerPayRenunciation.objects.create(company_id=company_id, player_id=player_id, salary_then=position.salary, at=now)
        owed = Obligation.objects.filter(debtor=company_account(company_id), creditor__owner_id=player_id, creditor__kind=AccountKind.PLAYER.value, nature=Nature.OWNER_SALARY.value,
                                         status=ObligationStatus.OPEN.value)
        return ActionResult(True, "OK", {"company": company_id, "salary_per_day": position.salary, "still_owed": sum(o.amount_due - o.amount_paid for o in owed)})


def run_daily_payroll(at: int) -> Dict[str, Any]:
    """
    Folha do dia que abre em `at` (tick diário do mundo): 1) cada empresa com obrigações abertas quita o que o caixa permite
    (mais antiga primeiro); 2) o salário do Dono de cada empresa vira UM pedido de remuneração e o lote é liquidado de uma vez.
    Idempotente: chaves por (empresa, dia). Falha do registro monetário levanta: o tick do mundo desfaz e não avança.
    """
    ensure_limits_provider()
    day = competence_day_of(at)
    owners = list(Position.objects.filter(kind=PositionKind.OWNER.value, status=PositionStatus.FILLED.value, salary__gt=0,
                                          company__founded_at__lt=at, company__status=CompanyStatus.OPERATING.value).order_by("company_id")
                  .values_list("company_id", "holder_id", "salary"))
    owner_by_company = {c: h for c, h, _ in owners}
    debtors = Obligation.objects.filter(status=ObligationStatus.OPEN.value, debtor__kind=AccountKind.COMPANY.value) \
        .values_list("debtor__owner_id", flat=True)
    debt_companies = sorted(set(debtors))
    if not owners and not debt_companies:
        return {"day": day, "settled": [], "payroll": {"count": 0}}
    with transaction.atomic():
        _lock_for_payroll(day, owner_by_company, debt_companies)
        settled = []
        for company_id in debt_companies:
            result = finance.apply_cash_to_debts(company_id, batch_key=f"company_debts:{day}:{company_id}", at=at)
            if result is not None and result["paid"]:
                settled.append({"company": company_id, "total_gross": result["total_gross"]})
        keys = []
        renounced = set(OwnerPayRenunciation.objects.filter(at__lt=at).exclude(reactivation__at__lt=at).values_list("company_id", "player_id"))
        for company_id, holder_id, salary in owners:
            if (company_id, holder_id) in renounced:         # D-11: a renúncia impede obrigações NOVAS; as que já nasceram seguem devidas
                continue
            state = finance.state_of(company_id, at)
            if state in finance.SUSPENDED_STATES:            # insolvente: nenhuma nova obrigação salarial, nem a do Dono (25 §25.2-25.3)
                OwnerPayrollSuspension.objects.get_or_create(company_id=company_id, competence_day=day, defaults={"state": state.value, "at": at})
                continue
            key = f"owner_salary:{company_id}:{day}"
            submitted = remuneration.submit_remuneration(
                key=key, player_id=holder_id, payer_id=company_account(company_id).pk, nature=Nature.OWNER_SALARY, due=salary,
                earned_at=at, policy=Policy.PENDING, reference_kind="owner_payroll", reference_id=f"{company_id}:{day}",
                tax_rate=legal.income_tax_rate(), competence_day=day, tax_territory=ledger.territory_str(legal.tax_city(company_id)))
            if not submitted.ok:
                raise RuntimeError(f"folha do Dono da empresa {company_id}: {submitted.code} {submitted.detail}")
            keys.append(key)
        done = remuneration.liquidate_remuneration(batch=f"owner_payroll:{day}", at=at, keys=keys)
        if not done.ok:
            raise RuntimeError(f"liquidação da folha do dia {day}: {done.code} {done.detail}")
    return {"day": day, "settled": settled, "payroll": {"count": done.detail["count"], "processed": done.detail["processed"]}}


def _daily_tick(tick: Tick, ctx: Any) -> None:
    run_daily_payroll(tick.at)


def register() -> None:
    """Liga as Empresas ao Trabalho (hook + atividade) e ao tick diário do mundo. Chamado por `CompaniesConfig.ready`."""
    register_action_hook(WAGE_HOOK, pay_work_wage)
    register_activity_provider(ACTIVITY_PROVIDER, activity_for)
    ticks.register(ticks.WORLD, TickKind.DAILY, TICK_NAME, priority=50)(_daily_tick)
