"""
O que o Dono vê nas próprias empresas e que pede uma providência: mercadoria parada sem anúncio, equipe sem insumo e falta de quem produza ou venda. É a informação da página
"Empresas" do jogador, resumida; nada de empresa alheia. Alimenta a observação e a heurística auxiliar `business` (21 §21.59).
"""
from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_CEILING, Decimal
from typing import Dict, FrozenSet, Iterable, List, NamedTuple, Optional, Set, Tuple

from django.db.models import Sum

from catalog import services as catalog
from catalog.models import Product
from companies import construction, finance, legal, production, stock
from companies.services import company_account
from companies.constants import ApplicationStatus, CompanyType, PositionKind, PositionStatus
from companies.models import Application, Company, Position, StockItem, StockMovement
from core import clock as game_clock
from core.prepared import prepared
from core.readscope import memo
from ledger import services as ledger
from ledger.constants import Nature
from ledger.models import Entry
from ledger.money import competence_day_of
from market.models import MarketTransaction, Offer, PurchaseOrder
from works.models import PublicWork
from contracts.models import Contract

TO_SELL = 10                # unidades livres que já valem um anúncio
LOW_STOCK = 20              # abaixo disto o Dono pensa em repor
SCARCE = 20                 # alimento com menos unidades anunciadas do que isto no país inteiro está em falta
IDLE_SECONDS = 2 * 86_400   # sem produzir há dois dias, a empresa está parada


def inputs_of(company_id: int) -> Set[str]:
    """O que a empresa consome: insumos da receita do produto atual ou materiais que ainda faltam na obra (vazio: Matriz, Varejo ou empresa parada)."""
    obra = construction.active_job(company_id)
    if obra is not None:
        return {k for k, m in construction.materials_status(obra).items() if m["used"] < m["total"]}
    line = production.line_of(company_id)
    recipe = catalog.recipe_of(line.product.key) if line is not None and line.product_id else None
    return {i.key for i in recipe.inputs} if recipe is not None else set()


ESSENTIAL = {CompanyType.RETAIL.value: PositionKind.SALESPERSON.value, CompanyType.MATRIX.value: PositionKind.WORKER.value, CompanyType.INDUSTRIAL.value: PositionKind.WORKER.value, CompanyType.CONSTRUCTION.value: PositionKind.WORKER.value}


class Needs(NamedTuple):
    sell: Set[int]                  # mercadoria parada sem anúncio
    supply: Set[int]                # equipe sem insumo, ou loja com Vendedor e prateleira vazia
    hire: Set[int]                  # sem ninguém que produza ou venda, e sem vaga aberta para isso
    choose: Set[int]                # o mesmo, mas já há candidato esperando resposta
    trim: Set[int] = frozenset()    # mais de uma pessoa na mesma função e caixa para menos de `RUNWAY_DAYS` dias de salários
    build: Set[int] = frozenset()   # Construtora parada com obra pública aberta que ela pode assumir


RUNWAY_DAYS = 3


def _bleeding(company_id: int) -> bool:
    """O caixa livre não paga nem `RUNWAY_DAYS` dias dos salários que a empresa vem pagando: cortar gente é melhor do que falir com todos."""
    account, today = company_account(company_id).pk, competence_day_of(game_clock.now())
    paid = Entry.objects.filter(from_account_id=account, nature__in=(Nature.WAGE.value, Nature.TAX_INCOME.value), competence_day__gte=today - RUNWAY_DAYS, competence_day__lt=today).aggregate(s=Sum("amount"))["s"] or 0
    return paid > 0 and ledger.available_of(account) < paid


