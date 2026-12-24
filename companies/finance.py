"""
Situação financeira da empresa (design/25 §25.2-25.4): estado, episódio de inadimplência, folha potencial e fila por categoria.

ESTADO (sempre DERIVADO do registro monetário, nunca guardado): sem obrigação vencida → `REGULAR`; com obrigação vencida →
`DEFAULT` (inadimplente); há 3 dias → `INSOLVENT`; há 7 → `RECOVERY` (recuperação financeira: mesmas restrições da insolvência); há 30 →
`BANKRUPTCY_DUE` (falência a decretar). No `ledger`, `Obligation` aberta JÁ É dívida vencida (24 §24.9); parcela futura não existe lá.

RELÓGIO (D-10, GD 2026-12-24): a obrigação vencida mais antiga que AINDA EXISTE e não foi quitada; pagamento parcial não o reinicia. Dívida cancelada por erro ou perdoada
deixa de contar, porque deixou de existir. Dívida trocada por outra (declarada ou reaberta com o mesmo credor e a mesma origem) passa a data dela à nova: `Obligation.overdue_since`.

EPISÓDIO (`FinancialEpisode`): trilha pública de quando a empresa entrou em inadimplência e saiu; mantida pelo gancho de fim de operação do
registro monetário, na mesma transação. Não é a fonte do estado (o estado sai das obrigações); serve à auditoria, ao histórico e à
responsabilidade do proprietário anterior (§25.6).

FILA (§25.4): na inadimplência paga-se por categoria — salários, impostos, contratuais, empréstimos — e, por último, a remuneração do Dono,
subordinada às dívidas vencidas (§25.3); dentro da categoria, a mais antiga primeiro. O `ledger` pergunta a ordem por um provedor e não
conhece estado de empresa. Caixa novo é aplicado sozinho nas dívidas (F9): logo após o commit da operação que o trouxe e, como garantia, no
tick diário.

FOLHA POTENCIAL (§25.3): soma, por ocupante, do máximo que ele pode receber em um dia: `min(salário × trabalhos possíveis, max(W, S), T)`;
o Dono entra com `min(salário diário, max(W, S), T)`. Trabalhos possíveis = Energia cheia + regeneração máxima do dia ÷ custo do Trabalhar.
"""
from __future__ import annotations

import contextvars
import enum
from decimal import ROUND_FLOOR, Decimal
from core.readscope import memo
from typing import Any, Callable, Dict, FrozenSet, Optional

from django.db import transaction
from django.db.models import Min

from core import clock as game_clock
from core.breakdown import Calc, Explained
from core.timeline import SECONDS_PER_DAY, SECONDS_PER_TEN_MINUTES
from ledger import hooks as ledger_hooks
from ledger import obligations, services as ledger
from ledger.constants import TAX_NATURES, AccountKind, Nature, ObligationStatus
from ledger.models import Account, Obligation, Transaction
from players.actions import Action
from players.balance import get_balance
from players.hooks import register_block_provider
from players.models import Player
from players.services import ActionResult
from core.prepared import first, prepared

from . import params
from .constants import CompanyStatus, PositionKind, PositionStatus
from .models import FinancialEpisode, OwnerPayRenunciation, Position

HOOK = "companies_finance"
_settling: contextvars.ContextVar[bool] = contextvars.ContextVar("companies_auto_settling", default=False)


class FinancialState(str, enum.Enum):
    REGULAR = "regular"
    DEFAULT = "default"                    # inadimplente
    INSOLVENT = "insolvent"                # ≥ 3 dias
    RECOVERY = "recovery"                  # ≥ 7 dias: recuperação financeira
    BANKRUPTCY_DUE = "bankruptcy_due"      # ≥ 30 dias: falência a decretar


SUSPENDED_STATES = frozenset({FinancialState.INSOLVENT, FinancialState.RECOVERY, FinancialState.BANKRUPTCY_DUE})


class PaymentCategory(enum.IntEnum):
    SALARIES = 1
    TAXES = 2
    CONTRACTS = 3
    LOANS = 4
    OWNER_PAY = 5          # subordinada às dívidas vencidas (25 §25.3)


