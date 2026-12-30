"""
Variações de um ensaio comparativo (GD 2026-12-27, seção 9): outras leis no dia zero e outros números provisórios, SÓ enquanto o ensaio roda. Nada aqui é decisão nem muda o jogo normal.

  laws      {"sales_tax": {"percent": 5}}: o padrão da lei passa a ser este. Uma lei que a Câmara do ensaio aprove continua valendo por cima, a não ser com `"_pinned": 1`: num ensaio com 50% de
            subsídio, a Câmara aprovou outra porcentagem na segunda semana, e o que se mediu depois já não era a configuração pedida
            Três chaves opcionais dizem QUANDO ela vale, em dias desde o começo do ensaio: `_from_day`, `_until_day` (exclusive) e `_while_union_reais` (só enquanto a União tiver ao menos isto livre).
            É assim que se testa um subsídio que começa, acaba ou depende do caixa
  numbers   {"automatic_sales_per_star": {"1": 0, ...}}: tabelas de `NUMBERS`, trocadas por inteiro; ou um número de `SCALARS`, ex. {"reference_ceiling": 1.5}
"""
from __future__ import annotations

import contextlib
from decimal import Decimal
from typing import Any, Dict, Iterator, List, Mapping, Optional

from companies import params as companies
from legislation import catalog, laws as in_force, proposals
from market import params as market

NUMBERS = {"automatic_sales_per_star": companies.AUTOMATIC_SALES_PER_STAR, "admin_capacity_per_star": companies.ADMIN_CAPACITY_PER_STAR}

SCALARS = {"reference_ceiling": (market, "REFERENCE_CEILING"), "max_daily_move": (market, "MAX_DAILY_MOVE"),
           "skill_production_per_level": (companies, "SKILL_PRODUCTION_PER_LEVEL"), "specialization_production_per_point": (companies, "SPECIALIZATION_PRODUCTION_PER_POINT")}


MARKET = "market"                       # {"market": {"food": {"reference_ceiling": 2.5, "window_days": 14}}}: regras de `market.params.CATEGORY_RULES`


def _market(rows: Any) -> List[str]:
    if not isinstance(rows, Mapping) or not all(isinstance(v, Mapping) for v in rows.values()):
        return [f"regras de mercado: esperado categoria → regra → número: {rows!r}"]
    return [p for category, rules in rows.items() for name, value in rules.items() if (p := market.rule_problem(category, name, value) if isinstance(value, (int, float)) and not isinstance(value, bool) else f"número inválido: {category}.{name} {value!r}")]


WHEN = ("_from_day", "_until_day", "_while_union_reais", "_pinned")


def _split(values: Any):
    """(a lei, as condições). As condições saem antes da validação da lei."""
    if not isinstance(values, Mapping):
        return values, {}
    return {k: v for k, v in values.items() if k not in WHEN}, {k: v for k, v in values.items() if k in WHEN}


def _applies(when: Mapping[str, Any]) -> bool:
    if not when:
        return True
    from core import clock as game_clock
    from ledger import services as ledger
    from .session import START
    day = (game_clock.now() - START) / 86_400
    return when.get("_from_day", 0) <= day < when.get("_until_day", float("inf")) and (
        "_while_union_reais" not in when or ledger.available_of(ledger.union_account().pk) >= when["_while_union_reais"] * 100)


def _params(key: str, values: Any) -> Optional[Dict[str, Any]]:
    """O conjunto completo de parâmetros da lei com a variação, pela MESMA validação de uma proposta; None se ela recusaria."""
    spec = catalog.get(key)
    if spec is None or not isinstance(values, Mapping):
        return None
    out = proposals.normalize_params(spec, {**spec.defaults(), **values})
    return out if values and isinstance(out, dict) else None


def problems(laws: Mapping[str, Any], numbers: Mapping[str, Any]) -> List[str]:
    out = []
    for key, values in laws.items():
        values, when = _split(values)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in when.values()):
            out.append(f"condição inválida: {key} {when!r}")
        if _params(key, values) is None:
            out.append(f"lei desconhecida, parâmetro errado ou valor fora da faixa: {key} {values!r}")
    for key, row in numbers.items():
        if key == MARKET:
            out += _market(row)
        elif key in SCALARS:
            if isinstance(row, bool) or not isinstance(row, (int, float)) or row <= 0:
                out.append(f"número inválido: {key} {row!r}")
        elif key not in NUMBERS or not isinstance(row, Mapping) or {str(n) for n in row} != {str(n) for n in NUMBERS[key]} or not all(isinstance(v, int) and v >= 0 for v in row.values()):
            out.append(f"tabela desconhecida, incompleta ou inválida: {key} {row!r}")
    return out


@contextlib.contextmanager
def override(laws: Mapping[str, Any], numbers: Mapping[str, Any]) -> Iterator[None]:
    found = problems(laws, numbers)
    if found:
        raise ValueError("; ".join(found))
    split = {key: _split(values) for key, values in laws.items()}
    params = {key: _params(key, values) for key, (values, _) in split.items()}
    stored, before = in_force._params_in_force, {key: dict(NUMBERS[key]) for key in numbers if key in NUMBERS}
    rules = {category: dict(own) for category, own in market.CATEGORY_RULES.items()}
    single = {key: getattr(*SCALARS[key]) for key in numbers if key in SCALARS}

    def with_variation(key):
        rows = stored(key)
        if key not in params:
            return rows
        when = split[key][1]
        if when.get("_pinned"):
            return [(params[key],)] if _applies(when) else []                # fora do prazo vale o padrão da lei, nunca a que a Câmara aprovou
        return rows if rows or not _applies(when) else [(params[key],)]

    try:
        in_force._params_in_force = with_variation if params else stored
        for key, row in numbers.items():
            if key == MARKET:
                for category, own in row.items():
                    market.CATEGORY_RULES[category].update({n: int(v) if n == "window_days" else Decimal(str(v)) for n, v in own.items()})
            elif key in SCALARS:
                setattr(*SCALARS[key], Decimal(str(row)))
            else:
                NUMBERS[key].update({int(n): v for n, v in row.items()})
        yield
    finally:
        in_force._params_in_force = stored
        market.CATEGORY_RULES.update(rules)
        for key, row in before.items():
            NUMBERS[key].update(row)
        for key, value in single.items():
            setattr(*SCALARS[key], value)
