"""
D-04: materiais das obras. Lê o catálogo e as obras em vigor e responde: a tabela proposta tem dependência circular? quanto trabalho e quanto dinheiro acrescenta?

Circularidade: a obra que dá a uma empresa a estrela que ela precisa para produzir um material não pode consumir esse material (nem algo que dependa dele).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, FrozenSet, List

MINIMUM_WAGE_DAY_CENTS = 5_000                        # 11: salário mínimo padrão, R$ 50 por dia

# PROPOSTA: unidades por 10 Trabalhos da obra. "base" = o que indústrias de 1★ e 2★ fazem; "acabada" = Materiais de Construção (3★).
BASE = {"cement": 1, "wood": 1}
STRUCTURAL = {"cement": 1, "steel": 1, "wood": 1}
FINISHED = {"construction_materials": 1}
TABLE: Dict[str, Dict[str, int]] = {
    # `commercial_2` e `industrial` ficam na base porque o Aço é de Indústria 2★, que só existe depois desses dois prédios.
    "low_density_simple": BASE, "commercial_1": BASE, "public_office": BASE, "public_school": BASE, "commercial_2": BASE, "industrial": BASE,
    "high_density_simple": STRUCTURAL, "public_hospital": STRUCTURAL, "commercial_3": STRUCTURAL,
    "low_density_luxury": FINISHED, "high_density_luxury": FINISHED, "commercial_4": FINISHED, "commercial_5": FINISHED,
}
UNIFORM = {k: FINISHED for k in TABLE}                 # alternativa: toda obra usa Materiais de Construção
STRUCTURAL_FROM_2 = {**TABLE, "commercial_2": STRUCTURAL, "industrial": STRUCTURAL}          # alternativa: Aço já no nível 2


def _products() -> Dict[str, Any]:
    from catalog.definitions import PRODUCTS                # as definições do 22, sem banco
    return {p.key: p for p in PRODUCTS}


def _chain(catalog, key: str) -> Dict[str, Decimal]:
    """Unidades de cada produto para fazer 1 unidade de `key`, a cadeia inteira."""
    out: Dict[str, Decimal] = {}

    def add(k: str, units: Decimal) -> None:
        out[k] = out.get(k, Decimal(0)) + units
        for i in catalog[k].inputs or ():
            add(i.key, units * i.quantity / catalog[k].yield_quantity)
    add(key, Decimal(1))
    return out


def industry_stars_needed(catalog, key: str) -> int:
    return max((catalog[k].min_stars or 1) for k in _chain(catalog, key))


def buildings_before(stars: int) -> FrozenSet[str]:
    """Prédios que precisam existir para haver uma Indústria dessa estrela e as Construtoras que os erguem (10 §16: nível k para a empresa k★; Construtora ≥ max(1, k−1)★)."""
    need = set()
    if stars >= 2:
        need |= {"industrial", "commercial_2"}          # o prédio da Indústria pede Construtora 2★, que pede o comercial de nível 2, feito por Construtora 1★
    return frozenset(need | {f"commercial_{n}" for n in range(2, stars)})


def report(table: Dict[str, Dict[str, int]]) -> Dict[str, Any]:
    catalog = _products()
    from companies.params import CONSTRUCTION_PROJECTS
    rows, cycles = [], []
    for key, project in CONSTRUCTION_PROJECTS.items():
        bill = {m: q * project.work_units // 10 for m, q in table[key].items()}
        labour = sum(sum(_chain(catalog, m).values()) * q for m, q in bill.items())
        cost = sum(int(catalog[m].base_price * 100) * q for m, q in bill.items())
        stars = max(industry_stars_needed(catalog, m) for m in bill)
        for m in bill:
            if key in buildings_before(industry_stars_needed(catalog, m)):
                cycles.append({"project": key, "material": m, "why": f"a Indústria {industry_stars_needed(catalog, m)}★ que faz o material precisa deste prédio"})
        rows.append({"project": key, "works": project.work_units, "materials": bill, "works_in_materials": int(labour), "materials_cost_cents": cost,
                     "materials_cost_in_minimum_wage_days": round(cost / MINIMUM_WAGE_DAY_CENTS, 1), "industry_stars": stars})
    return {"rows": rows, "circular": cycles}


def consumption_schedule(total_units: int, works: int, efficiency: float) -> List[int]:
    """Consumo proporcional ao progresso: depois do Trabalho n, o total retirado é ⌈total × progresso⌉. Cada retirada é um inteiro e a soma fecha exata, com qualquer eficiência."""
    taken, progress, out = 0, 0.0, []
    while progress < works - 1e-9:
        progress = min(works, progress + efficiency)
        want = -(-total_units * progress // works)
        out.append(int(want) - taken)
        taken = int(want)
    return out