_LOANS = frozenset({Nature.LOAN_PRINCIPAL, Nature.LOAN_REPAYMENT, Nature.LOAN_INTEREST})
_SALARIES = frozenset({Nature.WAGE, Nature.MILITARY_PAY, Nature.POLITICAL_SALARY})


def category_of(nature: Nature) -> PaymentCategory:
    """Categoria da obrigação pela natureza (25 §25.4). O imposto retido viaja DENTRO da obrigação salarial: não é contado de novo."""
    if nature is Nature.OWNER_SALARY:
        return PaymentCategory.OWNER_PAY
    if nature in _SALARIES:
        return PaymentCategory.SALARIES
    if nature in TAX_NATURES:
        return PaymentCategory.TAXES
    if nature in _LOANS:
        return PaymentCategory.LOANS
    return PaymentCategory.CONTRACTS


def _refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


# --- estado ---------------------------------------------------------------------------------------------------------------

@prepared
def _company_account(company_id):
    return Account.objects.filter(kind=AccountKind.COMPANY.value, owner_id=company_id).order_by("pk")[:1]


def _account(company_id: int) -> Optional[Account]:
    return first(_company_account(company_id))


@prepared
def _open_since(account_id):
    return Obligation.objects.filter(debtor_id=account_id, status=ObligationStatus.OPEN.value).order_by("overdue_since").values_list("overdue_since")[:1]


@memo
def default_since(company_id: int) -> Optional[int]:
    """Instante de jogo em que começou a dívida que rege o relógio; None = nenhuma obrigação vencida."""
    account = _account(company_id)
    if account is None:
        return None
    since = first([at for at, in _open_since(account.pk)])
    if since is None:
        return None
    return since


def state_for(since: Optional[int], now: int) -> FinancialState:
    """Função pura dos prazos `[PROV]` (25 §25.2)."""
    if since is None:
        return FinancialState.REGULAR
    age = now - since
    if age >= params.BANKRUPTCY_AFTER_SECONDS:
        return FinancialState.BANKRUPTCY_DUE
    if age >= params.RECOVERY_AFTER_SECONDS:
        return FinancialState.RECOVERY
    return FinancialState.INSOLVENT if age >= params.INSOLVENCY_AFTER_SECONDS else FinancialState.DEFAULT


def state_of(company_id: int, now: Optional[int] = None) -> FinancialState:
    return state_for(default_since(company_id), game_clock.now() if now is None else now)


def default_refusal(company_id: int, now: Optional[int] = None) -> Optional[ActionResult]:
    """Restrições que valem desde o INÍCIO da inadimplência (§25.2): contratar, melhorar, trocar a produção, distribuir lucro."""
    now = game_clock.now() if now is None else now
    since = default_since(company_id)
    state = state_for(since, now)
    if state is FinancialState.REGULAR:
        return None
    return _refuse("COMPANY_IN_DEFAULT", company=company_id, state=state.value, since=since,
                   owed=ledger.pending_total(_account(company_id).pk))


def suspended(company_id: int, now: Optional[int] = None) -> bool:
    """Produção e atividades que geram salário suspensas (§25.2: a partir da insolvência)."""
    return state_of(company_id, now) in SUSPENDED_STATES


FounderCheck = Callable[[int, int], Optional[ActionResult]]
_founder_checks: Dict[str, FounderCheck] = {}


def register_founder_check(name: str, fn: FounderCheck) -> None:
    """`fn(jogador, instante)` → recusa para fundar (liquidação pendente e cooldown de falência: app `insolvency`), ou None."""
    if name in _founder_checks:
        raise ValueError(f"verificação de fundador duplicada: {name}")
    _founder_checks[name] = fn


def unregister_founder_check(name: str) -> None:        # para testes
    _founder_checks.pop(name, None)


