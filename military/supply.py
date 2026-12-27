"""
Estrutura e recursos (design/19 §19.8-19.11; números de `19a`): melhorias, produção dos membros, Requisição Especial e treinamento do Exército.

  INVENTÁRIO   o da milícia usa o mesmo estoque com trilha do estoque público (`procurement.PublicStock`), na conta do banco dela; a capacidade vem do Arsenal.
  PRODUÇÃO     cada membro escolhe a receita improvisada; insumos saem do inventário coletivo, o produto entra nele; mesma conta das empresas (skill e especialização); Energia e Burnout de um Trabalho.
  REQUISIÇÃO   anônima dos dois lados. Dinheiro reservado ao abrir; no fechamento vai à retenção e a mercadoria sai do estoque do fornecedor; a entrega, um dia depois, paga o fornecedor com imposto de venda.
  TREINAMENTO  Energia e Burnout de Estudar; Físico e Especialização Militar; rende conforme o que a União investiu por militar nos últimos 30 dias (compras de equipamento e quartéis, sem contar soldo).

Travas: jogador → milícia → empresa → contas e estoque.
"""
from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Any, Dict, List, Optional

from django.db import transaction
from django.db.models import Sum

from budget.constants import Area
from catalog.constants import Channel
from catalog.models import Product
from companies import delegation, legal, production, stock
from companies.constants import CompanyStatus, CompanyType, StockOperation
from companies.delegation import Permission
from companies.models import Company
from companies.services import company_account
from core import clock as game_clock
from core.breakdown import Explained
from ledger import services as ledger
from ledger.constants import REMUNERATION_NATURES, Nature
from ledger.models import Entry
from ledger.money import competence_day_of
from ledger.services import HoldUse
from market import pricing
from players import rules as player_rules, services as players
from players.actions import Action
from players.hooks import ActionHookContext, ActivityContext
from players.rules import q
from players.services import ActionResult
from procurement import services as public_stock
from procurement.constants import PublicStockOperation
from procurement.models import PublicStock
from skills import services as skills
from skills.balance import get_skill_balance
from skills.constants import Skill

from . import formulas, params, services as s
from .constants import Facility, RequisitionStatus
from .models import FacilityUpgrade, Membership, Militia, Requisition

refuse = s.refuse
RECIPES = tuple(sorted(params.MILITIA_KIT.values()))


# --- capacidade e inventário -----------------------------------------------------------------------------------------------------------

def capacity_of(m: Militia, facility: Facility) -> int:
    return params.FACILITY[facility][getattr(m, facility.value)]


def inventory(militia_id: int) -> Dict[str, int]:
    return dict(PublicStock.objects.filter(account=s.bank_of(militia_id), quantity__gt=0).values_list("product__key", "quantity"))


def on_the_way(militia_id: int) -> int:
    return Requisition.objects.filter(militia_id=militia_id, status__in=(RequisitionStatus.OPEN.value, RequisitionStatus.CLOSED.value)).aggregate(n=Sum("quantity"))["n"] or 0


def free_space(m: Militia) -> int:
    """O que ainda cabe no Arsenal, já contando o que foi pedido e ainda vai chegar."""
    return max(0, capacity_of(m, Facility.ARSENAL) - sum(inventory(m.pk).values()) - on_the_way(m.pk))


def move(militia_id: int, product: str, delta: int, operation: PublicStockOperation, key: str, reference_kind: str, reference_id, at: int) -> None:
    done = public_stock.move_stock(s.bank_of(militia_id).pk, product, delta, operation, key=key, reference_kind=reference_kind, reference_id=reference_id, at=at)
    if not done.ok:
        raise RuntimeError(f"inventário da milícia {militia_id}: {done.code} {done.detail}")


# --- melhorias (19.8) ---------------------------------------------------------------------------------------------------------------------

def upgrade_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not s._params(target, "facility") or target["facility"] not in {f.value for f in Facility}:
        return refuse("INVALID_PARAMS")
    m = s._led_by(player_id)
    if m is None:
        return refuse("NOT_LEADER")
    level = getattr(m, target["facility"])
    if level >= params.MAX_FACILITY:
        return refuse("MAX_LEVEL", facility=target["facility"], level=level)
    cost, have = params.FACILITY_COST_CENTS[level + 1], ledger.available_of(s.bank_of(m.pk).pk)
    return None if have >= cost else refuse("INSUFFICIENT_FUNDS", cost_cents=cost, available_cents=have)