def needs(owned: List[int]) -> Needs:
    if not owned:
        return Needs(set(), set(), set(), set())
    kinds = dict(Company.objects.filter(pk__in=owned).values_list("pk", "type"))
    staff: Dict[int, Set[str]] = defaultdict(set)
    vacancies: Dict[int, Set[str]] = defaultdict(set)
    essential_staff: Dict[int, int] = defaultdict(int)
    for pk, kind, status in Position.objects.filter(company_id__in=owned, status__in=(PositionStatus.FILLED.value, PositionStatus.OPEN.value)).values_list("company_id", "kind", "status"):
        (staff if status == PositionStatus.FILLED.value else vacancies)[pk].add(kind)
        essential_staff[pk] += status == PositionStatus.FILLED.value and kind == ESSENTIAL.get(kinds[pk])
    have: Dict[int, Dict[str, Tuple[int, int]]] = defaultdict(dict)
    for pk, key, product_id, quantity in StockItem.objects.filter(company_id__in=owned, quantity__gt=0).values_list("company_id", "product__key", "product_id", "quantity"):
        have[pk][key] = (product_id, quantity)
    from . import firm
    now, low = game_clock.now(), dict.fromkeys(owned, LOW_STOCK)
    if firm.on():
        low = {c.pk: firm.reorder(c, now)[0] for c in Company.objects.filter(pk__in=owned) if ESSENTIAL.get(c.type) in staff[c.pk]} | {pk: LOW_STOCK for pk in owned if ESSENTIAL.get(kinds[pk]) not in staff[pk]}
    idle, short, hire, choose = set(), set(), set(), set()
    for pk in owned:
        inputs, essential = inputs_of(pk), ESSENTIAL.get(kinds[pk])
        if essential is not None and essential not in staff[pk]:
            (choose if essential in vacancies[pk] else hire).add(pk)
        if any(q >= TO_SELL and q - stock.reserved_of(pk, product_id) >= TO_SELL for key, (product_id, q) in have[pk].items() if key not in inputs):
            idle.add(pk)
        if kinds[pk] == CompanyType.RETAIL.value:
            if PositionKind.SALESPERSON.value in staff[pk] and sum(q for _, q in have[pk].values()) < low[pk]:
                short.add(pk)
        elif inputs and PositionKind.WORKER.value in staff[pk] and any(have[pk].get(k, (0, 0))[1] < low[pk] for k in inputs):
            short.add(pk)
    if choose:
        waiting = set(Application.objects.filter(position__company_id__in=choose, position__status=PositionStatus.OPEN.value, status=ApplicationStatus.PENDING.value).values_list("position__company_id", flat=True))
        choose &= waiting
    builders = {pk for pk in owned if kinds[pk] == CompanyType.CONSTRUCTION.value and construction.active_job(pk) is None}
    build = builders if builders and PublicWork.objects.filter(status="open").exists() else set()
    trim = {pk for pk in owned if essential_staff[pk] > 1 and _bleeding(pk)}
    if firm.on():
        for c in Company.objects.filter(pk__in=owned):
            if essential_staff[c.pk] > 1 and firm.overstaffed(c, firm.books(c, now)):
                trim.add(c.pk)
            elif c.pk not in choose and firm.needs_staff(c, firm.books(c, now)) and firm.vacancies([c], now):
                hire.add(c.pk)
    return Needs(idle, short, hire, choose, trim, build)


@memo
def on_sale() -> Dict[str, int]:
    """Unidades anunciadas de cada produto no país inteiro (público)."""
    return dict(Offer.objects.filter(status="open").values_list("product__key").annotate(n=Sum("remaining")).order_by())


def can_start(product_key: str) -> bool:
    """Todos os insumos da receita estão à venda agora (ou o produto não leva insumo)."""
    recipe = catalog.recipe_of(product_key)
    return recipe is None or all(on_sale().get(i.key, 0) >= SCARCE for i in recipe.inputs)


@memo
def in_short_supply() -> FrozenSet[str]:
    """
    O que falta no Mercado, pela informação pública dele: alimento quase sem anúncio, produto que alguém pediu numa ordem de compra e os insumos desses que também não estão à venda.
    É como um jogador atento descobre o que vale a pena produzir (21: adaptação à escassez).
    """
    missing = lambda key: on_sale().get(key, 0) < SCARCE                                                                  # noqa: E731
    foods = Product.objects.filter(food__nutrition_amount__gt=0).values_list("key", flat=True)
    short = {k for k in foods if missing(k)} | set(PurchaseOrder.objects.filter(status="open").values_list("product__key", flat=True).distinct())
    for key in list(short):
        recipe = catalog.recipe_of(key)
        short |= {i.key for i in recipe.inputs if missing(i.key)} if recipe is not None else set()
    return frozenset(short)


@prepared
def _orders_of(kind, buyer_id):
    return PurchaseOrder.objects.filter(buyer_kind=kind, buyer_id=buyer_id, status="open").order_by().values_list("remaining", "unit_price_cents")


def tied_cents(kind: str, buyer_id: int) -> int:
    """Dinheiro preso nas ordens de compra abertas de alguém (só ele vê as próprias)."""
    return sum(n * price for n, price in _orders_of(kind, buyer_id))


