"""
Variações de um ensaio comparativo (GD 2026-12-27, seção 9): outras leis no dia zero e outros números provisórios, SÓ enquanto o ensaio roda. Nada aqui é decisão nem muda o jogo normal.

  laws      {"sales_tax": {"percent": 5}}: o padrão da lei passa a ser este. Uma lei que a Câmara do ensaio aprove continua valendo por cima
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

SCALARS = {"reference_ceiling": (market, "REFERENCE_CEILING"), "max_daily_move": (market, "MAX_DAILY_MOVE")}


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
        if _params(key, values) is None:
            out.append(f"lei desconhecida, parâmetro errado ou valor fora da faixa: {key} {values!r}")
    for key, row in numbers.items():
        if key in SCALARS:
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
    params = {key: _params(key, values) for key, values in laws.items()}
    stored, before = in_force._params_in_force, {key: dict(NUMBERS[key]) for key in numbers if key in NUMBERS}
    single = {key: getattr(*SCALARS[key]) for key in numbers if key in SCALARS}

    def with_variation(key):
        rows = stored(key)
        return rows if rows or key not in params else [(params[key],)]

    try:
        in_force._params_in_force = with_variation if params else stored
        for key, row in numbers.items():
            if key in SCALARS:
                setattr(*SCALARS[key], Decimal(str(row)))
            else:
                NUMBERS[key].update({int(n): v for n, v in row.items()})
        yield
    finally:
        in_force._params_in_force = stored
        for key, row in before.items():
            NUMBERS[key].update(row)
        for key, value in single.items():
            setattr(*SCALARS[key], value)
