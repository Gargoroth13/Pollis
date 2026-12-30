"""
Preço dinâmico de referência e limites de preço (P-03; mandato do GD de 2026-12-27, 2.4 e 2.5).

Cada produto tem o PREÇO-BASE do catálogo (não muda; rankings e outras contas seguem usando) e uma REFERÊNCIA que anda uma vez por dia, no fechamento do dia, com o que aconteceu de verdade.

  1. VENDAS VÁLIDAS dos últimos 7 dias: concluídas e pagas. Ficam FORA (influência zero) as entre partes do mesmo controlador, as de liquidação e as que formam CÍRCULO (quem vendeu voltou a comprar o
     mesmo produto, direto ou por intermediários: componentes fortemente conexos do grafo vendedor → comprador). Cada par comprador-vendedor pesa no máximo 25% das unidades.
  2. PREÇO DE MERCADO = mediana ponderada pelas unidades (uma venda absurda não a move).
  3. CONFIANÇA de 0 a 1 = volume × diversidade de compradores × diversidade de vendedores. Pouco volume quase não mexe na referência; menos de 5 unidades, nada.
  4. PRESSÃO = (procura − oferta) ÷ (procura + oferta). Procura: venda diária média × 3 dias + metade das ordens de compra abertas há um dia ou mais (dinheiro reservado de verdade). Oferta: o estoque das
     empresas em operação. Anúncio sozinho e ordem cancelada não entram em lugar nenhum. Sem venda válida, a pressão só conta com ordens de 3 compradores diferentes.
  5. NOVA REFERÊNCIA = anterior + confiança × (mercado − anterior), × (1 + 5% × pressão), no máximo 5% por dia, sempre entre 25% e 400% do preço-base. Sem mercado nem pressão, volta 2% do caminho ao preço-base.

LIMITES = referência × (1 − margem de baixo) e × (1 + margem de cima). A margem vem da lei: a do produto, se houver; senão a da categoria; senão o padrão. O teto de preço do produto (11 §11.1.1) corta por cima.
Valem quando alguém FIXA um preço: anúncio, ordem de compra, proposta e aceite de contrato. O que foi fixado dentro dos limites continua valendo depois que eles andam (contrato assinado se cumpre, anúncio aberto vende).
Regimes especiais, de propósito fora dos limites e da referência: leilão de liquidação (25 F2) e compra de governo, que tem o teto próprio (`procurement.price_ceiling`), sempre preso também a estes limites.
Empresa INADIMPLENTE não vende a parte relacionada abaixo da referência (esvaziamento patrimonial).

Tudo fica gravado por dia em `ReferencePrice`, com as parcelas: a tela explica e a auditoria refaz.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from django.db.models import Sum

from catalog.models import Product
from companies.constants import CompanyStatus
from companies.models import StockItem
from companies.related import controllers
from core import clock as game_clock
from core.breakdown import Calc, Explained
from core.readscope import memo
from legislation.laws import in_force_value
from players.services import ActionResult

from . import params
from .constants import Channel, OrderStatus
from .models import MarketTransaction, PurchaseOrder, ReferencePrice

D, Q4 = Decimal, Decimal("0.0001")
CATEGORY_LAW, PRODUCT_LAW, CEILING_LAW = "price_margin_category", "price_margin_product", "price_ceiling"


# --- a referência em vigor -----------------------------------------------------------------------------------------------------------------

@memo
def _latest(product_id: int) -> Optional[ReferencePrice]:
    return ReferencePrice.objects.filter(product_id=product_id).order_by("-day").first()


def base_cents(product: Product) -> Optional[Decimal]:
    return None if product.base_price is None or product.base_price <= 0 else D(product.base_price) * 100


def reference_of(product: Product) -> Optional[Decimal]:
    """Centavos por unidade. Antes do primeiro dia fechado é o preço-base; sem preço-base não há referência (NULL ≠ 0) e o produto fica sem limites."""
    row = _latest(product.pk)
    return row.price_cents if row is not None else base_cents(product)


# --- limites ----------------------------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Limits:
    reference: Decimal
    lowest: int
    highest: int
    margin_from: str            # "product" | "category" | "default"
    lower: Explained
    upper: Explained

    def to_dict(self) -> Dict[str, Any]:
        return {"reference": str(self.reference), "lowest": self.lowest, "highest": self.highest, "margin_from": self.margin_from, "lower": self.lower.to_dict(), "upper": self.upper.to_dict()}


def margins(product: Product) -> Tuple[Decimal, Decimal, str]:
    """(% abaixo, % acima, de onde vem). A lei do produto prevalece sobre a da categoria, uma margem de cada vez."""
    low, high = params.PRICE_MARGINS[product.category]
    cat = f"{CATEGORY_LAW}:{product.category}"
    low, high = D(in_force_value(cat, "lower_percent", low)), D(in_force_value(cat, "upper_percent", high))
    own = f"{PRODUCT_LAW}:{product.key}"
    mine_low, mine_high = in_force_value(own, "lower_percent", None), in_force_value(own, "upper_percent", None)
    return low if mine_low is None else D(mine_low), high if mine_high is None else D(mine_high), "category" if mine_low is None and mine_high is None else "product"


def limits_of(product: Product) -> Optional[Limits]:
    ref = reference_of(product)
    if ref is None:
        return None
    low, high, source = margins(product)
    upper = Calc("reference_price", ref).mul("upper_margin", 1 + high / 100)
    ceiling = in_force_value(f"{CEILING_LAW}:{product.key}", "cents", None)
    if ceiling is not None:
        upper = upper.cap("price_ceiling_law", D(ceiling))
    top = max(1, int(upper.value.to_integral_value(rounding=ROUND_FLOOR)))
    lower = Calc("reference_price", ref).mul("lower_margin", 1 - low / 100).cap("highest_allowed", top)
    return Limits(ref, max(1, int(lower.value.to_integral_value(rounding=ROUND_CEILING))) if lower.value <= top else top, top, source, lower.result(), upper.result())


def price_refusal(product: Product, unit_price_cents: int) -> Optional[ActionResult]:
    """A porta única de quem fixa um preço."""
    limits = limits_of(product)
    if limits is None or limits.lowest <= unit_price_cents <= limits.highest:
        return None
    return ActionResult(False, "PRICE_OUTSIDE_LIMITS", {"product": product.key, "lowest": limits.lowest, "highest": limits.highest, "reference": int(limits.reference), "requested": unit_price_cents,
                                                        "explained": (limits.lower if unit_price_cents < limits.lowest else limits.upper).to_dict()})


def stripping_refusal(product: Product, unit_price_cents: int, seller: Tuple[str, int], buyer: Tuple[str, int]) -> Optional[ActionResult]:
    """Empresa inadimplente não esvazia o caixa vendendo barato a si mesma."""
    from companies import finance
    seller, buyer = ((str(getattr(k, "value", k)), i) for k, i in (seller, buyer))
    if seller[0] != "company":
        return None
    who = controllers([seller, buyer])
    a, b = who.get(seller), who.get(buyer)
    if a is None or a != b or finance.default_since(seller[1]) is None:
        return None
    ref = reference_of(product)
    if ref is None or unit_price_cents >= ref:
        return None
    return ActionResult(False, "RELATED_SALE_BELOW_REFERENCE", {"product": product.key, "reference": int(ref), "requested": unit_price_cents})


# --- o cálculo do dia ---------------------------------------------------------------------------------------------------------------------------

def circular(edges: Iterable[Tuple[Any, Any]]) -> Set[Tuple[Any, Any]]:
    """Arestas dentro de um componente fortemente conexo com mais de um nó (Tarjan iterativo, ordem determinística)."""
    graph: Dict[Any, List[Any]] = defaultdict(list)
    for a, b in sorted(set(edges)):
        graph[a].append(b)
    index, low, comp, stack, on, n = {}, {}, {}, [], set(), 0
    for root in sorted(graph):
        if root in index:
            continue
        work = [(root, iter(graph[root]))]
        index[root] = low[root] = n = n + 1
        stack.append(root)
        on.add(root)
        while work:
            node, it = work[-1]
            for nxt in it:
                if nxt not in index:
                    index[nxt] = low[nxt] = n = n + 1
                    stack.append(nxt)
                    on.add(nxt)
                    work.append((nxt, iter(graph.get(nxt, ()))))
                    break
                if nxt in on:
                    low[node] = min(low[node], index[nxt])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    while True:
                        x = stack.pop()
                        on.discard(x)
                        comp[x] = node
                        if x == node:
                            break
    return {(a, b) for a in graph for b in graph[a] if a != b and comp[a] == comp[b]}


Sale = Tuple[str, int, str, int, int, int]            # comprador (tipo, id), vendedor (tipo, id), unidades, preço


def eligible(sales: Sequence[Sale]) -> Tuple[List[Tuple[Any, Any, int, int]], Dict[str, int]]:
    """[(vendedor, comprador, unidades, preço)] já sem os negócios que não provam preço nenhum, por CONTROLADOR; e quantas unidades cada proteção tirou."""
    who = controllers([(s[0], s[1]) for s in sales] + [(s[2], s[3]) for s in sales])
    rows, dropped = [], {"related": 0, "circular": 0}
    for bk, bi, sk, si, units, price in sales:
        buyer, seller = who[(bk, bi)], who[(sk, si)]
        if buyer is not None and buyer == seller:
            dropped["related"] += units
            continue
        rows.append((f"{sk}:{si}" if seller is None else f"p:{seller}", f"{bk}:{bi}" if buyer is None else f"p:{buyer}", units, price))
    loops = circular((r[0], r[1]) for r in rows)
    fair = [r for r in rows if (r[0], r[1]) not in loops]
    dropped["circular"] = sum(r[2] for r in rows) - sum(r[2] for r in fair)
    return fair, dropped


def pair_cap(units: Iterable[int]) -> Decimal:
    """O maior peso que um par pode ter para não passar de `PAIR_WEIGHT_CAP` do total JÁ limitado. Com menos pares do que a conta permite, todos pesam o mesmo."""
    w, share = sorted((D(u) for u in units), reverse=True), params.PAIR_WEIGHT_CAP
    for k in range(len(w)):
        if k * share >= 1:
            break
        cap = share * sum(w[k:]) / (1 - k * share)
        if w[k] <= cap:
            return cap
    return w[-1]


def weighted_median(rows: Sequence[Tuple[Any, Any, int, int]]) -> Optional[Decimal]:
    """Mediana ponderada; nenhum par vendedor-comprador pesa mais do que `PAIR_WEIGHT_CAP` das unidades."""
    if not rows:
        return None
    pair: Dict[Tuple[Any, Any], int] = defaultdict(int)
    for s, b, units, _ in rows:
        pair[(s, b)] += units
    cap = pair_cap(pair.values())
    weights: Dict[int, Decimal] = defaultdict(D)
    for s, b, units, price in rows:
        weights[price] += D(units) * min(D(1), cap / pair[(s, b)])
    half, seen = sum(weights.values()) / 2, D(0)
    for price in sorted(weights):
        seen += weights[price]
        if seen >= half:
            return D(price)
    return None


def step(base: Decimal, previous: Decimal, market: Optional[Decimal], confidence: Decimal, pressure: Decimal, category: str = "") -> Explained:
    """Função pura: a referência de hoje a partir da de ontem, com as regras da categoria (sem categoria, as gerais)."""
    move, strength = params.rule(category, "max_daily_move"), params.rule(category, "pressure_strength")
    calc = Calc("previous_reference", previous)
    if market is not None and confidence > 0:
        calc.add("move_to_market", (market - previous) * confidence)
    if pressure:
        calc.mul("demand_pressure", 1 + strength * pressure)
    if (market is None or confidence == 0) and not pressure:
        calc.add("back_to_base", (base - previous) * params.REVERSION_RATE)
    calc.floor("daily_drop_limit", previous * (1 - move)).cap("daily_rise_limit", previous * (1 + move))
    return calc.floor("reference_floor", base * params.rule(category, "reference_floor")).cap("reference_ceiling", base * params.rule(category, "reference_ceiling")).result()


def signals(fair: Sequence[Tuple[Any, Any, int, int]], stock: int, orders: int, order_buyers: int, window: Optional[int] = None) -> Dict[str, Decimal]:
    """Confiança e pressão, de 0 a 1 e de −1 a 1."""
    units, buyers, sellers = sum(r[2] for r in fair), len({r[1] for r in fair}), len({r[0] for r in fair})
    confidence = D(0)
    if units >= params.MIN_UNITS:
        confidence = min(D(1), D(units) / params.FULL_UNITS) * min(D(1), D(buyers) / params.FULL_BUYERS) * (D(1) if sellers >= 2 else params.SINGLE_SELLER_WEIGHT)
    demand = D(units) / (window or params.WINDOW_DAYS) * params.COVER_DAYS + D(orders) / 2
    trusted = confidence if units >= params.MIN_UNITS else min(D(1), D(orders) / params.FULL_UNITS) if order_buyers >= params.FULL_BUYERS else D(0)
    pressure = (demand - stock) / (demand + stock) * trusted if trusted > 0 and demand + stock > 0 else D(0)
    return {"units": D(units), "buyers": D(buyers), "sellers": D(sellers), "confidence": confidence.quantize(Q4), "demand": demand.quantize(Q4), "pressure": pressure.quantize(Q4)}


def close_day(day: int, at: int) -> int:
    """Fecha a referência de `day` para todos os produtos com preço-base. Idempotente: um dia gravado não se recalcula."""
    done = set(ReferencePrice.objects.filter(day=day).values_list("product_id", flat=True))
    products = [p for p in Product.objects.order_by("pk") if base_cents(p) is not None and p.pk not in done]
    if not products:
        return 0
    sales: Dict[int, List[Sale]] = defaultdict(list)
    window = {p.pk: int(params.rule(p.category, "window_days")) for p in products}
    for r in MarketTransaction.objects.filter(competence_day__gt=day - max(window.values()), competence_day__lte=day).exclude(channel=Channel.LIQUIDATION.value) \
            .order_by("pk").values_list("product_id", "buyer_kind", "buyer_id", "seller_kind", "seller_id", "quantity", "unit_price_cents", "competence_day"):
        if r[0] in window and r[7] > day - window[r[0]]:
            sales[r[0]].append(r[1:7])
    stock = dict(StockItem.objects.filter(company__status=CompanyStatus.OPERATING.value).order_by().values_list("product_id").annotate(s=Sum("quantity")))
    waiting: Dict[int, List[Tuple[str, int, int]]] = defaultdict(list)
    for pid, kind, ident, left in PurchaseOrder.objects.filter(status=OrderStatus.OPEN.value, created_at__lte=at - params.ORDER_MIN_AGE).order_by("pk").values_list("product_id", "buyer_kind", "buyer_id", "remaining"):
        waiting[pid].append((kind, ident, left))
    before = {}
    for pid, price in ReferencePrice.objects.filter(day__lt=day).order_by("product_id", "day").values_list("product_id", "price_cents"):
        before[pid] = price                                                                    # o último dia gravado de cada produto
    rows = []
    for p in products:
        base, previous = base_cents(p), before.get(p.pk)
        fair, dropped = eligible(sales.get(p.pk, ()))
        orders = waiting.get(p.pk, ())
        who = controllers([(k, i) for k, i, _ in orders])
        s = signals(fair, stock.get(p.pk, 0), sum(o[2] for o in orders), len(set(who.values())), window[p.pk])
        market = weighted_median(fair) if s["confidence"] > 0 else None
        out = step(base, base if previous is None else previous, market, s["confidence"], s["pressure"], p.category)
        rows.append(ReferencePrice(product_id=p.pk, day=day, price_cents=out.value.quantize(Q4), previous_cents=(base if previous is None else previous).quantize(Q4), base_cents=base.quantize(Q4),
                                   market_cents=market, units=int(s["units"]), buyers=int(s["buyers"]), sellers=int(s["sellers"]), confidence=s["confidence"], pressure=s["pressure"], stock=stock.get(p.pk, 0),
                                   ordered=sum(o[2] for o in orders), excluded_related=dropped["related"], excluded_circular=dropped["circular"], computed_at=at, explained=out.to_dict()))
    ReferencePrice.objects.bulk_create(rows, ignore_conflicts=True)
    return len(rows)


# --- leitura -------------------------------------------------------------------------------------------------------------------------------------

def view(product: Product, days: int = 30, now: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """O que a página do produto mostra: base, referência, limites, por que mudou, histórico e tendência."""
    limits = limits_of(product)
    if limits is None:
        return None
    rows = list(ReferencePrice.objects.filter(product_id=product.pk).order_by("-day")[:days])[::-1]
    last = rows[-1] if rows else None
    week = rows[-8] if len(rows) >= 8 else rows[0] if rows else None
    trend = None if week is None or last is week else ((last.price_cents / week.price_cents - 1) * 100).quantize(D("0.1"))
    return {"base_cents": int(base_cents(product)), "limits": limits, "last": last, "trend_percent": trend, "history": [(r.day, r.price_cents) for r in rows],
            "computed_at": None if last is None else last.computed_at, "now": game_clock.now() if now is None else now}


def audit(report) -> None:
    """21: a cadeia diária bate (o anterior é o dia anterior gravado), o passo respeita o limite diário e a referência fica na faixa constitucional."""
    last: Dict[int, ReferencePrice] = {}
    category = dict(Product.objects.values_list("pk", "category"))
    for r in ReferencePrice.objects.order_by("product_id", "day").iterator():
        prev = last.get(r.product_id)
        if r.previous_cents != (r.base_cents if prev is None else prev.price_cents):
            report.add(21, "REFERENCE_CHAIN_BROKEN", product=r.product_id, day=r.day)
        slack = Q4 * 2
        move, low, high = (params.rule(category[r.product_id], n) for n in ("max_daily_move", "reference_floor", "reference_ceiling"))
        if not r.previous_cents * (1 - move) - slack <= r.price_cents <= r.previous_cents * (1 + move) + slack:
            report.add(21, "REFERENCE_MOVED_TOO_MUCH", product=r.product_id, day=r.day)
        if not r.base_cents * low - slack <= r.price_cents <= r.base_cents * high + slack:
            report.add(21, "REFERENCE_OUTSIDE_CORRIDOR", product=r.product_id, day=r.day)
        last[r.product_id] = r
    report.stats["reference_prices"] = len(last)
