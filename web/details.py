"""
Páginas de detalhe (SITEMAP): empresa, produto, governo, contrato, jogador, falências, extrato e busca. Só leitura, dos mesmos serviços do jogo.

Público × privado: estoque, caixa, custos, contratos e extrato de uma empresa só o Dono vê; contrato privado só as partes veem; contrato com governo é público (09 §33); de um jogador só
aparece o que já é público (cargos, empresas, diplomas). Transações individuais de terceiros não são públicas (17: adiado).
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from django.db.models import Q, Sum
from django.urls import reverse

from budget import fiscal, record
from budget.constants import Level
from budget.govs import account_of, gov_of
from budget.models import GovernmentDecision
from catalog import services as catalog
from catalog.models import Product
from companies import capacity, construction, finance, params as company_params, production, profit, stock
from companies.constants import PositionStatus
from companies.models import Company, CompanyUpgrade, Position, ProfitDistribution, StockItem, StockMovement
from companies.services import company_account, owner_of
from contracts.constants import PartyKind
from contracts.models import Contract
from core import clock as game_clock
from core.timeline import describe, local_dt
from geography.models import City, State
from insolvency.models import Bankruptcy, LiquidationLot
from ledger import services as ledger
from ledger.models import Account, Entry, Obligation
from ledger.money import competence_day_of
from market import pricing, stats, subsidy
from messaging import services as messaging
from market.models import Offer
from market.rollup import day_bounds
from military import operations
from military.models import Operation
from players.models import Player
from politics.models import Mandate
from procurement import services as procurement
from schools import staff as school_staff, university
from schools.models import School

from core import charts
from .fields import party_name, player_name, reais
from .explain import explained, money as show_money, number
from .texts import AREAS, CARGOS, COMPANY_TYPES, CONTRACT_TYPES, NATURES, OFFICES, OPERATION_KINDS, OPERATION_STATUS, STATUS

PAGE, DAYS = 50, 30
Page = Dict[str, Any]


def day_label(day: int) -> str:
    return f"{local_dt(day_bounds(day)[0]):%d/%m}"


def _link(text: str, name: str, *args) -> Dict[str, str]:
    return {"text": text, "url": reverse(f"web:{name}", args=args)}


def company_link(pk: int) -> Dict[str, str]:
    return _link(party_name("company", pk), "company", pk)


def _party_link(kind: str, pk: int) -> Dict[str, str]:
    if kind == "company":
        return company_link(pk)
    if kind == "government":
        level, territory = gov_of(pk)
        return _link(party_name(kind, pk), "government", level.value, territory)
    return _link(player_name(pk), "player", pk)


# --- extrato ----------------------------------------------------------------------------------------------------------------------------------

def statement(account_id: int, page: int) -> Dict[str, Any]:
    rows = Entry.objects.select_related("from_account", "to_account").filter(Q(from_account_id=account_id) | Q(to_account_id=account_id)).order_by("-seq")
    chunk = list(rows[(page - 1) * PAGE:page * PAGE + 1])
    out = []
    for e in chunk[:PAGE]:
        leaving = e.from_account_id == account_id
        other = e.to_account if leaving else e.from_account
        out.append({"quando": describe(e.at), "o quê": NATURES.get(e.nature, e.nature.replace("_", " ")), "com": account_name(other), "valor": ("− " if leaving else "+ ") + reais(e.amount)})
    return {"rows": out, "page": page, "next": page + 1 if len(chunk) > PAGE else None, "previous": page - 1 if page > 1 else None}


def account_name(a: Account) -> str:
    if a.kind in ("player", "company"):
        return party_name(a.kind, a.owner_id)
    if a.kind in ("union", "state", "municipality"):
        return party_name("government", a.pk)
    return {"militia_bank": "Banco de milícia", "system_sink": "Sumidouro do sistema"}.get(a.kind, a.kind.replace("_", " "))


def my_statement(p: int, page: int) -> Page:
    account = ledger.player_account(p)
    return {"title": "Meu extrato", "subtitle": f"Saldo disponível: {reais(ledger.available_of(account.pk))}", "blocks": {"Dívidas em aberto": _debts(account.pk)}, "charts": [_cash_chart(account.pk)],
            "statement": statement(account.pk, page), "links": []}


def _debts(account_id: int) -> List[Dict[str, Any]]:
    rows = Obligation.objects.select_related("creditor").filter(debtor_id=account_id, status="open").order_by("created_at")[:50]
    return [{"a quem": account_name(o.creditor), "o quê": NATURES.get(o.nature, o.nature.replace("_", " ")), "falta pagar": reais(o.amount_due - o.amount_paid), "desde": describe(o.created_at)} for o in rows]


def _cash_chart(account_id: int) -> Dict[str, Any]:
    """Entradas menos saídas acumuladas = saldo no fim de cada dia."""
    today = competence_day_of(game_clock.now())
    moved: Dict[int, int] = defaultdict(int)
    for sign, side in ((1, "to_account_id"), (-1, "from_account_id")):
        for r in Entry.objects.filter(**{side: account_id}, at__gte=day_bounds(today - DAYS + 1)[0]).values_list("at", "amount"):
            moved[competence_day_of(r[0])] += sign * r[1]
    balance, points = ledger.balance_of(account_id), []
    for day in range(today, today - DAYS, -1):
        points.append((day_label(day), balance / 100))
        balance -= moved[day]
    return charts.chart("Saldo no fim do dia, 30 dias", charts.line, points[::-1], lambda v: reais(int(round(v * 100))))


# --- empresa -----------------------------------------------------------------------------------------------------------------------------------

def company(p: int, pk: int, page: int) -> Optional[Page]:
    c = Company.objects.filter(pk=pk).first()
    if c is None:
        return None
    owner, line_, now = owner_of(pk), production.line_of(pk), game_clock.now()
    failed = Bankruptcy.objects.filter(company_id=pk).first()
    blocks: Dict[str, Any] = {
        "Visão geral": {"tipo": COMPANY_TYPES.get(c.type, c.type), "estrelas": "★" * c.stars, "situação": STATUS.get(c.status, c.status), "Dono": player_name(owner) if owner else "—",
                        "produto atual": line_.product.name if line_ is not None and line_.product_id else "—", "fundada em": describe(c.founded_at)},
        "Vagas abertas": [{"cargo": CARGOS[v.kind], "salário por Trabalhar": reais(v.salary)} for v in Position.objects.filter(company=c, status=PositionStatus.OPEN.value).order_by("pk")[:50]],
        "Ofertas no Mercado": [{"produto": o.product.name, "restam": o.remaining, "preço": reais(o.unit_price_cents)} for o in Offer.objects.select_related("product").filter(company=c, status="open").order_by("pk")[:50]],
        "Melhorias": [{"estrela": u.stars, "custo": reais(u.cost), "quando": describe(u.at)} for u in CompanyUpgrade.objects.filter(company_id=pk).order_by("stars")]}
    if failed is not None:
        blocks["Falência"] = _bankruptcy(failed)
    out: Page = {"title": c.name, "subtitle": "", "blocks": blocks, "charts": [], "links": [_party_link("player", owner)] if owner else []}
    if owner != p:
        return out
    account = company_account(pk)
    state = finance.state_of(pk)
    blocks.update({
        "Finanças (só você vê)": {"caixa disponível": reais(ledger.available_of(account.pk)), "situação financeira": FINANCE[state.value], "lucros distribuídos": reais(ProfitDistribution.objects.filter(company_id=pk).aggregate(
            s=Sum("gross"))["s"] or 0)},
        "Dívidas (só você vê)": _debts(account.pk),
        "Estoque (só você vê)": _stock(pk),
        "Funcionários (só você vê)": [{"cargo": CARGOS[v.kind], "quem": player_name(v.holder_id), "salário por Trabalhar": reais(v.salary)} for v in Position.objects.filter(company=c, status=PositionStatus.FILLED.value).order_by("pk")]})
    blocks["As contas da empresa (só você vê)"] = _accounts_of(c, now)
    out["charts"] = [_cash_chart(account.pk), _production_chart(pk, now)]
    out["statement"] = statement(account.pk, page)
    out["links"] += [_link(f"Contrato #{n}", "contract", n) for n in Contract.objects.filter(Q(party_a_kind="company", party_a_id=pk) | Q(party_b_kind="company", party_b_id=pk)).order_by("-pk").values_list("pk", flat=True)[:10]]
    return out


FINANCE = {"regular": "em dia", "default": "inadimplente", "insolvent": "insolvente", "recovery": "em recuperação", "bankruptcy_due": "à beira da falência"}


def _stock(pk: int) -> List[Dict[str, Any]]:
    return [{"produto": i.product.name, "quantidade": i.quantity} for i in StockItem.objects.select_related("product").filter(company_id=pk, quantity__gt=0).order_by("product__name")]


def _accounts_of(c: Company, now: int) -> Dict[str, Any]:
    """Como a empresa chega a cada número (20): as mesmas contas que o jogo usa para decidir."""
    last = StockMovement.objects.filter(company_id=c.pk, operation="production", explained__has_key="per_work").order_by("-pk").first()
    return {"Lucro que você pode distribuir": explained(profit.distributable(c.pk, now), show_money), "Folha de um dia, no máximo": explained(finance.potential_payroll(c.pk, at=now), show_money),
            **_building(c.pk),
            "Eficiência administrativa": explained(capacity.efficiency_of(c.pk, now)), "Estoque": f"{_units(stock.used_of(c.pk))} de {_units(float(stock.capacity_of(c.stars).value))} unidades",
            "Último trabalho de produção": "Nenhum" if last is None else {"quando": describe(last.at), "saíram": f"{last.delta} un.", "unidades por Trabalhar": explained(last.explained["per_work"]),
                                                                       "limitado por": [LIMITS.get(x, x) for x in last.explained["limited_by"]] or "nada"}}


def _building(pk: int) -> Dict[str, Any]:
    """A obra em andamento da Construtora e o que ainda falta comprar para ela (10b)."""
    active = construction.status_of(pk)["active"]
    if active is None:
        return {}
    return {"Obra em andamento": {"obra": company_params.CONSTRUCTION_PROJECTS[active["project"]].name, "pronta": f"{float(active['progress']):.1f}%".replace(".", ","),
                                  "materiais": [{"produto": catalog.get_product(k).name, "a obra inteira usa": m["total"], "já usados": m["used"], "em estoque": m["stock"], "falta comprar": m["missing"]}
                                                for k, m in active["materials"].items()] or "não usa materiais"}}


LIMITS = {"MISSING_INPUTS": "falta de insumo", "STOCK_FULL": "estoque cheio"}


def _production_chart(pk: int, now: int) -> Dict[str, Any]:
    today, made = competence_day_of(now), defaultdict(int)
    for at, delta in StockMovement.objects.filter(company_id=pk, operation="production", at__gte=day_bounds(today - DAYS + 1)[0]).values_list("at", "delta"):
        made[competence_day_of(at)] += delta
    return charts.chart("Unidades produzidas por dia, 30 dias", charts.bars, [(day_label(d), float(made[d])) for d in range(today - DAYS + 1, today + 1)] if made else [], _units)


def _units(v: float) -> str:
    return f"{v:,.0f}".replace(",", ".") if v == int(v) else f"{v:.1f}".replace(".", ",")


def _bankruptcy(b: Bankruptcy) -> Dict[str, Any]:
    lots = LiquidationLot.objects.filter(bankruptcy=b)
    return {"decretada em": describe(b.decreed_at), "Dono na data": player_name(b.owner_id), "lotes em liquidação": lots.filter(status="open").count(), "lotes encerrados": lots.exclude(status="open").count(), "dívidas": reais(b.debts_at_decree), "credores deixaram de receber": reais(b.losses)}


def bankruptcies() -> Page:
    rows = list(Bankruptcy.objects.select_related("company").order_by("-decreed_at")[:100])
    today, per_day = competence_day_of(game_clock.now()), defaultdict(int)
    for b in rows:
        per_day[competence_day_of(b.decreed_at)] += 1
    return {"title": "Falências", "subtitle": "Quem não paga por 30 dias seguidos quebra: os bens vão a leilão e o dinheiro paga os credores em ordem.",
            "blocks": {"Falências decretadas": [{"empresa": b.company.name, "tipo": COMPANY_TYPES.get(b.company.type, b.company.type), **_bankruptcy(b)} for b in rows]},
            "charts": [charts.chart("Falências por dia, 30 dias", charts.bars, [(day_label(d), float(per_day[d])) for d in range(today - DAYS + 1, today + 1)] if rows else [], _units)],
            "links": [company_link(b.company_id) for b in rows[:30]]}


# --- produto -------------------------------------------------------------------------------------------------------------------------------------

MARGIN_FROM = {"product": "lei deste produto", "category": "lei da categoria"}


def _reference(price: Dict[str, Any]) -> Dict[str, Any]:
    lim, last, money = price["limits"], price["last"], lambda v: reais(int(float(v)))
    out = {"referência hoje": money(lim.reference), "menor preço permitido": explained(lim.lower, money), "maior preço permitido": explained(lim.upper, money), "margens definidas por": MARGIN_FROM[lim.margin_from],
           "tendência em 7 dias": "sem histórico" if price["trend_percent"] is None else f"{float(price['trend_percent']):+.1f}%".replace(".", ",")}
    if last is not None:
        out["por que está neste valor"] = explained(last.explained, money)
        out["vendas que contaram"] = f"{_units(last.units)} unidades, {last.buyers} compradores, {last.sellers} vendedores (7 dias)"
        out["fora da conta"] = f"{_units(last.excluded_related)} unidades entre empresas do mesmo dono, {_units(last.excluded_circular)} em negócios circulares"
        out["estoque nas empresas"], out["encomendado"] = _units(last.stock), _units(last.ordered)
    return out


def _school_budget(school_id: int) -> Dict[str, Any]:
    v = school_staff.budget_view(school_id)
    return {"orçamento de 30 dias": "não definido" if v["amount_cents"] is None else reais(v["amount_cents"]), "gasto no ciclo": reais(v["spent_cents"])}


def product(key: str) -> Optional[Page]:
    item, now = catalog.get_product(key), game_clock.now()
    if item is None:
        return None
    s, series, recipe = stats.product_stats(key, now), stats.charts(key, now, DAYS), catalog.recipe_of(key)
    cents = lambda i: reais(int(i.value)) if i.value is not None else "sem vendas"
    count = lambda i: _units(float(i.value)) if i.value is not None else "sem dados"
    makers = Company.objects.filter(status="operating", line__product__key=key).order_by("name")[:30]
    trend = s["trend"].value
    price = pricing.view(item, DAYS, now)
    return {"title": item.name, "subtitle": "Sem preço-base" if item.base_price is None else f"Preço-base {reais(int(item.base_price * 100))}", "blocks": {
        **({} if price is None else {"Preço de referência": _reference(price)}),
        **({} if not (share := subsidy.percent_of(item)) else {"Subsídio": f"A União paga {float(share):g}% do preço de cada unidade comprada no Varejo, até o preço de referência e enquanto tiver caixa livre"}),
        "Mercado, últimas 24 horas": {"preço médio": cents(s["avg_price"]), "menor": cents(s["min_price"]), "maior": cents(s["max_price"]), "à venda agora": count(s["available_stock"]),
                                      "produção": count(s["production"]), "consumo": count(s["consumption"]), "tendência": "sem dados" if trend is None else f"{float(trend):+.1f}%".replace(".", ",")},
        "Receita": [{"insumo": catalog.get_product(i.key).name, "quantidade": _units(float(i.quantity))} for i in recipe.inputs] if recipe is not None else "Não é produzido por receita",
        "Serve para fazer": [catalog.get_product(k).name for k in catalog.consumers_of(key)]},
        "charts": [*([] if price is None or not price["history"] else [charts.chart("Preço de referência por dia", charts.line, [(day_label(d), float(c) / 100) for d, c in price["history"]],
                                                                                    lambda v: reais(int(round(v * 100))))]),
                   charts.chart("Preço médio de venda por dia", charts.line, [(day_label(r["day"]), None if r["avg_price_cents"] is None else r["avg_price_cents"] / 100) for r in series["price"]],
                                lambda v: reais(int(round(v * 100))), "Dia sem venda fica em branco."),
                   *[charts.chart(title, charts.bars, [(day_label(r["day"]), None if r[k] is None else float(r[k])) for r in series["supply_demand"]], _units)
                     for title, k in (("Oferta no fim do dia", "available_stock"), ("Produção por dia", "production"), ("Consumo por dia", "consumption"))]],
        "links": [company_link(c.pk) for c in makers]}


# --- governo ----------------------------------------------------------------------------------------------------------------------------------------



def government(level_name: str, territory: int) -> Optional[Page]:
    try:
        level = Level(level_name)
    except ValueError:
        return None
    place = {Level.UNION: None, Level.STATE: State, Level.MUNICIPALITY: City}[level]
    if (place is None) != (territory == 0) or (place is not None and not place.objects.filter(pk=territory).exists()):
        return None
    account, today = account_of(level, territory), competence_day_of(game_clock.now())
    f = fiscal.flows(account.pk, today - DAYS + 1, today)
    office = {Level.UNION: "president", Level.STATE: "governor", Level.MUNICIPALITY: "mayor"}[level]
    mandates = Mandate.objects.filter(office=office, **({} if level is Level.UNION else {"territory": territory})).order_by("-started_at")[:20]
    contracts = Contract.objects.filter(party_b_kind="government", party_b_id=account.pk).order_by("-pk")[:20]
    per_day = {d: fiscal.flows(account.pk, d, d) for d in range(today - 13, today + 1)}
    money = lambda v: reais(int(round(v * 100)))
    return {"title": party_name("government", account.pk), "subtitle": f"Caixa: {reais(ledger.balance_of(account.pk))}, dos quais {reais(ledger.reserved_of(account.pk))} já comprometidos", "blocks": {
        "Receitas em 30 dias": {NATURES.get(k, k.replace("_", " ")): reais(v) for k, v in f.revenue_by_nature.items()} or "Nenhuma", "Gastos por área em 30 dias": {AREAS.get(k, k): reais(v) for k, v in f.expense_by_category.items()} or "Nenhum",
        "Dívidas em aberto": _debts(account.pk),
        "Quem governou": [{"quem": player_name(m.holder_id), "cargo": OFFICES[m.office], "desde": describe(m.started_at), "até": describe(m.ended_at) if m.ended_at else "hoje"} for m in mandates],
        "Histórico fiscal por mandato": [_fiscal_record(r, who=True) for r in record.of_government(level, territory)] or "Nenhum mandato",
        "Decisões": [{"quando": describe(d.at), "decisão": DECISIONS.get(d.kind, d.kind.replace("_", " ")), "por": player_name(d.actor_id)} for d in
                     GovernmentDecision.objects.filter(level=level.value, territory_id=territory).order_by("-at")[:20]],
        "Contratos públicos": [{"nº": c.pk, "fornecedor": party_name(c.party_a_kind, c.party_a_id), "produto": catalog.get_product(c.terms["product"]).name, "quantidade": c.terms["quantity"],
                                "preço": reais(c.terms["unit_price_cents"]), "situação": STATUS.get(c.status, c.status)} for c in contracts],
        "Estoque público": [{"produto": h["product"], "quantidade": h["quantity"]} for h in procurement.holdings() if (h["level"], h["territory"]) == (level.value, territory)],
        **({"Escolas": [{"escola": s.name, "bairro": s.neighborhood.name, "estrelas": s.stars, "materiais": s.materials, **_school_budget(s.pk)}
                        for s in School.objects.select_related("neighborhood").filter(kind="public", neighborhood__city_id=territory).order_by("name")]} if level is Level.MUNICIPALITY else {})},
        "charts": [charts.chart("Receita por dia, 14 dias", charts.bars, [(day_label(d), x.revenue / 100) for d, x in per_day.items()], money), charts.chart("Gasto por dia, 14 dias", charts.bars,
                                                                                                                                                              [(day_label(d), x.expense / 100) for d, x in per_day.items()], money)],
        "links": [_link(f"Contrato #{c.pk}", "contract", c.pk) for c in contracts]}


def _fiscal_record(r: Dict[str, Any], who: bool = False) -> Dict[str, Any]:
    """6.3: o que cada um contratou, herdou e deixou; administrar uma dívida e ter contratado a dívida são linhas diferentes."""
    crisis = [f"desde {describe(d['since'])}: {reais(d['owed_cents'])} em atraso, {reais(d['own_cents'])} em títulos que ele mesmo emitiu" for d in r["defaults"]]
    return {**({"quem": player_name(r["holder"])} if who else {"governo": party_name("government", account_of(Level(r["level"]), r["territory"]).pk)}), "desde": describe(r["since"]), "até": describe(r["until"]) if r["until"] else "hoje",
            "arrecadou": reais(r["revenue_cents"]), "gastou": reais(r["expense_cents"]), "contratou em títulos": reais(r["contracted_cents"]), "dívida que herdou": reais(r["inherited_cents"]),
            "dívida que deixou" if r["until"] else "dívida hoje": reais(r["left_cents"]), "inadimplências que administrou": crisis or "nenhuma",
            **({"inadimplências posteriores com títulos dele": [f"desde {describe(d['since'])}: {reais(d['own_cents'])}" for d in r["defaults_after"]]} if r["defaults_after"] else {})}


DECISIONS = {"transfer": "Repasse", "plan_confirmed": "Plano orçamentário confirmado", "bond_issued": "Título emitido"}


# --- contrato ----------------------------------------------------------------------------------------------------------------------------------------------

EVENTS = {"created": "Proposta", "accepted": "Aceite", "declined": "Recusa", "withdrawn": "Retirada", "activated": "Entrou em vigor", "disbursed": "Dinheiro entregue", "executed": "Cumprido", "failed": "Não cumprido",
          "default_entered": "Inadimplência", "default_cured": "Regularizado", "obligation_settled": "Dívida quitada", "penalty_applied": "Multa", "break_requested": "Pedido de quebra",
          "remaining_cancelled": "Restante cancelado", "closed": "Concluído", "broken": "Quebrado", "party_changed": "Troca de parte"}


def may_see_contract(p: int, c: Contract) -> bool:
    parties = ((c.party_a_kind, c.party_a_id), (c.party_b_kind, c.party_b_id))
    return any(kind == PartyKind.GOVERNMENT.value or (kind == "player" and pk == p) or (kind == "company" and owner_of(pk) == p) for kind, pk in parties)


def contract_terms(c: Contract) -> Dict[str, Any]:
    t: Dict[str, Any] = {"product": lambda v: ("produto", catalog.get_product(v).name), "quantity": lambda v: ("quantidade por entrega", v), "unit_price_cents": lambda v: ("preço por unidade", reais(v)),
         "principal_cents": lambda v: ("valor emprestado", reais(v)), "interest_rate": lambda v: ("juros totais", f"{float(v) * 100:.1f}%".replace(".", ",")), "installments": lambda v: ("parcelas", v),
         "interest_total_cents": lambda v: ("juros em reais", reais(v)), "amount_cents": lambda v: ("aluguel", reais(v)), "term_days": lambda v: ("prazo em dias", v)}
    return dict(t[k](v) for k, v in c.terms.items() if k in t)


def contract(p: int, pk: int) -> Optional[Page]:
    """None também para quem não pode ver: a página não confirma que o contrato existe."""
    c = Contract.objects.filter(pk=pk).first()
    if c is None or not may_see_contract(p, c):
        return None
    return {"title": f"Contrato #{c.pk}", "subtitle": f"{CONTRACT_TYPES.get(c.type, c.type)}, {STATUS.get(c.status, c.status)}", "blocks": {
        "Partes": {"de um lado": party_name(c.party_a_kind, c.party_a_id), "do outro": party_name(c.party_b_kind, c.party_b_id)},
        "Condições": {**contract_terms(c), "vezes": c.occurrences, "multa": reais(c.penalty_cents), "falhas seguidas que quebram o contrato": c.max_failures or "não definido"},
        "Execução": {"cumpridas": c.next_sequence - c.failures, "não cumpridas": c.failures, "faltam": c.occurrences - c.next_sequence},
        "Histórico": [{"quando": describe(e.at), "o quê": EVENTS.get(e.kind, e.kind)} for e in c.events.order_by("seq")[:200]]}, "charts": [],
        "links": [_party_link(c.party_a_kind, c.party_a_id), _party_link(c.party_b_kind, c.party_b_id)]}


# --- jogador e busca -------------------------------------------------------------------------------------------------------------------------------------------------

def conversation(p: int, other: int, before: Optional[int]) -> Optional[Page]:
    """A conversa de `p` com outro jogador; abrir marca como lida. Só entra quem é uma das duas pessoas, porque a consulta parte de quem está logado."""
    if other == p or not Player.objects.filter(pk=other).exists():
        return None
    rows = messaging.history(p, other, before=before)
    messaging.mark_read(p, other)
    return {"title": f"Conversa com {player_name(other)}", "subtitle": "Só vocês dois leem esta conversa. Uma denúncia leva à administração a mensagem denunciada e as anteriores.", "blocks": {}, "charts": [],
            "messages": [{"mine": m.sender_id == p, "who": "Você" if m.sender_id == p else player_name(other), "when": describe(m.at), "text": m.text, "id": m.pk, "context": f"sobre o contrato #{m.contract_id}" if m.contract_id else ""} for m in rows],
            "older": rows[0].pk if rows and messaging.history(p, other, before=rows[0].pk, limit=1) else None, "links": [_link("Ver o jogador", "player", other), _link("Responder, bloquear ou denunciar", "section", "mensagens")]}


def player(pk: int) -> Optional[Page]:
    if not Player.objects.filter(pk=pk).exists():
        return None
    owned = Company.objects.filter(positions__holder_id=pk, positions__kind="owner").exclude(status="archived").order_by("name")
    return {"title": player_name(pk), "subtitle": "", "blocks": {
        "Cargos políticos": [{"cargo": OFFICES[m.office], "desde": describe(m.started_at), "até": describe(m.ended_at) if m.ended_at else "hoje"} for m in Mandate.objects.filter(holder_id=pk).order_by("-started_at")[:20]],
        **({"Histórico fiscal": fiscal_rows} if (fiscal_rows := [_fiscal_record(r) for r in record.of_player(pk)]) else {}),
        "Diplomas": [university.COURSES[k].name for k in sorted(university.diplomas_of(pk))],
        "Empresas": [{"empresa": c.name, "tipo": COMPANY_TYPES.get(c.type, c.type), "estrelas": c.stars} for c in owned]}, "charts": [], "links": [company_link(c.pk) for c in owned]}


def operation(p: int, pk: int) -> Optional[Page]:
    """A ação dia a dia, com a conta de cada confronto (19.44; 20)."""
    op = Operation.objects.select_related("militia", "city", "retention").filter(pk=pk).first()
    if op is None:
        return None
    v = operations.view(op)
    violent = v["kind"] == "violent"
    rows = []
    for h in v["history"]:
        d = h["detail"]
        row = {"dia": h["day"], "milícia": h["militia"], "Exército": h["army"], ("Controle" if violent else "Supressão"): f"{number(h['before'])} → {number(h['after'])}"}
        if violent:
            row.update({"poder da milícia": explained(d["militia_power"]), "poder do Exército": explained(d["army_power"]), "vantagem da milícia": number(h["advantage"]), "sorte": number(d["luck"]),
                        **{f"feridos ({label})": f"{w['wounded']}, {w['treated']} tratados com kit, {w['hospitalized']} internados por {w['hours']} h" for side, label in (("militia", "milícia"), ("army", "Exército")) if (w := d["wounded"].get(side))}})
        rows.append(row)
    goal = f"{number(v['target'])} pontos de Controle em {v['days']} dias" if violent else f"levar a Supressão a 0 em {v['days']} dias"
    return {"title": f"Ação #{op.pk}: {v['militia']} em {v['city']}", "subtitle": f"{OPERATION_KINDS[v['kind']]}, {OPERATION_STATUS[v['status']]}", "blocks": {
        "Resumo": {"alvo": "a Sede do Governo" if v["seat"] else v["city"], "objetivo": goal, "declarada em": describe(v["declared_at"]), "terminou em": describe(v["ended_at"]) if v["ended_at"] else "em curso",
                   "arrecadação de 30 dias da cidade": reais(v["revenue_cents"]), "imposto retido durante a ação": reais(v["retained_cents"]),
                   "comprometidos": f"{v['committed']['militia']} da milícia, {v['committed']['army']} do Exército", "presentes agora": f"{v['present']['militia']} da milícia, {v['present']['army']} do Exército"},
        "Dia a dia": rows or "O primeiro resultado sai na virada do dia"},
        "charts": [charts.chart("Controle" if violent else "Supressão", charts.bars, [(str(h["day"]), float(h["after"])) for h in v["history"]], number)] if len(v["history"]) > 1 else [],
        "links": [_link("Militar", "section", "militar"), _link(f"Município de {v['city']}", "government", "municipality", op.city_id)]}


def search(text: str) -> Page:
    text = text.strip()[:80]
    found: List[Tuple[str, List[Dict[str, str]]]] = []
    if len(text) >= 2:
        found = [("Empresas", [_link(n, "company", pk) for pk, n in Company.objects.filter(name__icontains=text).order_by("name").values_list("pk", "name")[:20]]),
                 ("Produtos", [_link(n, "product", k) for k, n in Product.objects.filter(name__icontains=text).order_by("name").values_list("key", "name")[:20]]),
                 ("Jogadores", [_link(n, "player", pk) for pk, n in Player.objects.filter(user__username__icontains=text).order_by("user__username").values_list("pk", "user__username")[:20]]),
                 ("Governos", [_link(f"Estado de {n}", "government", "state", pk) for pk, n in State.objects.filter(name__icontains=text).values_list("pk", "name")[:20]]
                  + [_link(f"Município de {n}", "government", "municipality", pk) for pk, n in City.objects.filter(name__icontains=text).values_list("pk", "name")[:20]])]
    return {"title": "Busca", "subtitle": "", "query": text, "found": [f for f in found if f[1]], "blocks": {}, "charts": [], "links": []}


def section_links(p: int, slug: str) -> List[Dict[str, str]]:
    """Atalhos de cada área para as páginas de detalhe (SITEMAP: "acesso claro")."""
    from .fields import my_companies
    if slug == "personagem":
        return [_link("Meu extrato", "statement"), _link("Meu perfil público", "player", p)]
    if slug == "empresas":
        return [company_link(c.pk) for c in my_companies(p)] + [_link("Falências", "bankruptcies")]
    if slug == "mercado":
        keys = Offer.objects.filter(status="open").values_list("product__key", "product__name").distinct().order_by("product__name")[:40]
        return [_link(name, "product", key) for key, name in keys]
    if slug in ("governo", "politica"):
        return [_link("União", "government", "union", 0)] + [_link(f"Estado de {s.name}", "government", "state", s.pk) for s in State.objects.order_by("name")[:20]] \
            + [_link(f"Município de {c.name}", "government", "municipality", c.pk) for c in City.objects.order_by("name")[:40]]
    if slug == "militar":
        return [_link(f"Ação #{o.pk}: {o.militia.name} em {o.city.name}", "operation", o.pk) for o in Operation.objects.select_related("militia", "city").order_by("-pk")[:20]]
    if slug == "mensagens":
        return [_link("Conversa com " + player_name(c["player"]) + (f" ({c['unread']})" if c["unread"] else ""), "conversation", c["player"]) for c in messaging.conversations(p, 40)]
    if slug == "contratos":
        mine = [c.pk for c in my_companies(p)]
        rows = Contract.objects.filter(Q(party_a_kind="player", party_a_id=p) | Q(party_b_kind="player", party_b_id=p) | Q(party_a_kind="company", party_a_id__in=mine) | Q(party_b_kind="company", party_b_id__in=mine))
        return [_link(f"Contrato #{pk}", "contract", pk) for pk in rows.order_by("-pk").values_list("pk", flat=True)[:30]]
    return []
