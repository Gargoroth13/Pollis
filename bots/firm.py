"""
O Dono que administra (GD 2026-12-30, seções 3.4, 5 e 7). O diagnóstico do ensaio de 90 dias mostrou o que encarecia o pão: as lojas contratavam sem precisar, a salários sorteados (R$ 10 a R$ 40 por
Trabalhar), até ter gente para vender oito vezes o que vendiam. O custo por unidade subia, o preço subia atrás, menos gente comprava, e o mesmo salário se dividia por menos unidades.

Aqui estão as contas que qualquer Dono faz olhando a própria empresa e o que o Mercado mostra a todos. Não há número secreto, nem ação ou trava nova; quem decide continua sendo a política do Bot.

  contratar   sem ninguém na função essencial; ou quando o que está pronto acaba em menos de um dia e meio (ou falta no Mercado) e há insumo para mais gente
  salário     o menor que ainda atrai: parte do que se paga por aí e sobe 25% quando a vaga encalha; nunca acima do que um Trabalhar rende
  dispensar   gente demais: a loja usa menos de 40% da capacidade que os vendedores produzem, ou o que está pronto dá para mais de dez dias. Só depois da primeira semana, uma pessoa a cada três
              dias, e insumo guardado não conta: no ensaio de 100 Bots as padarias dispensaram seis de sete no primeiro dia, porque o armazém começava cheio de farinha, e faltou pão no quinto
  repor       quando há menos de um dia e meio do que se vende ou gasta, comprar até três dias
  preço       uma mudança por dia: encalhou, baixa 8% (até o custo do material: salário já pago não volta); voou da prateleira, sobe 5%; no meio, fica. A partida é o custo de uma equipe em uso normal, mais 15%

Desligado com `--agent '{"management": 0}'` (grupo de comparação).
"""
from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from django.db.models import Count, Sum

from catalog import services as catalog
from companies import legal, params as company_params, production, stock
from companies.constants import CompanyType, PositionKind, PositionStatus
from companies.models import Application, Company, Position, StockItem, StockMovement, SupportWork, WorkWage
from companies.services import company_account
from core import clock as game_clock
from core.readscope import memo
from ledger import services as ledger
from ledger.money import competence_day_of
from market import pricing
from market.models import MarketTransaction, Offer

from . import tuning

DAYS = 3                                     # dias completos que o Dono olha
SLOW, FAST = 5.0, 1.5                        # dias de estoque: acima encalhou, abaixo voou
BUSY, EMPTY = Decimal("0.8"), Decimal("0.4") # uso da capacidade de venda
FULL_SHARE = 0.85                            # armazém "cheio" de mercadoria pronta
SETTLE_DAYS = 7                              # a primeira semana não mede a procura: todos começam com comida na cesta
STALE_SECONDS = 2 * 86_400                   # anúncio que não vende há dois dias
VACANCY_SECONDS = 86_400                     # vaga sem candidato há um dia
RAISE, WORKER_SHARE = Decimal("1.25"), Decimal("0.7")
WORKS_PER_DAY = 8                            # quantas vezes alguém trabalha por dia, para calcular a folha de uma vaga nova
FIRST_WAGE_WORKS = 10                        # o salário mínimo por dia dividido por estes trabalhos é a oferta de quem não vê nenhuma outra
MARKUP = Decimal("1.15")
BATCH = 50                                   # a menor reposição que se planeja


def on() -> bool:
    return tuning.get("management") > 0


class Books(NamedTuple):
    """O retrato dos últimos `DAYS` dias completos de uma empresa."""
    sold: int
    made: int
    wages: int                               # salários, com o imposto retido
    works: int
    capacity: int                            # vendas que os vendedores tornaram possíveis (Varejo)
    essential: int                           # pessoas na função essencial
    room: float                              # quanto do armazém a mercadoria PRONTA ocupa, de 0 a 1; insumo não conta
    shelf: float = 3.0                       # para quantos dias de venda dá o que está pronto; 99 quando não vende


ESSENTIAL = {CompanyType.RETAIL.value: PositionKind.SALESPERSON.value, CompanyType.MATRIX.value: PositionKind.WORKER.value, CompanyType.INDUSTRIAL.value: PositionKind.WORKER.value, CompanyType.CONSTRUCTION.value: PositionKind.WORKER.value}


