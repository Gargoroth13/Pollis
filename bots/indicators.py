"""
Indicadores de um ensaio (GD 2026-12-24, §6): só LÊ o mundo e devolve números. Nada aqui decide, ajusta ou é visto por Bots.

Definições (para que dois ensaios sejam comparáveis):
  riqueza            saldo do jogador + caixa e estoque (a preço-base) das empresas de que é Dono − obrigações abertas delas
  desocupado         sem emprego, sem empresa em operação, sem cargo político e fora do Exército
  dia de comida      quanto custa repor a Nutrição que se perde num dia, no alimento mais barato à venda (Nutrição por centavo)
  poder de compra    renda líquida mediana do dia de quem teve renda ÷ custo do dia de comida
  cobertura          dias que a comida pronta (lojas + inventários + cestas) alimentaria a população
  em necessidade     Nutrição no zero e nada para comer em casa. Cada um pode estar assim por mais de um motivo, contados separados (`need`):
                       financial     não consegue pagar um dia do alimento mais barato (sem oferta nenhuma, vale o preço-base mais baixo)
                       no_product    não existe comida pronta parada em empresa nenhuma do país
                       no_commerce   a comida existe, mas nenhuma loja consegue vender agora (sem anúncio ou sem capacidade de atendimento no dia)
                       physical      internado, em Saúde Crítica ou em Burnout: não pode Trabalhar
                       no_public     internado por fome e ainda não alimentado pelo hospital, ou recusado por ele
                     no_recovery = não consegue comprar (qualquer dos três primeiros) E não consegue trabalhar E o hospital não o alimentou: sozinho, não sai disso
  mobilidade         correlação de Spearman entre a riqueza de agora e a de `MOBILITY_DAYS` fotos atrás (1 = ninguém trocou de lugar)
"""
from __future__ import annotations

from collections import Counter, defaultdict
from statistics import mean, median
from typing import Any, Dict, List, Optional

from django.db.models import Count, F, Sum

from companies import finance
from companies.constants import CompanyStatus, PositionKind, PositionStatus
from companies.models import Company, Position, SalesCapacityUse, StockItem, StockMovement, SupportWork
from core import clock as game_clock
from hospital.models import HospitalStay
from insolvency.models import Bankruptcy
from inventory.basket import daily_nutrition_need
from inventory.models import FoodBasket, InventoryItem
from ledger.constants import REMUNERATION_NATURES, TAX_NATURES, AccountKind, Nature, ObligationStatus
from ledger.models import Account, Entry, Obligation
from ledger.money import competence_day_of
from market import search
from market.models import MarketTransaction, Offer
from military.models import Soldier
from players.models import Player
from politics.models import Candidacy, Mandate, Vote
from travel.models import PlayerLocation

from . import circulation

DAY, MOBILITY_DAYS = 86_400, 7
GOVERNMENTS = (AccountKind.UNION.value, AccountKind.STATE.value, AccountKind.MUNICIPALITY.value)


def gini(values: List[float]) -> Optional[float]:
    v = sorted(max(0, x) for x in values)
    total = sum(v)
    if not v or not total:
        return None
    return round(2 * sum(i * x for i, x in enumerate(v, 1)) / (len(v) * total) - (len(v) + 1) / len(v), 4)