def upgrade(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        s._lock_players([player_id])
        led = s._led_by(player_id)
        if led is not None:
            Militia.objects.select_for_update().get(pk=led.pk)
        refusal = upgrade_refusal(player_id, target)
        if refusal is not None:
            return refusal
        m, facility, now = s._led_by(player_id), target["facility"], game_clock.now()
        level = getattr(m, facility) + 1
        cost, key = params.FACILITY_COST_CENTS[level], f"militia_upgrade:{m.pk}:{facility}:{level}"
        paid = ledger.transfer(s.bank_of(m.pk).pk, ledger.sink_account().pk, cost, Nature.MILITIA_UPGRADE, key=key, reference_kind="militia", reference_id=m.pk, at=now)
        if not paid.ok:
            return paid
        Militia.objects.filter(pk=m.pk).update(**{facility: level})
        FacilityUpgrade.objects.create(militia=m, facility=facility, level=level, cost_cents=cost, ledger_key=key, at=now)
        return ActionResult(True, "OK", {"militia": m.pk, "facility": facility, "level": level, "cost_cents": cost})


# --- esforço de um membro ou militar: o mesmo corpo de Trabalhar e Estudar, sem emprego nem escola -------------------------------------------

def effort_refusal(player, action: Action, now: int, bal) -> Optional[ActionResult]:
    reasons = player_rules.block_reasons(player, action, now, bal)
    if s.committed(player.pk):
        reasons.append("IN_OPERATION")
    from travel.services import active_journey
    journey = active_journey(player)
    if journey is not None and journey.arrives_at > now:
        reasons.append("TRAVELING")
    if reasons:
        return refuse(reasons[0], reasons=reasons)
    cost = player_rules.energy_cost(action, bal)
    return None if player.energy >= cost else refuse("INSUFFICIENT_ENERGY", energy=str(player.energy), required=str(cost))


def _exert(player, action: Action, now: int, bal, activity: ActivityContext) -> Dict[str, Any]:
    player.energy = q(player.energy - player_rules.energy_cost(action, bal))
    risk, detail = players.burnout_risk_for(player, action, now)
    change = player_rules.burnout_change(action, risk, bal, detail)
    player_rules.apply_burnout_change(player, change.value, bal)
    if action is Action.WORK:
        player.last_work_at = now
    ctx = ActionHookContext(player, action, now, bal, activity)
    grown = skills.on_action(ctx)
    if action is Action.STUDY and activity.specialization_key:
        grown = {**grown, "specialization": skills.practise(ctx, activity.specialization_key)}
    return {"energy": player.energy, "energy_spent": player_rules.energy_cost(action, bal), "burnout_change": change, "skills": grown}


# --- produção (19.10) -------------------------------------------------------------------------------------------------------------------------

def output_of(player_id: int, product: str) -> Explained:
    return production.output_per_work(product, skills.get_levels(player_id)[Skill.PHYSICAL], skills.specialization_value(player_id, product))


def _recipe(product: str, militia_id: int):
    """(insumos, rendimento, o que há de cada um no inventário coletivo): a mesma conta da produção das empresas."""
    inputs, yields = production._needs(product)
    held = inventory(militia_id)
    return inputs, yields, {i.key: held.get(i.key, 0) for i in inputs}


def _production_problem(player_id: int, target: Any) -> Any:
    if not s._params(target, "product") or target["product"] not in RECIPES:
        return refuse("INVALID_PARAMS")
    mine = s.membership_of(player_id)
    if mine is None:
        return refuse("NOT_A_MEMBER")
    inputs, yields, have = _recipe(target["product"], mine.militia_id)
    if production._max_out_by_inputs(inputs, yields, have) < 1:
        return refuse("MISSING_INPUTS", missing={i.key: {"required": str((i.quantity / yields).normalize()), "have": have[i.key]} for i in inputs})
    return mine


def produce_refusal(player, now: int, bal, target: Any) -> Optional[ActionResult]:
    problem = _production_problem(player.pk, target)
    return problem if isinstance(problem, ActionResult) else effort_refusal(player, Action.WORK, now, bal)


def produce(player_id: Any, target: Any) -> ActionResult:
    with players.locked_player(player_id) as (player, now, bal):
        mine = s.membership_of(player_id)
        if mine is not None:
            Militia.objects.select_for_update().get(pk=mine.militia_id)
        refusal = produce_refusal(player, now, bal, target)
        if refusal is not None:
            return refusal
        product, mine = target["product"], Membership.objects.select_for_update().get(pk=mine.pk)
        inputs, yields, have = _recipe(product, mine.militia_id)
        per_work = output_of(player_id, product)
        carry = mine.carry if mine.making == product else Decimal(0)
        wanted = carry + per_work.value
        whole = min(int(wanted.to_integral_value(rounding=ROUND_FLOOR)), production._max_out_by_inputs(inputs, yields, have))
        left = min(wanted - whole, Decimal(1) - Decimal("0.000001"))                              # o que os insumos não cobriram se perde; a fração segue
        exertion = _exert(player, Action.WORK, now, bal, ActivityContext(skills=(Skill.PHYSICAL.value,), specialization_key=product))
        n = _productions(player_id) + 1
        key = f"militia_production:{player_id}:{n}"
        if whole:
            for i in inputs:
                move(mine.militia_id, i.key, -int((Decimal(whole) * i.quantity / yields).to_integral_value(rounding=ROUND_CEILING)), PublicStockOperation.MILITIA_INPUT, f"{key}:in:{i.key}", "militia_production", key, now)
            move(mine.militia_id, product, whole, PublicStockOperation.MILITIA_OUTPUT, f"{key}:out", "militia_production", key, now)
        Membership.objects.filter(pk=mine.pk).update(making=product, carry=left)
        return ActionResult(True, "OK", {"militia": mine.militia_id, "product": product, "produced": whole, "carry": left, "per_work": per_work, "limited_by": ["MISSING_INPUTS"] if whole < int(wanted) else [], **exertion})


def _productions(player_id: int) -> int:
    from procurement.models import PublicStockMovement
    return PublicStockMovement.objects.filter(operation=PublicStockOperation.MILITIA_OUTPUT.value, key__startswith=f"militia_production:{player_id}:").count()


# --- Requisição Especial (19.11, Fluxo A) ---------------------------------------------------------------------------------------------------------

def requisition_products() -> List[Product]:
    return [p for p in Product.objects.order_by("name") if Channel.SPECIAL_REQUISITION.value in p.commercial_channels]


def open_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not s._params(target, "product", "quantity", "unit_price_cents") or not isinstance(target["product"], str) or not s._is_id(target["quantity"]) or not s._is_id(target["unit_price_cents"]) \
            or target["quantity"] > 100_000:
        return refuse("INVALID_PARAMS")
    m = s._led_by(player_id)
    if m is None:
        return refuse("NOT_LEADER")
    product = Product.objects.filter(key=target["product"]).first()
    if product is None or Channel.SPECIAL_REQUISITION.value not in product.commercial_channels:
        return refuse("NO_VALID_USE", product=target["product"], allowed=[p.key for p in requisition_products()])
    problem = pricing.price_refusal(product, target["unit_price_cents"])
    if problem is not None:
        return problem
    space = free_space(m)
    if target["quantity"] > space:
        return refuse("ARSENAL_FULL", free=space, requested=target["quantity"])
    total, have = target["quantity"] * target["unit_price_cents"], ledger.available_of(s.bank_of(m.pk).pk)
    return None if have >= total else refuse("INSUFFICIENT_FUNDS", cost_cents=total, available_cents=have)


def open_requisition(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        s._lock_players([player_id])
        led = s._led_by(player_id)
        if led is not None:
            Militia.objects.select_for_update().get(pk=led.pk)
        refusal = open_refusal(player_id, target)
        if refusal is not None:
            return refusal
        now = game_clock.now()
        r = Requisition.objects.create(militia=led, product=Product.objects.get(key=target["product"]), quantity=target["quantity"], unit_price_cents=target["unit_price_cents"], created_at=now,
                                       expires_at=now + params.REQUISITION_DAYS * params.DAY)
        held = ledger.hold(s.bank_of(led.pk).pk, r.quantity * r.unit_price_cents, key=f"requisition:{r.pk}", reference_kind="requisition", reference_id=r.pk, at=now)
        if not held.ok:
            transaction.set_rollback(True)
            return held
        Requisition.objects.filter(pk=r.pk).update(hold_id=held.detail["hold_id"])
        return ActionResult(True, "OK", {"requisition": r.pk, "expires_at": r.expires_at})


def cancel_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not s._params(target, "requisition") or not s._is_id(target["requisition"]):
        return refuse("INVALID_PARAMS")
    m = s._led_by(player_id)
    if m is None:
        return refuse("NOT_LEADER")
    return None if Requisition.objects.filter(pk=target["requisition"], militia=m, status=RequisitionStatus.OPEN.value).exists() else refuse("REQUISITION_NOT_OPEN")


def cancel_requisition(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        s._lock_players([player_id])
        r = Requisition.objects.select_for_update().filter(pk=target["requisition"]).first() if isinstance(target, dict) and s._is_id(target.get("requisition")) else None
        refusal = cancel_refusal(player_id, target)
        if refusal is not None:
            return refusal
        _void(r, RequisitionStatus.CANCELLED, game_clock.now())
        return ActionResult(True, "OK", {"requisition": r.pk})


def _void(r: Requisition, status: RequisitionStatus, now: int) -> None:
    ledger.release_hold(r.hold_id, at=now)
    Requisition.objects.filter(pk=r.pk).update(status=status.value, ended_at=now)


def fill_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not s._params(target, "requisition", "company") or not s._is_id(target["requisition"]) or not s._is_id(target["company"]):
        return refuse("INVALID_PARAMS")
    company = Company.objects.filter(pk=target["company"]).first()
    if company is None:
        return refuse("COMPANY_NOT_FOUND", company=target["company"])
    denied = delegation.refusal(player_id, company.pk, Permission.SALES)
    if denied is not None:
        return denied
    if company.type not in (CompanyType.MATRIX.value, CompanyType.INDUSTRIAL.value) or company.status != CompanyStatus.OPERATING.value:
        return refuse("COMPANY_TYPE_CANNOT_SUPPLY", company_type=company.type)
    now = game_clock.now() if now is None else now
    r = Requisition.objects.select_related("product").filter(pk=target["requisition"], status=RequisitionStatus.OPEN.value, expires_at__gt=now).first()
    if r is None:
        return refuse("REQUISITION_NOT_OPEN")
    if Militia.objects.filter(pk=r.militia_id, leader_id=player_id).exists():
        return refuse("CONFLICT_OF_INTEREST")                                  # o próprio líder venderia para a milícia dele
    free = stock.quantity_of(company.pk, r.product.key) - stock.reserved_of(company.pk, r.product_id)
    return None if free >= r.quantity else refuse("INSUFFICIENT_STOCK", available=free, required=r.quantity)


def fill_requisition(player_id: Any, target: Any) -> ActionResult:
    """19.11: preço, quantidade e fornecimento ficam definidos agora. A mercadoria já sai da empresa; o dinheiro já sai do banco e fica retido até a entrega."""
    with transaction.atomic():
        s._lock_players([player_id])
        ids = isinstance(target, dict) and s._is_id(target.get("requisition")) and s._is_id(target.get("company"))
        r = Requisition.objects.select_for_update().filter(pk=target["requisition"]).first() if ids else None
        if ids:
            Company.objects.select_for_update().filter(pk=target["company"]).first()
        refusal = fill_refusal(player_id, target)
        if refusal is not None:
            return refusal
        now, total, company = game_clock.now(), r.quantity * r.unit_price_cents, target["company"]
        key = f"requisition:{r.pk}"
        box = ledger.open_retention("special_requisition", key)
        paid = ledger.retain(s.bank_of(r.militia_id).pk, box.pk, total, key=f"{key}:retain", reference_kind="requisition", reference_id=r.pk, at=now, uses=(HoldUse(r.hold_id, total),))
        out = stock.debit_stock(company, r.product.key, r.quantity, operation=StockOperation.SALE, destination="special_requisition", key=f"{key}:out", reference_kind="requisition", reference_id=r.pk, at=now)
        if not paid.ok or not out.ok:
            raise RuntimeError(f"requisição {r.pk}: {paid.code} {out.code}")
        Requisition.objects.filter(pk=r.pk).update(status=RequisitionStatus.CLOSED.value, company=company, closed_at=now, delivers_at=now + params.DELIVERY_SECONDS)
        delegation.record(player_id, company, Permission.SALES, "fill_requisition", cents=total, reference=str(r.pk))
        return ActionResult(True, "OK", {"requisition": r.pk, "delivers_at": now + params.DELIVERY_SECONDS, "total_cents": total})


def advance_requisitions(at: int) -> Dict[str, int]:
    """Entrega o que venceu o prazo e devolve o dinheiro do que ninguém atendeu. Idempotente."""
    delivered = expired = 0
    for pk in Requisition.objects.filter(status=RequisitionStatus.CLOSED.value, delivers_at__lte=at).values_list("pk", flat=True):
        with transaction.atomic():
            r = Requisition.objects.select_for_update().select_related("product").get(pk=pk)
            if r.status != RequisitionStatus.CLOSED.value:
                continue
            key, bank, total = f"requisition:{r.pk}", s.bank_of(r.militia_id).pk, r.quantity * r.unit_price_cents
            back = ledger.release_retention(ledger.open_retention("special_requisition", key).pk, bank, key=f"{key}:release", reference_kind="requisition", reference_id=r.pk, refund=True, at=at)
            paid = ledger.post_taxed_payment(bank, company_account(r.company_id).pk, total, nature=Nature.SALE, tax_rate=legal.sales_tax_rate(), territory=legal.tax_city(r.company_id), key=f"{key}:payment",
                                             reference_kind="requisition", reference_id=r.pk, at=at, operation="special_requisition")
            if not back.ok or not paid.ok:
                raise RuntimeError(f"entrega da requisição {r.pk}: {back.code} {paid.code}")
            move(r.militia_id, r.product.key, r.quantity, PublicStockOperation.REQUISITION, f"{key}:in", "requisition", r.pk, at)
            Requisition.objects.filter(pk=r.pk).update(status=RequisitionStatus.DELIVERED.value, ended_at=at)
            delivered += 1
    for pk in Requisition.objects.filter(status=RequisitionStatus.OPEN.value, expires_at__lte=at).values_list("pk", flat=True):
        with transaction.atomic():
            r = Requisition.objects.select_for_update().get(pk=pk)
            if r.status == RequisitionStatus.OPEN.value:
                _void(r, RequisitionStatus.EXPIRED, at)
                expired += 1
    return {"requisitions_delivered": delivered, "requisitions_expired": expired}


def listing(limit: int = 50) -> List[Dict[str, Any]]:
    """O que as empresas veem: só a mercadoria e as condições (19.11: o comprador é anônimo)."""
    return [{"requisition": r.pk, "product": r.product.key, "name": r.product.name, "quantity": r.quantity, "unit_price_cents": r.unit_price_cents, "expires_at": r.expires_at}
            for r in Requisition.objects.select_related("product").filter(status=RequisitionStatus.OPEN.value, expires_at__gt=game_clock.now()).order_by("-unit_price_cents", "pk")[:limit]]


def own_requisitions(militia_id: int, limit: int = 20) -> List[Dict[str, Any]]:
    """O que a milícia vê: nunca quem é o fornecedor."""
    return [{"requisition": r.pk, "name": r.product.name, "quantity": r.quantity, "unit_price_cents": r.unit_price_cents, "status": r.status, "delivers_at": r.delivers_at}
            for r in Requisition.objects.select_related("product").filter(militia_id=militia_id).order_by("-pk")[:limit]]


# --- treinamento (19.1.2, 19.5) ----------------------------------------------------------------------------------------------------------------------

def investment_per_soldier(at: Optional[int] = None) -> Decimal:
    """Centavos por militar e dia que a União gastou com o Exército nos últimos 30 dias, sem os soldos: equipamento, quartéis e operação."""
    from .models import Soldier
    at = game_clock.now() if at is None else at
    day, n = competence_day_of(at), Soldier.objects.filter(ended_at__isnull=True).count()
    spent = (Entry.objects.filter(from_account__kind="union", category=Area.MILITARY.value, competence_day__gt=day - params.INVESTMENT_WINDOW_DAYS, competence_day__lte=day)
             .exclude(nature__in=[x.value for x in REMUNERATION_NATURES]).aggregate(t=Sum("amount"))["t"] or 0)
    return (Decimal(spent) / params.INVESTMENT_WINDOW_DAYS / max(1, n)).quantize(Decimal("0.01"))


def training_refusal(player, now: int, bal, target: Any = None) -> Optional[ActionResult]:
    return refuse("NOT_A_SOLDIER") if s.soldier_of(player.pk) is None else effort_refusal(player, Action.STUDY, now, bal)


def train(player_id: Any, target: Any = None) -> ActionResult:
    with players.locked_player(player_id) as (player, now, bal):
        refusal = training_refusal(player, now, bal)
        if refusal is not None:
            return refusal
        efficiency = formulas.training_efficiency(investment_per_soldier(now))
        base = get_skill_balance().base_gain["study"][Skill.PHYSICAL.value]
        activity = ActivityContext(skills=(Skill.PHYSICAL.value,), base_gain={Skill.PHYSICAL.value: base * efficiency.value}, specialization_key=params.SPECIALIZATION_KEY)
        return ActionResult(True, "OK", {"efficiency": efficiency, **_exert(player, Action.STUDY, now, bal, activity)})