@memo
def books(company: Company, now: int) -> Books:
    today = competence_day_of(now)
    period = {"competence_day__gte": today - DAYS, "competence_day__lt": today}
    sold = MarketTransaction.objects.filter(seller_kind="company", seller_id=company.pk, **period).aggregate(n=Sum("quantity"))["n"] or 0
    made = StockMovement.objects.filter(company=company, operation="production", at__gt=now - DAYS * 86_400).aggregate(n=Sum("delta"))["n"] or 0
    pay = WorkWage.objects.filter(company=company, at__gt=now - DAYS * 86_400).aggregate(s=Sum("due"), n=Count("pk"))
    capacity = SupportWork.objects.filter(company=company, kind=PositionKind.SALESPERSON.value, **period).aggregate(n=Sum("contribution"))["n"] or 0
    staff = Position.objects.filter(company=company, kind=ESSENTIAL.get(company.type, ""), status=PositionStatus.FILLED.value).count()
    from .business import inputs_of
    ready = StockItem.objects.filter(company=company).exclude(product__key__in=inputs_of(company.pk)).aggregate(n=Sum("quantity"))["n"] or 0
    return Books(int(sold), int(made), int(pay["s"] or 0), int(pay["n"] or 0), int(capacity), staff, ready / max(1, int(stock.capacity_of(company.stars).value)), ready * DAYS / sold if sold else 99.0 if ready else 0.0)


# --- gente ---------------------------------------------------------------------------------------------------------------------------------------------

def reorder(company: Company, now: int) -> Tuple[int, int]:
    """
    (com quanto repor, até quanto): um dia e meio e três dias do que a empresa vende ou gasta, por insumo. Com o aviso fixo em 20 unidades e compras de no máximo 50, uma loja que vendia 120 pães por dia
    ficava vazia com mil pães parados na padaria: foi assim que cem Bots passaram fome no oitavo dia.
    """
    from .business import LOW_STOCK
    b = books(company, now)
    daily = Decimal(b.sold if company.type == CompanyType.RETAIL.value else max(b.made, b.sold)) / DAYS
    return max(LOW_STOCK, int(daily * Decimal("1.5"))), max(BATCH, int(daily * 3))


def purchase(company: Company, product: str, now: int) -> int:
    """Quantas unidades comprar agora: o que falta para três dias, no espaço que há no armazém."""
    have = stock.used_of(company.pk) if company.type == CompanyType.RETAIL.value else stock.quantity_of(company.pk, product)
    space = int(stock.capacity_of(company.stars).value) - stock.used_of(company.pk)
    return max(0, min(reorder(company, now)[1] - have, space))


def wanted(company: Company) -> bool:
    """O que ela produz falta no Mercado, e há insumo para mais gente trabalhar."""
    from . import business
    line = production.line_of(company.pk)
    if line is None or not line.product_id or line.product.key not in business.in_short_supply():
        return False
    return _fed(company)


def _fed(company: Company) -> bool:
    from .business import LOW_STOCK, inputs_of
    return all(stock.quantity_of(company.pk, key) >= LOW_STOCK for key in inputs_of(company.pk))


def needs_staff(company: Company, b: Books) -> bool:
    if company.type not in ESSENTIAL:
        return False
    if b.essential == 0:
        return True
    if company.type == CompanyType.RETAIL.value:
        return b.capacity > 0 and b.sold >= BUSY * b.capacity and stock.used_of(company.pk) > 0
    if company.type == CompanyType.CONSTRUCTION.value:
        return False
    return (b.sold > 0 and b.shelf < FAST and _fed(company)) or wanted(company)


def overstaffed(company: Company, b: Books, now: Optional[int] = None) -> bool:
    if b.essential < 2:
        return False
    now = game_clock.now() if now is None else now
    people = Position.objects.filter(company=company, kind=ESSENTIAL.get(company.type, ""))
    if company.founded_at > now - SETTLE_DAYS * 86_400 or people.filter(hired_at__isnull=False, closed_at__gt=now - DAYS * 86_400).exists():
        return False                                        # ainda não dá para saber; ou alguém acabou de sair, e o efeito não apareceu
    if company.type == CompanyType.RETAIL.value:
        return b.capacity > 0 and b.sold < EMPTY * b.capacity
    return company.type in (CompanyType.MATRIX.value, CompanyType.INDUSTRIAL.value) and (b.room >= FULL_SHARE or b.shelf > 2 * SLOW)