def founder_refusal(player_id: int, now: Optional[int] = None) -> Optional[ActionResult]:
    """Quem é Dono de empresa insolvente ou em liquidação, ou cumpre cooldown de falência, não funda outra (§25.6)."""
    now = game_clock.now() if now is None else now
    for company_id in Position.objects.filter(kind=PositionKind.OWNER.value, holder_id=player_id, company__status=CompanyStatus.OPERATING.value) \
            .order_by("company_id").values_list("company_id", flat=True):
        state = state_of(company_id, now)
        if state in SUSPENDED_STATES:
            return _refuse("OWNER_COMPANY_INSOLVENT", company=company_id, state=state.value)
    for name in sorted(_founder_checks):
        refusal = _founder_checks[name](player_id, now)
        if refusal is not None:
            return refusal
    return None


def public_status(company_id: int, now: Optional[int] = None) -> Dict[str, Any]:
    """Situação financeira PÚBLICA (§25.3): estado, desde quando, dívida vencida por categoria e salários atrasados. Sem saldo nem credores."""
    now = game_clock.now() if now is None else now
    since = default_since(company_id)
    owed = {c.name.lower(): 0 for c in PaymentCategory}
    account = _account(company_id)
    if account is not None:
        for ob in obligations.open_obligations(account.pk):
            owed[category_of(Nature(ob.nature)).name.lower()] += obligations.remaining(ob)
    episodes = FinancialEpisode.objects.filter(company_id=company_id).order_by("started_at")
    return {"company": company_id, "state": state_for(since, now).value, "since": since, "overdue": owed,
            "overdue_total": sum(owed.values()), "late_wages": owed["salaries"],
            "next_state_at": _next_state_at(since, now),
            "episodes": [{"started_at": e.started_at, "ended_at": e.ended_at} for e in episodes]}


def _next_state_at(since: Optional[int], now: int) -> Optional[int]:
    if since is None:
        return None
    limits = (params.INSOLVENCY_AFTER_SECONDS, params.RECOVERY_AFTER_SECONDS, params.BANKRUPTCY_AFTER_SECONDS)
    return next((since + limit for limit in limits if since + limit > now), None)


# --- folha potencial (§25.3) ----------------------------------------------------------------------------------------------

def max_works_per_day() -> int:
    """Trabalhos que cabem num dia: Energia cheia + regeneração máxima (com o modificador de QoL no teto) ÷ custo do Trabalhar (04 §2)."""
    bal = get_balance()
    cycles = SECONDS_PER_DAY // SECONDS_PER_TEN_MINUTES
    energy = bal.energy_max + bal.energy_regen_per_cycle * (1 + bal.energy_regen_modifier_cap) * cycles
    return int((energy / bal.energy_cost_work).to_integral_value(rounding=ROUND_FLOOR))


def potential_daily_pay(player_id: int, kind: str, salary: int) -> int:
    """O máximo que a empresa pode dever a este ocupante em um dia (bruto, centavos)."""
    from .payroll import caps_for
    w, s, t = caps_for(player_id, PositionKind(kind))
    due = salary if kind == PositionKind.OWNER.value else salary * max_works_per_day()
    cap = max(w, s) if t is None else min(max(w, s), t)
    return max(0, min(due, cap))


def potential_payroll(company_id: int, *, extra: Optional[Dict[str, Any]] = None, at: Optional[int] = None) -> Explained:
    """Folha potencial de UM dia da equipe inteira (com o Dono); `extra` = candidato a contratar {player, kind, salary}."""
    calc = Calc("payroll_base", 0)
    rows = Position.objects.filter(company_id=company_id, status=PositionStatus.FILLED.value).order_by("id")
    for p in rows:
        if p.kind == PositionKind.OWNER.value and OwnerPayRenunciation.objects.filter(company_id=company_id, player_id=p.holder_id).exists():
            continue                                         # renunciou à remuneração futura (D-11)
        calc.add(f"position:{p.pk}:{p.kind}", potential_daily_pay(p.holder_id, p.kind, p.salary))
    if extra is not None:
        calc.add(f"new_hire:{extra['kind']}", potential_daily_pay(extra["player"], extra["kind"], extra["salary"]))
    return calc.result(at)