def tied_up(player_id: int, owned: Iterable[int], short: Set[int]) -> List[Tuple[str, int]]:
    """Quem tem mais dinheiro preso em ordens do que livre: o próprio jogador, e as empresas dele que precisam comprar ou pagar contas. É hora de cancelar uma ordem."""
    out = []
    tied = tied_cents("player", player_id)
    if tied and tied > ledger.available_of(ledger.player_account(player_id).pk):
        out.append(("player", player_id))
    for pk in owned:
        tied = tied_cents("company", pk)
        if tied and tied > ledger.available_of(company_account(pk).pk) and (pk in short or finance.state_of(pk) is finance.FinancialState.DEFAULT):
            out.append(("company", pk))
    return out


PROMISED_DAYS = 2                   # entregas de contrato que o Dono separa antes de anunciar o resto


def promised(company_ids: Iterable[int]) -> Dict[Tuple[int, str], int]:
    """(empresa, produto) → unidades das próximas entregas que ela prometeu em contrato."""
    out: Dict[Tuple[int, str], int] = defaultdict(int)
    for pk, terms in Contract.objects.filter(party_a_kind="company", party_a_id__in=list(company_ids), type__in=("supply", "government"), status="active").values_list("party_a_id", "terms"):
        out[(pk, terms["product"])] += int(terms["quantity"]) * PROMISED_DAYS
    return dict(out)


def blocking_offers(company_ids: Iterable[int]) -> List[int]:
    """Anúncios que seguram a mercadoria prometida em contrato: sem cancelar algum, a entrega falha com o armazém cheio. E os encalhados, que voltam mais baratos."""
    from . import firm
    company_ids = list(company_ids)
    found: List[int] = firm.stale_offers(company_ids, game_clock.now()) if firm.on() and company_ids else []
    for (pk, key), units in promised(company_ids).items():
        if stock.free_of(pk, key) < min(units, stock.quantity_of(pk, key)):
            found += Offer.objects.filter(company_id=pk, product__key=key, status="open").order_by("-remaining").values_list("pk", flat=True)[:3]
    return found


COST_DAYS = 3                       # dias de contas que o Dono olha para saber quanto custa uma unidade


def break_even(company_id: int, product_key: str, now: int) -> Optional[int]:
    """
    Por quanto a unidade precisa sair para não dar prejuízo, com as contas dos últimos dias da própria empresa: material pago, salários por unidade vendida e imposto de venda.
    None enquanto não há compra nenhuma (nada a comparar). Os salários contam no máximo metade do material: um dia fraco de vendas não vira um preço impossível.
    """
    since = competence_day_of(now) - COST_DAYS
    recipe = catalog.recipe_of(product_key)
    paid = {key: Decimal(total) / units for key, total, units in MarketTransaction.objects.filter(buyer_kind="company", buyer_id=company_id, competence_day__gte=since)
            .values_list("product__key").annotate(t=Sum("total_cents"), n=Sum("quantity")).order_by() if units}
    if product_key in paid:
        material = paid[product_key]
    elif recipe is not None and all(i.key in paid for i in recipe.inputs):
        material = sum(paid[i.key] * i.quantity for i in recipe.inputs) / recipe.yield_quantity
    else:
        return None
    sold = MarketTransaction.objects.filter(seller_kind="company", seller_id=company_id, competence_day__gte=since).aggregate(n=Sum("quantity"))["n"] or 0
    wages = Entry.objects.filter(from_account_id=company_account(company_id).pk, nature__in=(Nature.WAGE.value, Nature.TAX_INCOME.value), competence_day__gte=since).aggregate(s=Sum("amount"))["s"] or 0
    labour = min(Decimal(wages) / sold, material / 2) if sold else Decimal(0)
    return int(((material + labour) / (1 - legal.sales_tax_rate())).to_integral_value(rounding=ROUND_CEILING))


def idle(company_id: int, now: int) -> bool:
    """A empresa escolheu um produto há mais de dois dias e não produziu nada nesse tempo. Armazém cheio não é empresa parada: falta vender, não trocar de produto."""
    line = production.line_of(company_id)
    if line is None or line.selected_at is None or now - line.selected_at < IDLE_SECONDS:
        return False
    if line.product_id and stock.quantity_of(company_id, line.product.key) >= TO_SELL:
        return False
    return not StockMovement.objects.filter(company_id=company_id, operation="production", at__gt=now - IDLE_SECONDS).exists()