def leaving(company: Company) -> List[int]:
    """Quem sai primeiro quando há gente demais: o salário mais alto da função essencial; no empate, o mais novo na casa."""
    rows = Position.objects.filter(company=company, kind=ESSENTIAL.get(company.type, ""), status=PositionStatus.FILLED.value).order_by("-salary", "-hired_at", "-pk")
    return list(rows.values_list("pk", flat=True)[:1])


def worth_of_a_work(company: Company, b: Books) -> Optional[Decimal]:
    """Quanto um Trabalhar rende à empresa, já sem o material e o imposto; None sem movimento para medir."""
    line = production.line_of(company.pk)
    key = line.product.key if line is not None and line.product_id else StockItem.objects.filter(company=company).order_by("-quantity").values_list("product__key", flat=True).first()
    if key is None or not b.works or not (b.made or b.sold):
        return None
    price = last_price(company.pk, key) or pricing.reference_of(catalog.get_product(key))
    if price is None:
        return None
    units = Decimal(b.made if company.type != CompanyType.RETAIL.value else min(b.capacity, max(b.sold, 1) * 2)) / b.works
    return units * (Decimal(price) * (1 - legal.sales_tax_rate()) - (material_cost(company.pk, key, DAYS) or 0)) * WORKER_SHARE


def first_wage() -> int:
    """A menor oferta decente: o salário mínimo do dia em `FIRST_WAGE_WORKS` trabalhos."""
    from legislation.laws import in_force_value
    return max(100, int(in_force_value("minimum_wage", "cents", company_params.MIN_WAGE_PER_DAY_CENTS)) // FIRST_WAGE_WORKS)


def wage_offer(company: Company, kind: str, b: Books, now: int) -> int:
    """O que se paga na própria casa (ou no mural) pela função; 25% a mais do que a vaga que encalhou; até o que um Trabalhar rende."""
    stale = Position.objects.filter(company=company, kind=kind, status=PositionStatus.CLOSED.value, holder__isnull=True, hired_at__isnull=True, closed_at__gt=now - 5 * 86_400).order_by("-closed_at").values_list("salary", flat=True).first()
    own = Position.objects.filter(company=company, kind=kind, status=PositionStatus.FILLED.value).order_by("salary").values_list("salary", flat=True).first()
    around = Position.objects.filter(kind=kind, status=PositionStatus.OPEN.value).exclude(company=company).order_by("salary").values_list("salary", flat=True).first()
    offer = Decimal(max(first_wage(), min(x for x in (own, around) if x) if own or around else 0))
    if stale:
        offer = max(offer, stale * RAISE)
    top = worth_of_a_work(company, b)
    return int(max(Decimal(first_wage()), min(offer, top) if top is not None and top > 0 else offer).to_integral_value(rounding=ROUND_FLOOR))


def vacancies(companies: List[Company], now: int) -> List[Dict[str, Any]]:
    """As vagas que vale abrir: a função essencial, quando falta gente; e um cargo de apoio só para quem tem estrela e folga de um mês."""
    out = []
    for c in companies:
        if Position.objects.filter(company=c, status=PositionStatus.OPEN.value).count() >= (3 if wanted(c) else 1):           # com o produto em falta, mais de uma vaga de cada vez
            continue
        b, cash = books(c, now), ledger.available_of(company_account(c.pk).pk)
        if needs_staff(c, b):
            wage = wage_offer(c, ESSENTIAL[c.type], b, now)
            if cash >= wage * WORKS_PER_DAY * 3:
                out.append({"company": c.pk, "kind": ESSENTIAL[c.type], "salary_cents": wage, "requirements": {}})
        elif c.type not in ESSENTIAL or (c.stars >= 2 and cash > 10 * b.wages):
            taken = set(Position.objects.filter(company=c, status=PositionStatus.FILLED.value).values_list("kind", flat=True))
            out += [{"company": c.pk, "kind": k.value, "salary_cents": 2 * first_wage(), "requirements": {}} for k in sorted(company_params.HIRABLE_KINDS[CompanyType(c.type)], key=lambda k: k.value) if k.value not in taken and k.value != ESSENTIAL.get(c.type)]
    return out


def stale_vacancies(company_ids: List[int], now: int) -> List[int]:
    """Vaga aberta há mais de um dia sem nenhum candidato: fechar e oferecer mais."""
    waiting = set(Application.objects.filter(position__company_id__in=company_ids, status="pending").values_list("position_id", flat=True))
    return [p for p in Position.objects.filter(company_id__in=company_ids, status=PositionStatus.OPEN.value, created_at__lt=now - VACANCY_SECONDS).values_list("pk", flat=True) if p not in waiting]


# --- preço --------------------------------------------------------------------------------------------------------------------------------------------------

@memo
def material_cost(company_id: int, product: str, days: int) -> Optional[Decimal]:
    """O que o material de uma unidade custou nas últimas compras da empresa; None quando ela não compra nada disto."""
    recipe = catalog.recipe_of(product)
    wanted = {product} | ({i.key for i in recipe.inputs} if recipe is not None else set())
    paid = {}
    for key in wanted:
        row = MarketTransaction.objects.filter(buyer_kind="company", buyer_id=company_id, product__key=key).order_by("-pk").values_list("quantity", "total_cents")[:10]
        if row:
            paid[key] = Decimal(sum(c for _, c in row)) / sum(q for q, _ in row)
    if product in paid:
        return paid[product]
    if recipe is not None and all(i.key in paid for i in recipe.inputs):
        return sum(paid[i.key] * i.quantity for i in recipe.inputs) / recipe.yield_quantity
    return None


@memo
def last_price(company_id: int, product: str) -> Optional[int]:
    return Offer.objects.filter(company_id=company_id, product__key=product).order_by("-pk").values_list("unit_price_cents", flat=True).first()


@memo
def priced_today(company_id: int, product: str, now: int) -> bool:
    """Já anunciou este produto há menos de um dia: o preço não muda a cada anúncio, ou em um dia de muito movimento ele subiria dez vezes."""
    return Offer.objects.filter(company_id=company_id, product__key=product, created_at__gt=now - 86_400).exists()


def costs(company: Company, product: str, b: Books) -> Dict[str, Decimal]:
    """
    `variable`: material e imposto, o mínimo para vender sem perder com a própria venda. `full`: mais o salário de uma equipe em uso NORMAL. Capacidade parada não entra no custo da unidade: é o erro que
    fazia o preço subir quando as vendas caíam.
    """
    material = material_cost(company.pk, product, DAYS) or Decimal(0)
    normal = max(b.sold, b.made, int(Decimal("0.7") * b.capacity))
    labour = Decimal(b.wages) / normal if normal else Decimal(0)
    net = 1 - legal.sales_tax_rate()
    return {"variable": material / net, "full": (material + labour) / net}


@memo
def stock_days(company_id: int, product: str, now: int) -> float:
    """Para quantos dias dá o estoque, no ritmo das últimas vendas."""
    today = competence_day_of(now)
    sold = MarketTransaction.objects.filter(seller_kind="company", seller_id=company_id, product__key=product, competence_day__gte=today - DAYS, competence_day__lt=today).aggregate(n=Sum("quantity"))["n"] or 0
    have = stock.quantity_of(company_id, product)
    return have * DAYS / sold if sold else (99.0 if have else 0.0)


def asking_price(company: Company, product, b: Books, now: int, noise: Decimal = Decimal(1)) -> Optional[int]:
    limits = pricing.limits_of(product)
    if limits is None:
        return None
    cost, before, days = costs(company, product.key, b), last_price(company.pk, product.key), stock_days(company.pk, product.key, now)
    piled = days > SLOW or b.room >= FULL_SHARE
    if before is None:
        price = max(cost["full"] * MARKUP, limits.reference if cost["full"] == 0 else Decimal(0))
    else:
        move = Decimal("0.92") if piled else Decimal("1.05") if days < FAST else Decimal(1)
        price = Decimal(before) * (1 if priced_today(company.pk, product.key, now) else move)
    price = max(price * noise, cost["variable"] if piled else cost["full"])
    return min(limits.highest, max(limits.lowest, int(price.to_integral_value(rounding=ROUND_CEILING))))


def stale_offers(company_ids: List[int], now: int) -> List[int]:
    """Anúncio velho de mercadoria encalhada: sai para voltar mais barato. Quem já está no piso do custo não ganha nada trocando."""
    out, prices = [], {}
    for o in Offer.objects.filter(company_id__in=company_ids, status="open", created_at__lt=now - STALE_SECONDS).select_related("company", "product"):
        if stock_days(o.company_id, o.product.key, now) > SLOW:
            key = (o.company_id, o.product_id)                      # vários anúncios do mesmo produto têm a mesma conta
            if key not in prices:
                prices[key] = asking_price(o.company, o.product, books(o.company, now), now)
            new = prices[key]
            if new is not None and new < o.unit_price_cents:
                out.append(o.pk)
    return out