def hiring_refusal(company_id: int, player_id: int, kind: str, salary: int, now: Optional[int] = None) -> Optional[ActionResult]:
    """Contratar exige empresa sem dívida vencida e caixa disponível para um dia de folha potencial da equipe com o novo contratado."""
    refusal = default_refusal(company_id, now)
    if refusal is not None:
        return refusal
    payroll = potential_payroll(company_id, extra={"player": player_id, "kind": kind, "salary": salary}, at=now)
    needed = int(payroll.value) * params.HIRING_PAYROLL_DAYS
    account = _account(company_id)
    available = 0 if account is None else ledger.available_of(account.pk)
    if available >= needed:
        return None
    return _refuse("PAYROLL_CAPACITY_INSUFFICIENT", company=company_id, needed=needed, available=available,
                   missing=needed - available, explained=payroll.to_dict())


# --- fila por categoria e aplicação automática do caixa (§25.4; F9) ---------------------------------------------------------

def _priority(account: Account):
    return (lambda nature: int(category_of(nature))) if account.kind == AccountKind.COMPANY.value else None


def apply_cash_to_debts(company_id: int, *, batch_key: Optional[str] = None, at: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """Paga as obrigações vencidas com o caixa disponível, na ordem das categorias. None = nada a fazer."""
    account = _account(company_id)
    if account is None or ledger.pending_total(account.pk) == 0 or ledger.available_of(account.pk) <= 0:
        return None
    last = Transaction.objects.order_by("-pk").values_list("pk", flat=True).first() or 0
    token = _settling.set(True)
    try:
        result = obligations.settle_obligations(account.pk, batch_key=batch_key or f"company_cash:{company_id}:{last}", at=at)
    finally:
        _settling.reset(token)
    if not result.ok:
        raise RuntimeError(f"quitação de obrigações da empresa {company_id}: {result.code} {result.detail}")
    return result.detail


def _on_ledger_operation(account_ids: FrozenSet[int], at: int) -> None:
    """
    Fim de uma operação do registro monetário, na MESMA transação: abre/encerra o episódio e agenda a aplicação do caixa novo. A quitação roda
    depois do commit, em transação própria, porque travar mais contas aqui quebraria a ordem crescente de travas do registro (deadlock).
    """
    accounts = dict(Account.objects.filter(pk__in=account_ids, kind=AccountKind.COMPANY.value).values_list("pk", "owner_id"))
    if not accounts:
        return
    since = {r["debtor_id"]: r["at"] for r in Obligation.objects.filter(debtor_id__in=accounts, status=ObligationStatus.OPEN.value)
             .order_by().values("debtor_id").annotate(at=Min("overdue_since"))}
    open_episodes = {e.company_id: e for e in FinancialEpisode.objects.filter(company_id__in=accounts.values(), ended_at__isnull=True)}
    for account_id, company_id in sorted(accounts.items()):
        episode = open_episodes.get(company_id)
        if account_id in since and episode is None:
            ended = FinancialEpisode.objects.filter(company_id=company_id).order_by("-ended_at").values_list("ended_at", flat=True).first()
            FinancialEpisode.objects.create(company_id=company_id, started_at=max(since[account_id], ended or 0))        # o prazo é o da dívida; a trilha de episódios não se sobrepõe
        elif account_id not in since and episode is not None:
            episode.ended_at = at
            episode.save(update_fields=["ended_at"])
        if account_id in since and not _settling.get() and ledger.available_of(account_id) > 0:
            transaction.on_commit(lambda c=company_id: apply_cash_to_debts(c), robust=True)


# --- o Trabalho numa empresa insolvente ---------------------------------------------------------------------------------------

def block_provider(player: Player, action: Action, now: int, activity) -> Optional[str]:
    if action is not Action.WORK:
        return None
    from .jobs import current_job
    job = current_job(player.pk)
    return "COMPANY_INSOLVENT" if job is not None and suspended(job.company_id, now) else None


def register() -> None:
    register_block_provider(HOOK, block_provider)
    ledger_hooks.register_operation_hook(HOOK, _on_ledger_operation)
    obligations.register_priority_provider(HOOK, _priority)
