"""
Diagnóstico econômico de um mundo (GD 2026-12-30, seções 3.3, 3.4, 4 e 5): empresas, patrimônio e mobilidade, governos e a cadeia do pão. Só lê; nada aqui entra em regra, ranking ou decisão de Bot.

Regras de medida, valem para tudo:
  - dinheiro vem do registro monetário; vendas, de `MarketTransaction` e das entregas de contrato; produção e estoque, da trilha de estoque. Nada é estimado a partir de preço anunciado
  - o que não se mede é None (NULL ≠ 0)
  - o patrimônio OFICIAL (11/14.3.1: saldo + créditos − dívidas) sai de `rankings.live`; as outras medidas são experimentais e ficam ao lado, com nome próprio
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time
from statistics import median
from typing import Any, Dict, List, Optional

from django.db.models import Count, F, Min, Sum

from budget.models import Bond, BudgetPlan, BudgetPlanLine, GovernmentDecision
from catalog import services as catalog
from catalog.models import Product
from companies.constants import CompanyStatus, CompanyType, PositionKind
from companies.models import Company, Position, StockItem, StockMovement, WorkWage
from contracts.models import Contract
from core import clock as game_clock
from insolvency.models import Bankruptcy
from inventory.models import InventoryItem
from ledger.constants import AccountKind as K, HoldStatus, Nature as N, ObligationStatus
from ledger.models import Account, Entry, Hold, Obligation
from ledger.money import competence_day_of, local_dt
from market import pricing
from market.models import MarketTransaction, Offer, ReferencePrice
from players.models import Player
from politics.models import Mandate
from properties import valuation
from properties.models import LotTitle
from works.models import PublicWork

from . import circulation

DAY = 86_400
WORKING_DAYS = 7                        # caixa além de tantos dias de contas conta como parado


def _ratio(a, b, places: int = 4) -> Optional[float]:
    return round(float(a) / float(b), places) if b else None


def _instant(day: int) -> int:
    """O começo de um dia de competência (24): o inverso de `competence_day_of`."""
    return int(datetime.combine(date.fromordinal(day), time(), local_dt(0).tzinfo).timestamp())


def _entries(**filters):
    return Entry.objects.filter(**filters).order_by()


def _sums(side: str, kind: str, after: int = 0) -> Dict[int, Dict[str, int]]:
    """dono → natureza → centavos, do lado `from` (pagou) ou `to` (recebeu)."""
    out: Dict[int, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for owner, nature, cents in _entries(**{f"{side}_account__kind": kind}, seq__gt=after).values_list(f"{side}_account__owner_id", "nature").annotate(v=Sum("amount")):
        out[owner][nature] += cents
    return out


def _held(kind: str) -> Dict[int, int]:
    return {o: int(v) for o, v in Hold.objects.filter(status=HoldStatus.ACTIVE.value, account__kind=kind).order_by().values_list("account__owner_id").annotate(v=Sum("amount"))}


def _balances(kind: str) -> Dict[int, int]:
    return dict(Account.objects.filter(kind=kind).values_list("owner_id", "balance"))


def _open_debt(side: str, kind: str) -> Dict[int, int]:
    return {o: int(v) for o, v in Obligation.objects.filter(status=ObligationStatus.OPEN.value, **{f"{side}__kind": kind}).order_by().values_list(f"{side}__owner_id").annotate(v=Sum(F("amount_due") - F("amount_paid")))}


# --- 3.4 empresas -----------------------------------------------------------------------------------------------------------------------------

def _paid_unit(company: int) -> Dict[str, float]:
    return {k: float(c) / u for k, c, u in MarketTransaction.objects.filter(buyer_kind="company", buyer_id=company).order_by().values_list("product__key").annotate(c=Sum("total_cents"), u=Sum("quantity")) if u}


def _unit_cost(key: str, paid: Dict[str, float], base: Dict[str, Optional[float]]) -> Optional[float]:
    """Material de uma unidade pelo que a empresa pagou; do que ela nunca comprou, pelo preço-base (estoque dado pelo cenário)."""
    if key in paid:
        return paid[key]
    recipe = catalog.recipe_of(key)
    if recipe is not None and any(i.key in paid for i in recipe.inputs):
        parts = [paid.get(i.key, base.get(i.key)) for i in recipe.inputs]
        return None if None in parts else sum(p * float(i.quantity) for p, i in zip(parts, recipe.inputs)) / float(recipe.yield_quantity)
    return None


def companies() -> List[Dict[str, Any]]:
    """
    Por empresa, do começo ao agora. MATERIAL VENDIDO = compras − o material que ainda está no estoque, ao preço que a empresa pagou (o que ela nunca comprou não tem custo de material: veio da terra ou do
    cenário). LUCRO BRUTO = receita − imposto de venda − material vendido. LUCRO LÍQUIDO = bruto − salários − salário do Dono − taxas, multas e juros. Aporte, distribuição de lucro, melhoria e
    empréstimo não são receita nem despesa.
    """
    now = game_clock.now()
    today = competence_day_of(now)
    got, spent = _sums("to", K.COMPANY.value), _sums("from", K.COMPANY.value)
    balance, held, owed, due = _balances(K.COMPANY.value), _held(K.COMPANY.value), _open_debt("debtor", K.COMPANY.value), _open_debt("creditor", K.COMPANY.value)
    base = {k: None if p is None else float(p) * 100 for k, p in Product.objects.values_list("key", "base_price")}
    stock: Dict[int, Dict[str, int]] = defaultdict(dict)
    for c, key, q in StockItem.objects.filter(quantity__gt=0).values_list("company_id", "product__key", "quantity"):
        stock[c][key] = q
    made: Dict[int, Dict[str, int]] = defaultdict(dict)
    for c, key, q in StockMovement.objects.filter(operation="production").order_by().values_list("company_id", "product__key").annotate(v=Sum("delta")):
        made[c][key] = int(q)
    tax_by: Dict[int, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for c, reference, cents in _entries(from_account__kind=K.COMPANY.value, nature=N.TAX_INCOME.value).values_list("from_account__owner_id", "reference_kind").annotate(v=Sum("amount")):
        tax_by[c][reference] += cents
    works = dict(_entries(from_account__kind=K.COMPANY.value, nature=N.WAGE.value).values_list("from_account__owner_id").annotate(n=Count("seq")))
    worked_by = dict(_entries(from_account__kind=K.COMPANY.value, nature=N.WAGE.value).values_list("from_account__owner_id").annotate(n=Count("to_account", distinct=True)))
    recent = dict(_entries(from_account__kind=K.COMPANY.value, competence_day__gte=today - WORKING_DAYS).exclude(nature__in=(N.PROFIT_DISTRIBUTION.value, N.COMPANY_UPGRADE.value)).values_list("from_account__owner_id").annotate(v=Sum("amount")))
    sold: Dict[int, Dict[str, List[int]]] = defaultdict(dict)
    market: Dict[str, int] = defaultdict(int)
    for c, key, units, cents in MarketTransaction.objects.filter(seller_kind="company").order_by().values_list("seller_id", "product__key").annotate(u=Sum("quantity"), v=Sum("total_cents")):
        sold[c][key] = [int(units), int(cents)]
        market[key] += int(cents)
    owners = dict(Position.objects.filter(kind=PositionKind.OWNER.value).values_list("company_id", "holder_id"))
    out = []
    for c in Company.objects.order_by("pk"):
        a, b, paid = got[c.pk], spent[c.pk], _paid_unit(c.pk)
        revenue = sum(a[n.value] for n in (N.SALE, N.PUBLIC_WORKS_PAYMENT, N.TUITION, N.RENT, N.PROFESSIONAL_FEE))
        costs = {k: _unit_cost(k, paid, base) for k in stock[c.pk]}
        in_stock = sum(int(q * costs[k]) for k, q in stock[c.pk].items() if costs[k] is not None)
        material = max(0, b[N.SALE.value] - in_stock)
        wages = b[N.WAGE.value] + tax_by[c.pk]["work_wage"]
        owner_pay = b[N.OWNER_SALARY.value] + tax_by[c.pk]["owner_payroll"]
        profit_out = b[N.PROFIT_DISTRIBUTION.value] + tax_by[c.pk]["profit_distribution"]
        fees = sum(b[n.value] for n in (N.PENALTY, N.INDEMNITY, N.PRODUCTION_CHANGE_FEE, N.TAX_PROPERTY, N.RENT, N.LOAN_INTEREST, N.PROFESSIONAL_FEE, N.TRAVEL_FEE, N.MAIL_FEE))
        gross = revenue - b[N.TAX_SALES.value] - material
        net = gross - wages - owner_pay - fees
        put_in = a[N.SCENARIO_GRANT.value] + a[N.DONATION.value]
        cash, weekly = balance.get(c.pk, 0), int(recent.get(c.pk, 0))
        units = sum(made[c.pk].values())
        key = max(sold[c.pk], key=lambda k: sold[c.pk][k][1], default=None)
        out.append({"company": c.pk, "name": c.name, "type": c.type, "status": c.status, "stars": c.stars, "owner": owners.get(c.pk), "initial": c.founding_key.startswith("scenario:"), "founded_day": competence_day_of(c.founded_at),
                    "main_product": key, "revenue": revenue, "purchases": b[N.SALE.value], "material_sold": material, "sales_tax": b[N.TAX_SALES.value], "gross_profit": gross, "wages": wages, "owner_salary": owner_pay, "fees": fees, "net_profit": net,
                    "operating_margin": _ratio(net, revenue), "gross_margin": _ratio(gross, revenue), "stock_at_cost": in_stock, "stock_units": sum(stock[c.pk].values()), "cash": cash, "reserved": held.get(c.pk, 0), "debts": owed.get(c.pk, 0), "receivables": due.get(c.pk, 0),
                    "working_capital": cash + in_stock + due.get(c.pk, 0) - owed.get(c.pk, 0), "weekly_costs": weekly, "idle_cash": max(0, cash - held.get(c.pk, 0) - weekly), "cash_days": _ratio(cash * WORKING_DAYS, weekly, 1), "profit_distributed": profit_out, "capital_in": put_in, "granted": a[N.SCENARIO_GRANT.value],
                    "investments": b[N.COMPANY_UPGRADE.value], "return_on_capital": _ratio(net, put_in), "employees_ever": worked_by.get(c.pk, 0), "works": works.get(c.pk, 0), "units_made": units, "units_per_work": _ratio(units, works.get(c.pk, 0), 2),
                    "wage_per_work": _ratio(wages, works.get(c.pk, 0), 1), "units_sold": sum(v[0] for v in sold[c.pk].values()), "market_share": None if key is None else _ratio(sold[c.pk][key][1], market[key]),
                    "unit_cost": _ratio(material + wages + owner_pay, sum(v[0] for v in sold[c.pk].values()), 1), "sold": sold[c.pk], "made": made[c.pk]})
    return out


ADD = ("revenue", "purchases", "material_sold", "sales_tax", "gross_profit", "wages", "owner_salary", "fees", "net_profit", "stock_at_cost", "cash", "reserved", "debts", "receivables", "idle_cash", "profit_distributed", "capital_in", "investments", "works", "units_made", "units_sold")


def sectors(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        s = out.setdefault(r["type"], {"companies": 0, "operating": 0, **{k: 0 for k in ADD}})
        s["companies"] += 1
        s["operating"] += r["status"] == CompanyStatus.OPERATING.value
        for k in ADD:
            s[k] += r[k]
    for s in out.values():
        s.update(operating_margin=_ratio(s["net_profit"], s["revenue"]), wage_share=_ratio(s["wages"], s["revenue"]), kept_profit_share=_ratio(s["net_profit"] - s["profit_distributed"], s["net_profit"]) if s["net_profit"] > 0 else None,
                 return_on_capital=_ratio(s["net_profit"], s["capital_in"]))
    return dict(sorted(out.items()))


# --- 4 patrimônio e mobilidade ------------------------------------------------------------------------------------------------------------------------

def _lots(now: int) -> Dict[tuple, int]:
    out: Dict[tuple, int] = defaultdict(int)
    for lot, kind, owner in LotTitle.objects.filter(owner_kind__in=("player", "company")).values_list("lot_id", "owner_kind", "owner_id"):
        out[(kind, owner)] += int(valuation.value_of(lot, now)[0])
    return out


INCOME = {"wages": (N.WAGE, N.MILITARY_PAY, N.PROFESSIONAL_FEE), "politics": (N.POLITICAL_SALARY,), "owner": (N.OWNER_SALARY, N.PROFIT_DISTRIBUTION), "sales": (N.SALE,), "other": (N.DONATION, N.RENT, N.PENALTY, N.REIMBURSEMENT, N.INDEMNITY, N.BOND_INTEREST, N.LOAN_INTEREST)}
SPENDING = {"purchases": (N.SALE, N.TAX_SALES), "travel": (N.TRAVEL_FEE,), "tuition": (N.TUITION,), "mail": (N.MAIL_FEE,), "auctions": (N.AUCTION_PAYMENT,), "company": (N.DONATION, N.COMPANY_FOUNDING), "militia": (N.MILITIA_FOUNDING, N.MILITIA_UPGRADE), "treatment": (N.TREATMENT,), "campaign": (N.CAMPAIGN_COST,)}


def _spending(paid: Dict[str, int], to_militias: int) -> Dict[str, int]:
    """Doação tem uma natureza só; o destino diz se foi capital para uma empresa ou contribuição para a milícia."""
    out = {k: sum(paid[n.value] for n in v) for k, v in SPENDING.items()}
    return {**out, "company": out["company"] - to_militias, "militia": out["militia"] + to_militias}


def players(firms: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Cada jogador: as medidas de patrimônio, separadas, e de onde veio e para onde foi o dinheiro dele."""
    from rankings import live
    now = game_clock.now()
    cash, held, owed, due = _balances(K.PLAYER.value), _held(K.PLAYER.value), _open_debt("debtor", K.PLAYER.value), _open_debt("creditor", K.PLAYER.value)
    lots, got, spent = _lots(now), _sums("to", K.PLAYER.value), _sums("from", K.PLAYER.value)
    goods = {p: int(v * 100) for p, v in InventoryItem.objects.filter(quantity__gt=0, product__base_price__isnull=False).order_by().values_list("player_id").annotate(v=Sum(F("quantity") * F("product__base_price")))}
    bonds = {p: int(v) for p, v in Bond.objects.filter(status="active").order_by().values_list("holder_id").annotate(v=Sum("principal_cents")) if p}
    to_militias = {p: int(v) for p, v in _entries(from_account__kind=K.PLAYER.value, to_account__kind=K.MILITIA_BANK.value).values_list("from_account__owner_id").annotate(v=Sum("amount"))}
    base = {k: 0 if p is None else float(p) * 100 for k, p in Product.objects.values_list("key", "base_price")}
    shelf: Dict[int, int] = defaultdict(int)
    for c, key, q in StockItem.objects.filter(quantity__gt=0).values_list("company_id", "product__key", "quantity"):
        shelf[c] += int(q * base[key])
    initial = set(Company.objects.filter(founding_key__startswith="scenario:").values_list("founder_id", flat=True))
    founded = dict(Company.objects.exclude(founding_key__startswith="scenario:").order_by().values_list("founder_id").annotate(at=Min("founded_at")))
    offices = set(Mandate.objects.values_list("holder_id", flat=True))
    official = {r["player_id"]: r["value"] for r in live.net_worth_of_accounts(Account.objects.filter(kind=K.PLAYER.value).values_list("pk", flat=True), now)}
    out = []
    for p, name, born in Player.objects.order_by("pk").values_list("pk", "user__username", "created_at_game"):
        mine = [f for f in firms if f["owner"] == p and f["status"] == CompanyStatus.OPERATING.value]
        firm_cash, firm_stock = sum(f["cash"] for f in mine), sum(shelf[f["company"]] for f in mine)
        firm = firm_cash + firm_stock + sum(f["receivables"] - f["debts"] + lots.get(("company", f["company"]), 0) for f in mine)
        balance, estate = cash.get(p, 0), lots.get(("player", p), 0)
        a, b = got[p], spent[p]
        out.append({"player": p, "name": name, "born_at": born, "available": balance - held.get(p, 0), "balance": balance, "committed": held.get(p, 0), "company_equity": firm, "company_cash": firm_cash, "company_stock": firm_stock, "real_estate": estate, "goods": goods.get(p, 0), "bonds": bonds.get(p, 0),
                    "receivables": due.get(p, 0), "debts": owed.get(p, 0), "official_net_worth": official.get(p), "full_net_worth": balance + firm + estate + goods.get(p, 0) + bonds.get(p, 0) + due.get(p, 0) - owed.get(p, 0),
                    "initial_owner": p in initial, "owner_now": bool(mine), "founded_after_days": None if p not in founded else round((founded[p] - born) / DAY, 1), "held_office": p in offices, "ever_worked": a[N.WAGE.value] > 0,
                    "income": {k: sum(a[n.value] for n in v) for k, v in INCOME.items()}, "spending": _spending(b, to_militias.get(p, 0)), "granted": a[N.SCENARIO_GRANT.value], "subsidy": a[N.SUBSIDY.value]})
    return out


