"""
Ensaios comparáveis (GD 2026-12-24, §6 e D-05): monta a configuração de um cenário experimental a partir de poucos parâmetros explícitos.

NÃO é cenário aprovado. As quantidades da economia alimentar vêm de `economy.sizing` (receitas e Nutrição em vigor); o resto (dinheiro por pessoa, dias de estoque, preços, salário)
é declarado em `DEFAULTS`, vai inteiro para o relatório do ensaio e muda pela linha de comando.
"""
from __future__ import annotations

from typing import Any, Dict

from companies import params as company_params

from . import economy

DEFAULTS: Dict[str, Any] = {
    "player_reais": 5_000, "union_reais": 5_000_000, "state_reais": 500_000, "municipality_reais": 200_000, "company_capital_days": 14,
    "owner_salary_cents": 5_000,               # por dia: com zero, o Dono sem outra renda passava fome ao lado da própria empresa cheia de dinheiro
    "works_per_day": 15,                       # quantas vezes por dia se supõe que um empregado Trabalha (só dimensiona a economia inicial)
    "stock_days": 2, "salary_cents": 500, "wheat_cents": 500, "flour_cents": 900, "bread_cents": 1_300, "retail_cents": 1_600,
    "min_companies": 2,                        # por etapa da cadeia: com uma só, a decisão de UM Dono (trocar de produto, falir) deixa todos sem comida
    "food_economy": True, "forces": False, "states": 2, "cities_per_state": 2, "world_seed": 7, "credit_mandates": 1,
    "auction_min_bid_cents": 50_000,
    "builder_companies": 0, "builder_workers": 4, "material_companies": 0, "material_workers": 2, "raw_material_cents": 500, "cement_cents": 1_500,       # cadeia dos materiais de obra simples (madeira e cimento): empresas por etapa; 0 = nenhuma no dia zero
    "hospital_food": 0, "school_supplies": 0,              # unidades no estoque público de cada Município no dia zero: comida para internados e Materiais escolares
    "established_percent": 60, "max_account_days": 360,                # cidadãos de antes do dia zero (P-16); 0 = todos começam do nada
}
WORKERS_PER_COMPANY = 9                        # Dono + 9 = 10 pessoas: a capacidade administrativa plena de 1 estrela (25 §25.1)


def _split(total: int, parts: int) -> int:
    return max(1, -(-total // parts))


def stages(population: int, p: Dict[str, Any]):
    size = economy.sizing(population, "bread", p["works_per_day"])
    cap = company_params.STOCK_CAPACITY_PER_STAR[1]
    prices = {"wheat": p["wheat_cents"], "flour": p["flour_cents"], "bread": p["bread_cents"]}
    out = []
    for product, kind, ingredient in (("wheat", "matrix", None), ("flour", "industrial", "wheat"), ("bread", "industrial", "flour")):
        need = size[product]
        companies = max(p["min_companies"], -(-need["workers"] // WORKERS_PER_COMPANY))
        units = min(cap // (1 if ingredient is None else 2), _split(need["units_per_day"] * p["stock_days"], companies))
        stock = {product: units, **({ingredient: units} if ingredient else {})}
        out.append({"type": kind, "product": product, "companies": companies, "workers": _split(need["workers"], companies), "salary_cents": p["salary_cents"], "price_cents": prices[product], "stock": stock})
    shops = size["retail"]
    n = max(2, p["min_companies"], -(-shops["units_per_day"] * p["stock_days"] // cap))               # pelo menos duas lojas: comida não depende de uma só
    out.append({"type": "retail", "product": "bread", "companies": n, "workers": max(1, _split(shops["workers"], n)), "salary_cents": p["salary_cents"], "price_cents": p["retail_cents"],
                "stock": {"bread": min(cap, _split(shops["units_per_day"] * p["stock_days"], n))}})
    return out


def material_stages(p: Dict[str, Any]):
    """Pedra, areia, madeira e cimento de 1★: o bastante para uma obra simples avançar. Sem isso, nenhuma obra anda até alguém montar a cadeia inteira."""
    raw = [("matrix", key, p["raw_material_cents"], {key: 100}) for key in ("stone", "sand", "wood")]
    return [{"type": kind, "product": key, "companies": p["material_companies"], "workers": p["material_workers"], "salary_cents": p["salary_cents"], "price_cents": price, "stock": stock}
            for kind, key, price, stock in (*raw, ("industrial", "cement", p["cement_cents"], {"cement": 50, "stone": 50, "sand": 50}))]


def config(population: int, **changes: Any) -> Dict[str, Any]:
    unknown = set(changes) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"parâmetros de ensaio desconhecidos: {sorted(unknown)}")
    p = {**DEFAULTS, **changes}
    grants = {"player": p["player_reais"] * 100, "union": p["union_reais"] * 100, "state": p["state_reais"] * 100, "municipality": p["municipality_reais"] * 100}
    out: Dict[str, Any] = {
        "name": f"ensaio-{population}", "note": "ENSAIO experimental; nenhum valor aprovado para o Bot Test (D-05).", "grants": grants, "governments": True,
        "service_credit": {"governor": p["credit_mandates"], "mayor": p["credit_mandates"]},
        "auctions": [{"category": c, "per_city": k, "min_bid_cents": p["auction_min_bid_cents"]} for c, k in (("residential", 3), ("rural", 2), ("commercial", 1), ("industrial", 1))],
        "world": {"seed": p["world_seed"], "states": p["states"], "cities_per_state": p["cities_per_state"]}}
    if p["established_percent"]:
        out["citizens"] = {"established_percent": p["established_percent"], "max_account_days": p["max_account_days"]}
    goods = {k: n for k, n in (("bread", p["hospital_food"]), ("school_supplies", p["school_supplies"])) if n}
    if goods:
        out["city_stock"] = goods
    if p["food_economy"]:
        rows = stages(population, p) + (material_stages(p) if p["material_companies"] else [])
        if p["builder_companies"]:                                              # Construtoras: é por elas que o dinheiro das obras públicas chega a salários e materiais
            rows.append({"type": "construction", "product": "Construtora", "companies": p["builder_companies"], "workers": p["builder_workers"], "salary_cents": p["salary_cents"], "price_cents": 1,
                         "stock": {"cement": 50, "wood": 50}})
        out["food_economy"] = {"owner_salary_cents": p["owner_salary_cents"], "stages": rows}
        # Capital: folha de `company_capital_days` dias no teto diário de piso salarial, mais o mesmo prazo de insumos.
        biggest = max(r["workers"] for r in rows)
        for kind in ("matrix", "industrial", "retail", *(["construction"] if p["builder_companies"] else [])):
            grants[f"{kind}_company"] = p["company_capital_days"] * biggest * company_params.MIN_WAGE_PER_DAY_CENTS
    if p["forces"]:
        grants["militia_bank"] = 1_000_000
        out["army"], out["militias"] = {"soldiers_per_state_capital": 2, "vacancies": 3}, [{"name": "Milícia de Ensaio", "members": 3}]
    return out
