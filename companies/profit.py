"""
Distribuição de lucros ao Dono (design/02, complemento D; GD 2026-11-27). Mecanismo SEPARADO do salário do Dono.

LUCRO DISTRIBUÍVEL, em regime de CAIXA, calculado só dos lançamentos da conta da empresa (capital aportado não é lucro):

    LO = receitas operacionais − despesas operacionais (desde a fundação)
    LD = LO − distribuições brutas anteriores
    distribuível = max(0, min(LD, caixa disponível − obrigações abertas − compromissos a vencer − 7 × folha potencial diária))

Classificação por natureza na tabela do complemento D: entrada que não é receita listada nunca vira lucro; saída que não é amortização de
empréstimo nem distribuição é despesa (regra conservadora); estorno desfaz o efeito do lançamento original. "Caixa disponível" já desconta
reservas. Compromissos a vencer: tudo o que falta pagar dos contratos em vigor da empresa (provedor registrado por `contracts`).

A distribuição é transferência de dinheiro existente (`PROFIT_DISTRIBUTION`) com imposto de renda retido na fonte sobre o bruto. Não consome os
contadores salariais e não é limitada por W, S ou T. A empresa precisa estar REGULAR (25 §25.2).

PROTOCOLO: jogador → empresa → registro monetário. Todo Trabalho e toda folha travam a empresa antes de lançar, então o cálculo sob a trava é estável.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Tuple

from django.db import transaction
from django.db.models import Sum

from core import clock as game_clock
from core.prepared import first, prepared
from core.breakdown import Calc, Explained
from ledger import services as ledger
from ledger.constants import MAX_AMOUNT, Nature
from ledger.models import Entry
from ledger.money import percent_of
from players.models import Player
from players.services import ActionResult

from . import finance, legal, params
from .constants import PROFIT_REFERENCE
from .models import Company, ProfitDistribution
from .services import company_account, owner_of

_INT64 = 2 ** 63
OPERATING_REVENUE = frozenset({Nature.SALE, Nature.PUBLIC_WORKS_PAYMENT, Nature.SUBSIDY, Nature.REIMBURSEMENT, Nature.INDEMNITY})
NOT_AN_EXPENSE = frozenset({Nature.LOAN_REPAYMENT, Nature.PROFIT_DISTRIBUTION})      # amortização do principal; distribuição (contada à parte)

CommitmentProvider = Callable[[int], int]
_commitments: Dict[str, CommitmentProvider] = {}


def register_commitment_provider(name: str, fn: CommitmentProvider) -> None:
    """`fn(company_id)` → centavos que a empresa já se comprometeu a pagar e que ainda não venceram."""
    if name in _commitments:
        raise ValueError(f"provedor de compromissos duplicado: {name}")
    _commitments[name] = fn


def unregister_commitment_provider(name: str) -> None:       # para testes
    _commitments.pop(name, None)


def commitments_of(company_id: int) -> int:
    return sum(_commitments[name](company_id) for name in sorted(_commitments))


def _refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


# --- lucro acumulado --------------------------------------------------------------------------------------------------------

def _effect(account_id: int, entry: Entry) -> Tuple[int, int]:
    """(receita, despesa) operacional de UM lançamento na conta da empresa."""
    nature = Nature(entry.nature)
    if entry.reference_kind == PROFIT_REFERENCE:
        return 0, 0
    if entry.to_account_id == account_id:
        return (entry.amount, 0) if nature in OPERATING_REVENUE else (0, 0)
    return (0, 0) if nature in NOT_AN_EXPENSE else (0, entry.amount)


def operating_result(company_id: int, before_seq: Optional[int] = None) -> Tuple[int, int]:
    """(receitas, despesas) operacionais acumuladas, recalculadas do registro monetário (não há saldo de lucro guardado); `before_seq`: auditoria."""
    account_id = company_account(company_id).pk
    until = 2 ** 62 if before_seq is None else before_seq                          # sem corte: maior do que qualquer sequência
    revenue, expenses = (first(q(account_id, until)) for q in (_revenue, _expenses))
    revenue, expenses = 0 if revenue is None else int(revenue[0]), 0 if expenses is None else int(expenses[0])
    for query in (_reversals_in, _reversals_out):
        for e in query(account_id, until):
            if e.reverses is not None:
                r, x = _effect(account_id, e.reverses)
                revenue, expenses = revenue - r, expenses - x
    return revenue, expenses


def _normal(until):
    return Entry.objects.filter(seq__lt=until).exclude(nature=Nature.REVERSAL.value).exclude(reference_kind=PROFIT_REFERENCE).order_by()


@prepared
def _revenue(account_id, until):
    return _normal(until).filter(to_account_id=account_id, nature__in=[n.value for n in OPERATING_REVENUE]).values("to_account_id").annotate(s=Sum("amount")).values_list("s")


@prepared
def _expenses(account_id, until):
    return _normal(until).filter(from_account_id=account_id).exclude(nature__in=[n.value for n in NOT_AN_EXPENSE]).values("from_account_id").annotate(s=Sum("amount")).values_list("s")


@prepared
def _reversals_in(account_id, until):
    return Entry.objects.filter(seq__lt=until, nature=Nature.REVERSAL.value, to_account_id=account_id).select_related("reverses").order_by("seq")


@prepared
def _reversals_out(account_id, until):
    return Entry.objects.filter(seq__lt=until, nature=Nature.REVERSAL.value, from_account_id=account_id).select_related("reverses").order_by("seq")


def distributed_before(company_id: int) -> int:
    return ProfitDistribution.objects.filter(company_id=company_id).aggregate(s=Sum("gross"))["s"] or 0


def distributable(company_id: int, at: Optional[int] = None) -> Explained:
    """Lucro distribuível agora, com os fatores e o que o limitou (20)."""
    account_id = company_account(company_id).pk
    revenue, expenses = operating_result(company_id)
    profit = (Calc("operating_revenue", revenue).add("operating_expenses", -expenses)
              .add("previous_distributions", -distributed_before(company_id)).result(at))
    payroll = finance.potential_payroll(company_id, at=at)
    room = (Calc("available_cash", ledger.available_of(account_id))
            .add("open_obligations", -ledger.pending_total(account_id))
            .add("commitments_to_come", -commitments_of(company_id))
            .add("payroll_reserve", -int(payroll.value) * params.PROFIT_PAYROLL_RESERVE_DAYS, detail=payroll).result(at))
    return (Calc("distributable_base", 0).add("undistributed_profit", profit.value, detail=profit)
            .add("cash_shortfall", min(0, int(room.value) - int(profit.value)), detail=room).floor("no_negative", 0).result(at))


# --- distribuir -------------------------------------------------------------------------------------------------------------

def distribution_refusal(player_id: int, company_id: Any, amount: Any) -> Optional[ActionResult]:
    """Recusas que só LEEM (a execução usa as mesmas)."""
    if not _is_int(company_id) or not -_INT64 <= company_id < _INT64:
        return _refuse("INVALID_PARAMS", company=repr(company_id)[:40])
    if not _is_int(amount) or not 0 < amount <= MAX_AMOUNT:
        return _refuse("INVALID_AMOUNT", amount=repr(amount)[:40])
    if not Company.objects.filter(pk=company_id).exists():
        return _refuse("COMPANY_NOT_FOUND", company=company_id)
    if owner_of(company_id) != player_id:
        return _refuse("NOT_OWNER", company=company_id)
    now = game_clock.now()
    refusal = finance.default_refusal(company_id, now)
    if refusal is not None:
        return refusal
    limit = distributable(company_id, now)
    if amount > limit.value:
        return _refuse("PROFIT_NOT_DISTRIBUTABLE", company=company_id, amount=amount, distributable=int(limit.value), explained=limit.to_dict())
    return None


def distribute_profit(player_id: int, company_id: Any, amount: Any) -> ActionResult:
    """
    O Dono distribui `amount` (bruto, centavos) do lucro da empresa a si mesmo, com imposto de renda retido na fonte. Recusas: PLAYER_NOT_FOUND,
    INVALID_PARAMS, INVALID_AMOUNT, COMPANY_NOT_FOUND, NOT_OWNER, COMPANY_IN_DEFAULT, PROFIT_NOT_DISTRIBUTABLE.
    """
    if not Player.objects.filter(pk=player_id).exists():
        return _refuse("PLAYER_NOT_FOUND", player=player_id)
    with transaction.atomic():
        Player.objects.select_for_update().get(pk=player_id)                                    # protocolo: jogador → empresa
        if _is_int(company_id) and -_INT64 <= company_id < _INT64:
            Company.objects.select_for_update().filter(pk=company_id).first()
        refusal = distribution_refusal(player_id, company_id, amount)
        if refusal is not None:
            return refusal
        now = game_clock.now()
        rate = legal.income_tax_rate()
        limit = distributable(company_id, now)
        sequence = ProfitDistribution.objects.filter(company_id=company_id).count() + 1
        key = f"{PROFIT_REFERENCE}:{company_id}:{sequence}"
        paid = ledger.post_taxed_payment(
            company_account(company_id).pk, ledger.player_account(player_id).pk, amount, nature=Nature.PROFIT_DISTRIBUTION,
            tax_rate=rate, tax_nature=Nature.TAX_INCOME, key=key, reference_kind=PROFIT_REFERENCE,
            reference_id=f"{company_id}:{sequence}", at=now, actor=f"player:{player_id}", category=PROFIT_REFERENCE, operation="distribute_profit")
        if not paid.ok:
            return _refuse(paid.code, **{**paid.detail, "amount": amount})
        tax = percent_of(amount, rate)
        row = ProfitDistribution.objects.create(company_id=company_id, player_id=player_id, sequence=sequence, gross=amount, tax=tax,
                                                distributable_before=int(limit.value), ledger_key=key, at=now, explained=limit.to_dict())
        return ActionResult(True, "OK", {"distribution": row.pk, "company": company_id, "gross": amount, "tax": tax, "net": amount - tax,
                                         "distributable_before": int(limit.value), "explained": limit})
