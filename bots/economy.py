"""
Economia alimentar estabelecida do cenário inicial (D-20): fazendas, indústrias e lojas de comida que já operam no dia zero, de Donos e empregados que são Bots da própria população.

Configuração (`food_economy` do cenário; tudo é parâmetro experimental, nada tem padrão escondido):

    {"owner_salary_cents": n,
     "stages": [{"type": "matrix|industrial|retail", "product": "...", "companies": n, "workers": n, "salary_cents": n, "price_cents": n, "stock": {"produto": unidades}}]}

Uma Construtora (`construction`) não tem linha de produção: o `product` dela é só o nome, e o `stock` são os primeiros materiais.

O capital de cada empresa é a dotação `<tipo>_company` de `grants`. O que o cenário dá é a partida; contratar, produzir, anunciar e repor usa o MESMO Action Registry de todos.
`sizing` calcula quantos trabalhadores cada etapa precisa para alimentar uma população, pelas regras em vigor, para que as quantidades de um ensaio tenham origem.
"""
from __future__ import annotations

from decimal import ROUND_CEILING, Decimal
from typing import Any, Dict, List

from catalog import services as catalog
from companies import params as company_params
from companies.constants import CompanyType, PositionKind
from companies.scenario import establish_company
from geography.models import City
from inventory.basket import daily_nutrition_need
from players import registry
from properties.scenario import grant_company_lot

from . import population

KEYS = frozenset({"owner_salary_cents", "stages"})
STAGE_KEYS = frozenset({"type", "product", "companies", "workers", "salary_cents", "price_cents", "stock"})
TYPES = (CompanyType.MATRIX.value, CompanyType.INDUSTRIAL.value, CompanyType.RETAIL.value, CompanyType.CONSTRUCTION.value)


def _whole(v: Any, minimum: int = 0) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= minimum


def problems(config: Any, grants: Dict[str, Any]) -> List[str]:
    if not isinstance(config, dict) or set(config) != KEYS or not _whole(config.get("owner_salary_cents")) or not isinstance(config.get("stages"), list) or not config["stages"]:
        return [f"`food_economy` precisa de {sorted(KEYS)}, com pelo menos uma etapa"]
    out = []
    for i, s in enumerate(config["stages"]):
        if (not isinstance(s, dict) or set(s) != STAGE_KEYS or s["type"] not in TYPES or not isinstance(s["product"], str) or not _whole(s["companies"], 1) or not _whole(s["workers"])
                or not _whole(s["salary_cents"], 1) or not _whole(s["price_cents"], 1) or not isinstance(s["stock"], dict) or not all(_whole(q, 1) for q in s["stock"].values())):
            out.append(f"etapa {i} da economia alimentar inválida (precisa de {sorted(STAGE_KEYS)})")
        elif not _whole(grants.get(f"{s['type']}_company")):
            out.append(f"dotação de `{s['type']}_company` não especificada (há empresas iniciais deste tipo)")
    return out


def people(config: Dict[str, Any]) -> int:
    return sum(s["companies"] * (1 + s["workers"]) for s in config["stages"])


def _act(player_id: int, action: str, target: Any, must):
    return must(registry.execute_action(player_id, action, target), action)


def _lot(company: int, cities: List[int], start: int, name: str):
    """O primeiro lote livre da categoria, em rodízio pelas cidades (nem toda cidade tem terra rural ou industrial vaga)."""
    result = None
    for i in range(len(cities)):
        result = grant_company_lot(company, cities[(start + i) % len(cities)], scenario=name)
        if result.ok:
            break
    return result


def establish(run, name: str, config: Dict[str, Any], must) -> Dict[str, int]:
    """Cria as empresas em rodízio pelas cidades. `must(resultado, o_que)` recusa o cenário inteiro na primeira falha."""
    cities = list(City.objects.order_by("pk").values_list("pk", flat=True))
    n = workers = 0
    for stage in config["stages"]:
        for _ in range(stage["companies"]):
            owner = population.create_bot(run, {"archetype": "entrepreneur"}).player_id
            product = catalog.get_product(stage["product"]) if stage["type"] != CompanyType.CONSTRUCTION.value else None
            row = must(establish_company(owner, stage["type"], f"{getattr(product, 'name', stage['product'])} {n + 1}", scenario=name, stock_units=stage["stock"],
                                         owner_salary=config["owner_salary_cents"]), "empresa")
            company = row.detail["company"]
            if stage["type"] != CompanyType.CONSTRUCTION.value:                     # a Construtora não tem sede num lote (10)
                lot = must(_lot(company, cities, n, name), "lote da empresa").detail["lot"]
                _act(owner, "set_company_location", {"company": company, "lot": lot}, must)
            if stage["type"] in (CompanyType.MATRIX.value, CompanyType.INDUSTRIAL.value):
                _act(owner, "set_production", {"company": company, "product": stage["product"]}, must)
            kind = (PositionKind.SALESPERSON if stage["type"] == CompanyType.RETAIL.value else PositionKind.WORKER).value
            for _w in range(stage["workers"]):
                position = _act(owner, "open_position", {"company": company, "kind": kind, "salary_cents": stage["salary_cents"], "requirements": {}}, must).detail["position"]
                worker = population.create_bot(run).player_id
                application = _act(worker, "apply_position", {"position": position}, must).detail["application"]
                _act(owner, "approve_application", {"application": application}, must)
                workers += 1
            units = stage["stock"].get(stage["product"], 0)                      # a Construtora não anuncia nada
            if units:
                _act(owner, "create_offer", {"company": company, "product": stage["product"], "quantity": units, "unit_price_cents": stage["price_cents"]}, must)
            n += 1
    return {"food_companies": n, "food_workers": workers}


def sizing(population_size: int, food: str, works_per_day: int) -> Dict[str, Dict[str, int]]:
    """
    Trabalhadores por etapa para produzir e vender o alimento que a população consome num dia, a skill 1 e sem especialização: {produto: {units_per_day, workers}} e a venda em `retail`.
    Conta a cadeia inteira de receitas (insumos × quantidade ÷ rendimento).
    """
    per_person = daily_nutrition_need().value / catalog.food_of(food).nutrition_amount
    out: Dict[str, Dict[str, int]] = {}

    def need(key: str, units: Decimal) -> None:
        row = out.setdefault(key, {"units_per_day": 0, "workers": 0})
        row["units_per_day"] += int(units.to_integral_value(rounding=ROUND_CEILING))
        row["workers"] = -(-row["units_per_day"] // works_per_day)
        recipe = catalog.recipe_of(key)
        for i in (recipe.inputs if recipe else ()):
            need(i.key, units * i.quantity / recipe.yield_quantity)

    demand = per_person * population_size
    need(food, demand)
    capacity = works_per_day * company_params.SALES_CAPACITY_PER_WORK
    out["retail"] = {"units_per_day": out[food]["units_per_day"], "workers": int((demand / capacity).to_integral_value(rounding=ROUND_CEILING))}
    return out