def roles(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Dono inicial, quem abriu empresa depois, político sem empresa, trabalhador, e quem nunca teve nenhuma das três coisas."""
    def role(r):
        return ("initial_owner" if r["initial_owner"] else "later_owner" if r["founded_after_days"] is not None else "politician" if r["held_office"] else "worker" if r["ever_worked"] else "none")
    groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        groups[role(r)].append(r)
    med = lambda g, f: int(median(f(x) for x in g))                                                                                        # noqa: E731
    return {k: {"people": len(g), "median_full_net_worth": med(g, lambda x: x["full_net_worth"]), "median_cash": med(g, lambda x: x["balance"]), "median_official": med(g, lambda x: x["official_net_worth"] or 0),
                "income": {i: med(g, lambda x, i=i: x["income"][i]) for i in INCOME}, "spending": {i: med(g, lambda x, i=i: x["spending"][i]) for i in SPENDING}} for k, g in sorted(groups.items())}


def cohorts(rows: List[Dict[str, Any]], started_at: int) -> Dict[str, Dict[str, Any]]:
    """Quem estava desde o começo e quem chegou depois (seção 12, sociedade madura): dá para entrar num mundo que já anda?"""
    from .models import BotActionLog
    now, groups = game_clock.now(), defaultdict(list)
    for r in rows:
        day = (r["born_at"] - started_at) / DAY
        groups["from_the_start" if day < 3 else f"arrived_day_{int(day // 10) * 10}"].append(r)
    first_job = dict(BotActionLog.objects.filter(action="work", success=True).order_by().values_list("bot__player_id").annotate(at=Min("at")))
    out = {}
    for k, g in sorted(groups.items()):
        waits = [(first_job[r["player"]] - r["born_at"]) / DAY for r in g if r["player"] in first_job]
        out[k] = {"people": len(g), "days_here": round((now - median(r["born_at"] for r in g)) / DAY, 1), "median_full_net_worth": int(median(r["full_net_worth"] for r in g)), "median_cash": int(median(r["balance"] for r in g)), "worked": len(waits),
                  "median_days_to_first_work": round(median(waits), 1) if waits else None, "owners": sum(r["owner_now"] for r in g), "wages_per_day": int(median((r["income"]["wages"] + r["income"]["politics"]) / max(1, (now - r["born_at"]) / DAY) for r in g))}
    return out


def concentration(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Gini e fatia dos 10% mais ricos em cada medida: a desigualdade muda muito conforme o que se conta."""
    from .indicators import gini
    out = {}
    for key in ("balance", "official_net_worth", "company_equity", "real_estate", "full_net_worth"):
        values = sorted((r[key] or 0 for r in rows), reverse=True)
        total, top = sum(values), max(1, len(values) // 10)
        out[key] = {"gini": gini(values), "top10_share": _ratio(sum(values[:top]), total) if total > 0 else None, "median": int(median(values)) if values else None, "total": total}
    return out


def mobility(first: Optional[Dict[str, int]], last: Optional[Dict[str, int]], rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Quintos no começo e no fim (medida de `indicators.wealth`), e quem um salário leva a uma empresa. `first` é a foto com todos já nascidos."""
    from companies.constants import FOUNDING_COST_CENTS
    out: Dict[str, Any] = {"founders_later": sum(r["founded_after_days"] is not None for r in rows), "days_to_found": sorted(r["founded_after_days"] for r in rows if r["founded_after_days"] is not None)}
    cheapest = min(FOUNDING_COST_CENTS.values())
    now = game_clock.now()
    since = competence_day_of(now) - 14
    earned = dict(_entries(to_account__kind=K.PLAYER.value, competence_day__gte=since).exclude(nature=N.SCENARIO_GRANT.value).values_list("to_account__owner_id").annotate(v=Sum("amount")))
    gone = dict(_entries(from_account__kind=K.PLAYER.value, competence_day__gte=since).values_list("from_account__owner_id").annotate(v=Sum("amount")))
    can = far = never = 0
    for r in rows:
        if r["initial_owner"] or r["founded_after_days"] is not None:
            continue
        saving = (earned.get(r["player"], 0) - gone.get(r["player"], 0)) / 14
        missing = cheapest - r["available"]
        can += missing <= 0
        never += missing > 0 and saving <= 0
        far += missing > 0 and saving > 0 and missing / saving > 365
    others = sum(not r["initial_owner"] and r["founded_after_days"] is None for r in rows)
    out["reach_a_company"] = {"cheapest_founding_cents": cheapest, "people_without_company": others, "could_today": can, "saving_nothing": never, "more_than_a_year": far, "within_a_year": others - can - never - far}
    if first and last:
        both = sorted(set(first) & set(last))
        band = lambda w: {p: i * 5 // len(both) for i, p in enumerate(sorted(both, key=lambda x: (w[x], x)))}                                # noqa: E731
        a, b = band(first), band(last)
        out["quintiles"] = {"people": len(both), "up": sum(b[p] > a[p] for p in both), "same": sum(b[p] == a[p] for p in both), "down": sum(b[p] < a[p] for p in both),
                            "bottom_to_top_half": sum(a[p] == 0 and b[p] >= 3 for p in both), "top_to_bottom_half": sum(a[p] == 4 and b[p] <= 1 for p in both)}
    return out


# --- 3.3 governos ---------------------------------------------------------------------------------------------------------------------------------------

def governments() -> List[Dict[str, Any]]:
    today = competence_day_of(game_clock.now())
    out = []
    for kind in (K.UNION.value, K.STATE.value, K.MUNICIPALITY.value):
        got, spent, held, owed = _sums("to", kind), _sums("from", kind), _held(kind), _open_debt("debtor", kind)
        area: Dict[int, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for owner, nature, category, reference, cents in _entries(from_account__kind=kind).exclude(to_account__kind__in=(K.UNION.value, K.STATE.value, K.MUNICIPALITY.value)).values_list("from_account__owner_id", "nature", "category", "reference_kind").annotate(v=Sum("amount")):
            area[owner][circulation.purpose_of(nature, category, reference) or category or nature] += cents
        recent = dict(_entries(from_account__kind=kind, competence_day__gte=today - 7).exclude(nature=N.GOV_TRANSFER.value).values_list("from_account__owner_id").annotate(v=Sum("amount")))
        for owner, balance in sorted(_balances(kind).items()):
            a, b = got[owner], spent[owner]
            transfers = GovernmentDecision.objects.filter(kind="transfer", level=kind, territory_id=owner)
            sent = sorted(int(d.get("amount_cents") or d.get("amount") or 0) for d in transfers.values_list("data", flat=True))
            outside = sum(v for k, v in a.items() if k not in (N.GOV_TRANSFER.value, N.SCENARIO_GRANT.value))
            useful = sum(v for k, v in b.items() if k != N.GOV_TRANSFER.value)
            row = {"level": kind, "territory": owner, "granted": a[N.SCENARIO_GRANT.value], "own_revenue": outside, "transfers_in": a[N.GOV_TRANSFER.value], "transfers_out": b[N.GOV_TRANSFER.value], "spent_outside": useful, "balance": balance, "reserved": held.get(owner, 0), "debts": owed.get(owner, 0),
                   "revenue_by_nature": {k: v for k, v in sorted(a.items()) if v}, "spending_by_area": dict(sorted(area[owner].items())), "transfers": len(sent), "median_transfer": int(median(sent)) if sent else None, "largest_transfer": sent[-1] if sent else None,
                   "days_of_spending_in_cash": _ratio(balance * 7, recent.get(owner, 0), 1), "used_share": _ratio(useful, a[N.SCENARIO_GRANT.value] + outside + a[N.GOV_TRANSFER.value])}
            works = PublicWork.objects.filter(level=kind, territory=owner)
            row["works"] = dict(works.order_by().values_list("status").annotate(n=Count("pk")))
            row["works_budgeted_cents"] = int(works.aggregate(v=Sum("price_cents"))["v"] or 0)
            row["contracts"] = dict(Contract.objects.filter(type="government", party_b_kind=kind, party_b_id=owner).order_by().values_list("status").annotate(n=Count("pk"))) if kind != K.UNION.value else dict(Contract.objects.filter(type="government", party_b_kind=kind).order_by().values_list("status").annotate(n=Count("pk")))
            if kind == K.MUNICIPALITY.value:
                plans = BudgetPlan.objects.filter(city_id=owner)
                row["plans_confirmed"] = plans.filter(confirmed_at__isnull=False).count()
                row["planned_by_area"] = {k: int(v) for k, v in BudgetPlanLine.objects.filter(plan__city_id=owner, plan__confirmed_at__isnull=False).order_by().values_list("area").annotate(v=Sum("amount_cents"))}
            out.append(row)
    return out


BASKET_DAYS = 14
OCCUPATION = {"work_wage": "company_worker", "school_wage": "teacher", "soldier": "soldier", "mandate": "politician", "owner_payroll": "owner", "profit_distribution": "owner"}


def living(series: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Seção 10: a cesta do dia e quem consegue pagá-la, nas últimas duas semanas. Comida: o dia mais barato por ponto de Nutrição, já com subsídio. Moradia: aluguel mediano em vigor (a moradia inicial do jogo é
    de graça: sem aluguel, a parcela é None, e não zero). Estudo: o curso mais barato diluído em 90 dias. O que não existe à venda fica de fora e aparece como None.
    """
    from schools.params import COURSE_PRICE_CENTS
    from .indicators import food_day
    now = game_clock.now()
    since = competence_day_of(now) - BASKET_DAYS
    food = food_day()
    rents = [c.terms["amount_cents"] / {"daily": 1, "weekly": 7, "monthly": 30}[c.frequency] for c in Contract.objects.filter(type="rent", status__in=("active", "defaulted"), party_b_kind="player")]
    basket = {"food": food["day_cost_cents"], "food_product": food["product"], "housing": round(median(rents)) if rents else None, "study": round(min(COURSE_PRICE_CENTS.values()) / 90)}
    earned: Dict[str, Dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for who, reference, cents in _entries(to_account__kind=K.PLAYER.value, competence_day__gte=since, reference_kind__in=OCCUPATION).values_list("to_account__owner_id", "reference_kind").annotate(v=Sum("amount")):
        earned[OCCUPATION[reference]][who] += cents
    everyone: Dict[int, int] = defaultdict(int)
    for rows in earned.values():
        for who, cents in rows.items():
            everyone[who] += cents
    need = sum(v for k, v in basket.items() if k in ("food", "housing") and v is not None)

    def group(values: List[int], people: int) -> Dict[str, Any]:
        day = [v / BASKET_DAYS for v in values]
        mid = median(day) if day else None
        left = None if mid is None else mid - need
        return {"people": people, "income_per_day": None if mid is None else round(mid), "food_days_per_day": _ratio(mid, basket["food"], 2) if mid is not None and basket["food"] else None, "left_after_essentials": None if left is None else round(left),
                "covers_food_share": _ratio(sum(v >= (basket["food"] or 0) for v in day), len(day), 2) if day else None, "days_to_a_shop": round(1_500_000 / left) if left and left > 0 else None, "days_to_a_lot": round(50_000 / left) if left and left > 0 else None}
    population = Player.objects.count()
    out = {"basket_per_day": basket, "essentials_per_day": need, "by_occupation": {k: group(list(v.values()), len(v)) for k, v in sorted(earned.items())}, "all_earners": group(list(everyone.values()), len(everyone)), "without_any_pay": population - len(everyone)}
    points = [(s["day_wage"]["median"], (s.get("bread") or {}).get("paid_cents")) for s in series[1:]]
    out["real_wage_in_breads"] = [None if w is None or not p else round(w / p, 2) for w, p in points]
    return out


def politics() -> Dict[str, Any]:
    """
    R-09: quanto tempo o país ficou sem Presidente e quantas leis pararam por isso. Aprovada pela Câmara e sem Presidente, a lei espera a posse de um, sem prazo; e a mesma lei não pode ser proposta de novo
    enquanto espera (07 §07.17). Se ninguém cumpre os requisitos, espera para sempre.
    """
    from legislation.models import Proposal, VoteRecord
    from politics.models import Election, Vote
    now = game_clock.now()
    terms = sorted((m.started_at, m.ended_at or now) for m in Mandate.objects.filter(office="president"))
    vacant = 0
    for (_, end), (start, _) in zip(terms, terms[1:]):
        vacant += max(0, start - end)
    if terms and not Mandate.objects.filter(office="president", ended_at__isnull=True).exists():
        vacant += now - terms[-1][1]
    stuck = Proposal.objects.filter(status="sanction", deadline_at__isnull=True)
    return {"presidents": Mandate.objects.filter(office="president").values("holder_id").distinct().count(), "days_without_president": round(vacant / DAY, 1), "laws_waiting_for_a_president": stuck.count(),
            "longest_wait_days": max((round((now - p.created_at) / DAY, 1) for p in stuck), default=None), "proposals": dict(Proposal.objects.order_by().values_list("status").annotate(n=Count("pk"))),
            "elections": dict(Election.objects.order_by().values_list("status").annotate(n=Count("pk"))), "votes": Vote.objects.count(), "votes_in_the_chamber": VoteRecord.objects.count(),
            "mandates_by_kind": dict(Mandate.objects.order_by().values_list("kind").annotate(n=Count("pk")))}


# --- 5 a cadeia do pão -------------------------------------------------------------------------------------------------------------------------------------

def _trade(product: str, seller_types, since: int, until: int):
    ids = list(Company.objects.filter(type__in=seller_types).values_list("pk", flat=True))
    return MarketTransaction.objects.filter(product__key=product, seller_kind="company", seller_id__in=ids, competence_day__gte=since, competence_day__lt=until)


def _stages(product: str) -> List[Dict[str, Any]]:
    """Do balcão à terra, pelas receitas do catálogo: (produto, quem vende, quantas unidades entram em UMA unidade final)."""
    out, key, per = [{"stage": "retail", "product": product, "types": ("retail",), "input": product, "per_final": 1.0}], product, 1.0
    while True:
        recipe = catalog.recipe_of(key)
        if recipe is None:
            out.append({"stage": "farm", "product": key, "types": ("matrix",), "input": None, "per_final": per})
            return out
        if len(recipe.inputs) != 1:
            raise ValueError(f"{key}: a decomposição linear só vale para receitas de um insumo")
        out.append({"stage": f"industry_{key}", "product": key, "types": ("industrial",), "input": recipe.inputs[0].key, "per_final": per})
        per *= float(recipe.inputs[0].quantity / recipe.yield_quantity)
        key = recipe.inputs[0].key


def chain(product: str, since: int, until: int) -> List[Dict[str, Any]]:
    """
    Cada etapa entre os dias `since` (inclusive) e `until` (exclusive). O preço de uma unidade se abre em imposto + salários + salário do Dono + material + sobra, tudo por unidade VENDIDA pela etapa.
    Quem vende mais de um produto tem os salários divididos pela receita de cada um (a mesma pessoa atende todos).
    """
    out = []
    for s in _stages(product):
        rows = _trade(s["product"], s["types"], since, until)
        units, cents = (rows.aggregate(u=Sum("quantity"), c=Sum("total_cents"))[k] or 0 for k in ("u", "c"))
        sellers = {k: (int(u), int(c)) for k, u, c in rows.order_by().values_list("seller_id").annotate(u=Sum("quantity"), c=Sum("total_cents"))}
        everything = {k: int(c) for k, c in MarketTransaction.objects.filter(seller_kind="company", seller_id__in=sellers, competence_day__gte=since, competence_day__lt=until).order_by().values_list("seller_id").annotate(c=Sum("total_cents"))}
        pay: Dict[str, float] = defaultdict(float)
        for owner, nature, reference, v in _entries(from_account__kind=K.COMPANY.value, from_account__owner_id__in=sellers, competence_day__gte=since, competence_day__lt=until, nature__in=(N.WAGE.value, N.TAX_INCOME.value, N.OWNER_SALARY.value, N.TAX_SALES.value)).values_list("from_account__owner_id", "nature", "reference_kind").annotate(v=Sum("amount")):
            share = sellers[owner][1] / everything[owner] if everything.get(owner) else 0
            name = "tax" if nature == N.TAX_SALES.value else "owner_salary" if reference == "owner_payroll" else "wages" if reference == "work_wage" else None
            if name:
                pay[name] += v * share
        material = 0.0
        if s["input"] is not None:
            bought = MarketTransaction.objects.filter(product__key=s["input"], buyer_kind="company", buyer_id__in=Company.objects.filter(type__in=s["types"]).values("pk"), competence_day__gte=since, competence_day__lt=until).aggregate(u=Sum("quantity"), c=Sum("total_cents"))
            recipe = catalog.recipe_of(s["product"]) if s["stage"] != "retail" else None
            per = float(recipe.inputs[0].quantity / recipe.yield_quantity) if recipe else 1.0
            material = None if not bought["u"] else float(bought["c"]) / bought["u"] * per
        price = _ratio(cents, units, 2)
        row = {"stage": s["stage"], "product": s["product"], "per_final": s["per_final"], "units_sold": int(units), "price": price, "companies": len(sellers), "hhi": round(sum((c / cents) ** 2 for _, c in sellers.values()), 4) if cents else None,
               **{k: _ratio(pay[k], units, 2) for k in ("tax", "wages", "owner_salary")}, "material": None if material is None else round(material, 2)}
        row["margin"] = None if price is None or row["material"] is None else round(price - row["material"] - row["tax"] - row["wages"] - row["owner_salary"], 2)
        row["minimum_price"] = None if row["margin"] is None else round(price - row["margin"], 2)
        row["margin_share"] = _ratio(row["margin"], price) if price and row["margin"] is not None else None
        moves = StockMovement.objects.filter(product__key=s["product"], operation="production", company__type__in=s["types"], at__gte=_instant(since), at__lt=_instant(until))
        row["units_made"] = int(moves.aggregate(v=Sum("delta"))["v"] or 0)
        row["units_per_work"] = _ratio(row["units_made"], moves.count(), 2)
        row["stock_now"] = int(StockItem.objects.filter(product__key=s["product"], company__type__in=s["types"], company__status=CompanyStatus.OPERATING.value).aggregate(v=Sum("quantity"))["v"] or 0)
        row["offered_now"] = [int(x) if x is not None else None for x in (Offer.objects.filter(status="open", product__key=s["product"], company__type__in=s["types"]).aggregate(q=Sum("remaining"), p=Min("unit_price_cents"))[k] for k in ("q", "p"))]
        ref = ReferencePrice.objects.filter(product__key=s["product"], day__lt=until).order_by("-day").first()
        row["reference"] = float(ref.price_cents) if ref is not None else None
        row["base"] = None if s["product"] is None else float(pricing.base_cents(Product.objects.get(key=s["product"])) or 0) or None
        out.append(row)
    return out


def decomposition(rows: List[Dict[str, Any]]) -> Dict[str, Optional[float]]:
    """
    Quanto de UMA unidade final vai para cada parcela, somando as etapas na proporção das receitas. A diferença entre o que uma etapa recebe e o que a seguinte pagou no mesmo período (estoque comprado
    antes) fica em `timing`, à vista.
    """
    if any(r["price"] is None or r["material"] is None for r in rows):
        return {"final_price": rows[0]["price"], "complete": False}
    part = lambda k: round(sum(r[k] * r["per_final"] for r in rows), 2)                                                                   # noqa: E731
    out = {"final_price": rows[0]["price"], "complete": True, "tax": part("tax"), "wages": part("wages"), "owner_salary": part("owner_salary"), "margin": part("margin"),
           "margin_by_stage": {r["stage"]: round(r["margin"] * r["per_final"], 2) for r in rows}}
    out["timing"] = round(out["final_price"] - out["tax"] - out["wages"] - out["owner_salary"] - out["margin"], 2)
    return out


def bread(first_day: int, last_day: int, step: int = 7) -> List[Dict[str, Any]]:
    out = []
    for day in range(first_day, last_day, step):
        rows = chain("bread", day, min(day + step, last_day))
        out.append({"from_day": day - first_day + 1, "to_day": min(day + step, last_day) - first_day, "stages": rows, "final": decomposition(rows)})
    return out


# --- trabalho ----------------------------------------------------------------------------------------------------------------------------------------------------

def labour(first_day: int, last_day: int, step: int = 7) -> List[Dict[str, Any]]:
    """
    Quanto trabalho o mundo pede e quanto ele paga, por semana. `units_per_work` é a produtividade medida (unidades feitas ou, na loja, vendidas, por Trabalhar); `wages_to_food` é a folha das empresas
    dividida pelo que as pessoas gastaram nas lojas: perto de 1, quem trabalha consegue comprar o que se produz; perto de 0, o dinheiro da comida fica com os Donos.
    """
    out, people = [], Player.objects.count()
    for day in range(first_day, last_day, step):
        until, sectors_ = min(day + step, last_day), {}
        pay = WorkWage.objects.filter(at__gte=_instant(day), at__lt=_instant(until)).order_by()
        works = {t: (n, int(c or 0)) for t, n, c in pay.values_list("company__type").annotate(n=Count("pk"), c=Sum("due"))}
        made = dict(StockMovement.objects.filter(operation="production", at__gte=_instant(day), at__lt=_instant(until)).order_by().values_list("company__type").annotate(n=Sum("delta")))
        trades = MarketTransaction.objects.filter(competence_day__gte=day, competence_day__lt=until).order_by()
        shops = trades.filter(buyer_kind="player").aggregate(n=Sum("quantity"), c=Sum("total_cents"))
        for kind, (n, cents) in sorted(works.items()):
            units = int(shops["n"] or 0) if kind == CompanyType.RETAIL.value else made.get(kind)
            sectors_[kind] = {"works": n, "wages_cents": cents, "units": units, "units_per_work": None if units is None else _ratio(units, n, 2)}
        by_person = sorted(pay.values_list("player").annotate(c=Sum("due")).values_list("c", flat=True), reverse=True)
        total, days = sum(c for _, c in works.values()), until - day
        out.append({"from_day": day - first_day + 1, "to_day": until - first_day, "sectors": sectors_, "works": sum(n for n, _ in works.values()), "works_per_person_day": _ratio(sum(n for n, _ in works.values()), people * days, 3),
                    "paid_people": len(by_person), "top3_share": _ratio(sum(by_person[:3]), total), "wages_cents": total, "wages_per_person_day_cents": _ratio(total, people * days, 0), "food_spending_cents": int(shops["c"] or 0), "wages_to_food": _ratio(total, shops["c"])})
    return out


# --- tudo ------------------------------------------------------------------------------------------------------------------------------------------------------

def full(series: List[Dict[str, Any]]) -> Dict[str, Any]:
    """O diagnóstico inteiro do mundo agora. `series` são as fotos do ensaio (com `_wealth`, quando houver)."""
    firms = companies()
    people = players(firms)
    everyone = max((len(s.get("_wealth") or {}) for s in series), default=0)
    first = next((s["_wealth"] for s in series if s.get("_wealth") and len(s["_wealth"]) == everyone), None)
    start = competence_day_of(series[0]["at"])
    return {"reconciliation": circulation.reconcile(series), "money_by_sector": circulation.by_sector(circulation.flows()), "money_by_purpose": circulation.by_purpose(circulation.flows()), "companies": firms, "sectors": sectors(firms), "players": people, "roles": roles(people), "cohorts": cohorts(people, series[0]["at"]),
            "concentration": concentration(people), "mobility": mobility(first, series[-1].get("_wealth"), people), "governments": governments(), "politics": politics(), "living": living(series), "bread": bread(start, competence_day_of(game_clock.now()) + 1),
            "labour": labour(start, competence_day_of(game_clock.now()) + 1), "bankruptcies": Bankruptcy.objects.count()}