def _ranks(values: List[float]) -> List[float]:
    order, out = sorted(range(len(values)), key=lambda i: values[i]), [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2
        i = j + 1
    return out


def spearman(a: List[float], b: List[float]) -> Optional[float]:
    if len(a) < 3:
        return None
    x, y = _ranks(a), _ranks(b)
    mx, my = mean(x), mean(y)
    sx, sy = sum((i - mx) ** 2 for i in x), sum((i - my) ** 2 for i in y)
    return round(sum((i - mx) * (j - my) for i, j in zip(x, y)) / (sx * sy) ** 0.5, 4) if sx and sy else None


def wealth() -> Dict[int, int]:
    out = {o: b for o, b in Account.objects.filter(kind=AccountKind.PLAYER.value).values_list("owner_id", "balance")}
    owner = dict(Position.objects.filter(kind=PositionKind.OWNER.value, holder__isnull=False, company__status=CompanyStatus.OPERATING.value).values_list("company_id", "holder_id"))
    for company, balance in Account.objects.filter(kind=AccountKind.COMPANY.value, owner_id__in=owner).values_list("owner_id", "balance"):
        out[owner[company]] = out.get(owner[company], 0) + balance
    for company, value in StockItem.objects.filter(company__in=owner, product__base_price__isnull=False).values_list("company_id").annotate(v=Sum(F("quantity") * F("product__base_price"))):
        out[owner[company]] = out.get(owner[company], 0) + int(value * 100)
    for company, owed in Obligation.objects.filter(status=ObligationStatus.OPEN.value, debtor__owner_id__in=owner, debtor__kind=AccountKind.COMPANY.value).values_list("debtor__owner_id").annotate(v=Sum(F("amount_due") - F("amount_paid"))):
        out[owner[company]] = out.get(owner[company], 0) - int(owed)
    return out


def food_day() -> Dict[str, Any]:
    """
    O alimento mais barato por ponto de Nutrição entre as ofertas de Varejo, e quanto custa um dia dele. `product` diz QUAL é: nem sempre é pão. `unit_price_cents` é o preço anunciado;
    `day_cost_cents` é o custo que o jogador paga, já com o subsídio, e `day_cost_announced_cents`, sem ele.
    """
    from catalog import services as catalog
    best = None
    for row in search.cheapest_per_product(search.Query(purpose="food", audience="player"), 50):
        gain = catalog.food_of(row["product"]).nutrition_amount
        if gain and (best is None or row["net_unit_price_cents"] / gain < best[0]):
            best = (row["net_unit_price_cents"] / gain, row, gain)
    if best is None:
        return {"product": None, "unit_price_cents": None, "net_unit_price_cents": None, "day_cost_cents": None, "day_cost_announced_cents": None}
    row, need = best[1], daily_nutrition_need().value
    return {"product": row["product"], "unit_price_cents": row["unit_price_cents"], "net_unit_price_cents": row["net_unit_price_cents"], "day_cost_cents": int(best[0] * need), "day_cost_announced_cents": int(row["unit_price_cents"] / best[2] * need)}


def prices_of(product: str, after_seq: int, until_seq: int) -> Dict[str, Any]:
    """
    Os preços de UM produto no Varejo, cada um com o seu nome: anunciado (o mais barato agora), pago (média ponderada pelas unidades na janela), pago depois do subsídio, e o de referência.
    None = não havia anúncio, ou ninguém comprou: não é preço zero.
    """
    from catalog import services as catalog
    from market import pricing
    item = catalog.get_product(product)
    offers = Offer.objects.filter(status="open", product__key=product, company__type="retail")
    sold = dict(Entry.objects.filter(seq__gt=after_seq, seq__lte=until_seq, nature=Nature.SALE.value, from_account__kind=AccountKind.PLAYER.value, reference_kind="market_offer").values_list("transaction__key", "amount"))
    units = cents = help_ = 0
    keys = []
    for key, quantity, total in MarketTransaction.objects.filter(ledger_key__in=list(sold), product__key=product).values_list("ledger_key", "quantity", "total_cents"):
        units, cents = units + quantity, cents + total
        keys.append(f"{key}:subsidy")
    if keys:
        help_ = Entry.objects.filter(transaction__key__in=keys, nature=Nature.SUBSIDY.value).aggregate(v=Sum("amount"))["v"] or 0
    ref = pricing.reference_of(item)
    return {"announced_cents": offers.order_by("unit_price_cents").values_list("unit_price_cents", flat=True).first(), "units_sold": int(units), "paid_cents": round(cents / units, 1) if units else None, "paid_after_subsidy_cents": round((cents - help_) / units, 1) if units else None,
            "reference_cents": None if ref is None else round(float(ref), 1), "sellers": offers.values("company").distinct().count()}


def _food_points() -> Dict[str, float]:
    nutrition = {"product__food__nutrition_amount__gt": 0}
    def points(qs, qty):
        return float(qs.aggregate(v=Sum(F(qty) * F("product__food__nutrition_amount")))["v"] or 0)
    return {"shops": points(StockItem.objects.filter(company__type="retail", company__status=CompanyStatus.OPERATING.value, **nutrition), "quantity"),
            "on_sale": points(Offer.objects.filter(status="open", company__type="retail", **nutrition), "remaining"),
            "industry": points(StockItem.objects.exclude(company__type="retail").filter(company__status=CompanyStatus.OPERATING.value, **nutrition), "quantity"),
            "homes": points(InventoryItem.objects.filter(**nutrition), "quantity"), "baskets": points(FoodBasket.objects.filter(remaining__gt=0), "remaining")}


def _shops() -> Dict[str, int]:
    """Atendimento do Varejo no último dia completo (02 §11.2). Lojas com comida à venda e quantas delas têm vendedor contratado: sem vendedor o produto fica na prateleira (02 §11.2)."""
    with_food = set(Offer.objects.filter(status="open", company__type="retail", product__food__isnull=False).values_list("company_id", flat=True))
    staffed = set(Position.objects.filter(company__in=with_food, kind=PositionKind.SALESPERSON.value, status=PositionStatus.FILLED.value).values_list("company_id", flat=True))
    today = competence_day_of(game_clock.now()) - 1                    # a foto sai no começo do dia: o último dia completo é ontem
    made = SupportWork.objects.filter(kind=PositionKind.SALESPERSON.value, competence_day=today).aggregate(n=Sum("contribution"), w=Count("pk"))
    return {"with_food": len(with_food), "with_food_and_seller": len(staffed), "sellers_works_yesterday": made["w"], "service_capacity_yesterday": int(made["n"] or 0),
            "service_used_yesterday": SalesCapacityUse.objects.filter(competence_day=today).aggregate(n=Sum("quantity"))["n"] or 0}


def _need(players, fed, cash, day_cost: Optional[int], points: Dict[str, float], now: int) -> Dict[str, int]:
    """Quem está em necessidade, por quê, e quantos não têm como sair (mandato de 2026-12-27, 5.2). Os motivos se sobrepõem de propósito."""
    from catalog.models import Product
    hungry = [p for p in players if p[2] <= 0 and p[0] not in fed]
    ready = points["shops"] + points["industry"]
    selling = search.cheapest_per_product(search.Query(purpose="food", audience="player", sells_now=True), 1)
    if day_cost is None:                                                        # ninguém anuncia: a referência é o alimento mais barato do catálogo
        per_point = min((float(b) * 100 / float(g) for b, g in Product.objects.filter(food__nutrition_amount__gt=0, base_price__isnull=False).values_list("base_price", "food__nutrition_amount")), default=None)
        day_cost = None if per_point is None else int(per_point * float(daily_nutrition_need().value))
    unfed = set(HospitalStay.objects.filter(until__gt=now, feeding__in=("waiting", "unserved")).values_list("player_id", flat=True))
    served = set(HospitalStay.objects.filter(until__gt=now, feeding="fed").values_list("player_id", flat=True))
    out = Counter()
    for pk, _, _, until, critical, burnout in hungry:
        poor = day_cost is not None and cash.get(pk, 0) < day_cost
        body = bool(critical or burnout or (until or 0) > now)
        cannot_buy = poor or ready <= 0 or not selling
        out.update({"financial": poor, "no_product": ready <= 0, "no_commerce": ready > 0 and not selling, "physical": body, "no_public": pk in unfed, "no_recovery": cannot_buy and body and pk not in served})
    return {"in_need": len(hungry), **{k: int(out[k]) for k in ("financial", "no_product", "no_commerce", "physical", "no_public", "no_recovery")}}


def _made_points(made: Dict[str, int]) -> float:
    from catalog.models import Product
    gain = {k: float(v) for k, v in Product.objects.filter(key__in=made, food__nutrition_amount__gt=0).values_list("key", "food__nutrition_amount")}
    return round(sum(units * gain.get(k, 0) for k, units in made.items()), 1)


def _cities(players, fed, now: int) -> Dict[str, Dict[str, int]]:
    """Por cidade onde as pessoas estão: quantas, quantas sem Nutrição nem comida em casa, e a comida à venda nas lojas de lá."""
    from geography.models import City
    from properties.models import CompanyLocation
    where = dict(PlayerLocation.objects.values_list("player_id", "lot__neighborhood__city_id"))
    names = dict(City.objects.values_list("pk", "name"))
    located = dict(CompanyLocation.objects.values_list("company_id", "lot__neighborhood__city_id"))
    out = {name: {"residents": 0, "without_food_in_reach": 0, "food_on_sale": 0} for name in names.values()}
    for p in players:
        row = out[names[where[p[0]]]]
        row["residents"] += 1
        row["without_food_in_reach"] += int(p[2] <= 0 and p[0] not in fed)
    for company, units in Offer.objects.filter(status="open", company__type="retail", product__food__nutrition_amount__gt=0).values_list("company_id").annotate(v=Sum("remaining")).order_by():
        if company in located:
            out[names[located[company]]]["food_on_sale"] += int(units)
    return out


def snapshot(previous: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Uma foto. As variáveis de fluxo (`day_*`) cobrem exatamente o tempo desde a foto anterior (`window_days`; quase sempre 1), para que somá-las não conte nada duas vezes."""
    now, today = game_clock.now(), competence_day_of(game_clock.now())
    since = previous[-1]["at"] if previous else now - DAY
    window = (now - since) / DAY
    players = list(Player.objects.order_by("pk").values_list("pk", "health", "nutrition", "hospitalized_until", "health_critical", "burnout_active"))
    n = len(players)
    rich = wealth()
    fortunes = [rich.get(p[0], 0) for p in players]
    employed = set(Position.objects.filter(status=PositionStatus.FILLED.value).exclude(kind=PositionKind.OWNER.value).values_list("holder_id", flat=True))
    owners = set(Position.objects.filter(kind=PositionKind.OWNER.value, holder__isnull=False, company__status=CompanyStatus.OPERATING.value).values_list("holder_id", flat=True))
    offices = Counter(Mandate.objects.filter(ended_at__isnull=True).values_list("holder_id", flat=True))
    soldiers = set(Soldier.objects.filter(ended_at__isnull=True).values_list("player_id", flat=True))
    busy = employed | owners | set(offices) | soldiers
    flows: Dict[str, int] = defaultdict(int)
    income: Dict[int, int] = defaultdict(int)
    wages: Dict[int, int] = defaultdict(int)
    remuneration = {x.value for x in REMUNERATION_NATURES}
    taxes = {x.value for x in TAX_NATURES}
    volume, seq = 0, circulation.last_seq()
    window_entries = Entry.objects.filter(seq__gt=previous[-1]["ledger_seq"], seq__lte=seq) if previous else Entry.objects.filter(at__gt=since, at__lte=now)      # pela ordem do registro: o que acontece no mesmo segundo da foto não se perde
    for nature, src, dst, dst_owner, amount in window_entries.values_list("nature", "from_account__kind", "to_account__kind", "to_account__owner_id").annotate(v=Sum("amount")):
        if nature == Nature.SCENARIO_GRANT.value:
            continue
        volume += amount
        if nature in taxes and dst in GOVERNMENTS:
            flows["tax"] += amount
        if dst in GOVERNMENTS and src not in GOVERNMENTS:
            flows["public_revenue"] += amount
        if src in GOVERNMENTS and dst not in GOVERNMENTS:
            flows["public_spending"] += amount
        if nature == Nature.TREATMENT.value and dst in GOVERNMENTS:
            flows["patient_payments"] += amount
        if nature == Nature.REIMBURSEMENT.value and src in GOVERNMENTS and dst in GOVERNMENTS:
            flows["reimbursements"] += amount
        if dst == AccountKind.PLAYER.value:
            income[dst_owner] += amount
            if nature in remuneration:
                wages[dst_owner] += amount
    food, points = food_day(), _food_points()
    need = float(daily_nutrition_need().value) * n
    earned = sorted(income.values())
    pay = sorted(wages.values())
    companies = Counter(Company.objects.filter(status=CompanyStatus.OPERATING.value).values_list("type", flat=True))
    states = Counter(finance.state_of(pk).value for pk in Company.objects.filter(status=CompanyStatus.OPERATING.value).values_list("pk", flat=True))
    sales = list(MarketTransaction.objects.filter(at__gt=since, at__lte=now).values("product__key", "channel").annotate(units=Sum("quantity"), cents=Sum("total_cents")).order_by())
    by_seller = Counter()
    for seller, cents in MarketTransaction.objects.filter(at__gt=since, at__lte=now, seller_kind="company").values_list("seller_id").annotate(v=Sum("total_cents")).order_by():
        by_seller[seller] = cents
    sold = sum(by_seller.values())
    made = {f"{k}": int(v) for k, v in StockMovement.objects.filter(at__gt=since, at__lte=now, operation="production").values_list("product__key").annotate(v=Sum("delta")).order_by()}
    stays = HospitalStay.objects.all()
    per_player = Counter(stays.values_list("player_id", flat=True))
    in_hospital = [p for p in players if p[3] is not None and p[3] > now]
    fed = {p for p in InventoryItem.objects.filter(product__food__nutrition_amount__gt=0, quantity__gt=0).values_list("player_id", flat=True)} | set(
        FoodBasket.objects.filter(remaining__gt=0).values_list("player_id", flat=True))
    cash = dict(Account.objects.filter(kind=AccountKind.PLAYER.value).values_list("owner_id", "balance"))
    day_cost = food["day_cost_cents"]
    need_now = _need(players, fed, cash, day_cost, points, now)
    open_debt = Obligation.objects.filter(status=ObligationStatus.OPEN.value)
    old = previous[-MOBILITY_DAYS]["_wealth"] if previous and len(previous) >= MOBILITY_DAYS else None
    both = [p for p in rich if old and str(p) in old]
    decile = max(1, n // 10)
    richest = sorted(fortunes, reverse=True)
    out = {
        "at": now, "window_days": round(window, 4), "population": n, "unemployed": sum(p[0] not in busy for p in players), "employed": len(employed), "owners": len(owners),
        "wealth": {"mean": int(mean(fortunes)) if fortunes else 0, "median": int(median(fortunes)) if fortunes else 0, "gini": gini(fortunes), "top10_share": round(sum(richest[:decile]) / sum(richest), 4) if sum(richest) > 0 else None,
                   "deciles": [int(sorted(fortunes)[min(n - 1, i * n // 10)]) for i in range(10)] if n else []},
        "mobility_spearman": spearman([rich[p] for p in both], [old[str(p)] for p in both]) if both else None,
        "day_wage": {"earners": len(pay), "mean": int(mean(pay)) if pay else None, "median": int(median(pay)) if pay else None}, "day_income_median": int(median(earned)) if earned else None,
        "food": {**food, "points": points, "shop_coverage_days": round(points["shops"] / need, 2) if need else None, "coverage_days": round((points["shops"] + points["homes"] + points["baskets"]) / need, 2) if need else None,
                 "purchasing_power_days": round(median(earned) / day_cost, 2) if earned and day_cost else None},
        "health": {"in_hospital": len(in_hospital), "critical": sum(bool(p[4]) for p in players), "no_nutrition": sum(p[2] <= 0 for p in players), "burnout": sum(bool(p[5]) for p in players),
                   "stays_total": stays.count(), "stays_day": stays.filter(admitted_at__gt=since).count(), "malnutrition_total": stays.filter(malnutrition=True).count(),
                   "patients": len(per_player), "recurrent_patients": sum(v > 1 for v in per_player.values()), "fed": stays.filter(feeding="fed").count(),
                   "feeding_cost_cents": stays.aggregate(v=Sum("cost_cents"))["v"] or 0, "stranded": need_now["no_recovery"]}, "need": need_now, "cities": _cities(players, fed, now),
        "food_balance": {"produced_points": _made_points(made), "needed_points": round(need * window, 1)},
        "shops": _shops(), "companies": {"by_type": dict(companies), "states": dict(states), "stars": dict(Counter(Company.objects.filter(status=CompanyStatus.OPERATING.value).values_list("stars", flat=True))),
                      "founded_total": Company.objects.exclude(founding_key__startswith="scenario:").count(), "founded_day": Company.objects.filter(founded_at__gt=since).exclude(founding_key__startswith="scenario:").count(),
                      "bankruptcies_total": Bankruptcy.objects.count(), "sales_hhi": round(sum((v / sold) ** 2 for v in by_seller.values()), 4) if sold else None,
                      "owners_top_share": round(max(Counter(Position.objects.filter(kind=PositionKind.OWNER.value, holder__isnull=False, company__status=CompanyStatus.OPERATING.value).values_list("holder_id", flat=True)).values(), default=0) / max(1, sum(companies.values())), 4)},
        "day_production": made, "stock": {k: int(v) for k, v in StockItem.objects.filter(company__status=CompanyStatus.OPERATING.value).values_list("product__key").annotate(v=Sum("quantity")).order_by()},
        "day_trade": {"units": sum(s["units"] for s in sales), "cents": sum(s["cents"] for s in sales), "by_product": {f"{s['product__key']}:{s['channel']}": [int(s["units"]), int(s["cents"])] for s in sales}},
        "day_money_moved": volume, "money_by_kind": {k: int(v or 0) for k, v in Account.objects.values_list("kind").annotate(v=Sum("balance"))}, "day_public": dict(flows),
        "bread": prices_of("bread", previous[-1]["ledger_seq"] if previous else 0, seq), "ledger_seq": seq, "flows": circulation.flows(previous[-1]["ledger_seq"], seq) if previous else [], "committed_by_kind": circulation.committed(),
        "debt": {"open_cents": int(open_debt.aggregate(v=Sum(F("amount_due") - F("amount_paid")))["v"] or 0), "open": open_debt.count()},
        "politics": {"votes_total": Vote.objects.count(), "voters": Vote.objects.values("voter_id").distinct().count(), "candidacies": Candidacy.objects.count(), "office_holders": len(offices),
                     "office_holders_with_company": len(set(offices) & owners), "distinct_people_in_office": Mandate.objects.values("holder_id").distinct().count()},
        "_wealth": {str(k): v for k, v in rich.items()},
    }
    return out


def public(series: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """As fotos sem o detalhe por jogador (que só serve à mobilidade)."""
    return [{k: v for k, v in s.items() if not k.startswith("_")} for s in series]
