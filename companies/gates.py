"""
Portas de operação da empresa (G5): um sistema externo (Imóveis) pode exigir que a empresa esteja localizada no prédio certo para OPERAR (Varejo vender, Industrial
produzir). Companies não conhece Imóveis: ele consulta as portas registradas (`fn(company)` → recusa ou None; só LÊ). Sem porta registrada, nada é exigido.
"""
from __future__ import annotations

from typing import Callable, Dict, Optional

from core.readscope import steady
from players.services import ActionResult

from .models import Company

OperationGate = Callable[[Company], Optional[ActionResult]]
_gates: Dict[str, OperationGate] = {}


def register_operation_gate(name: str, fn: OperationGate) -> None:
    if name in _gates:
        raise ValueError(f"Porta de operação duplicada: {name}")
    _gates[name] = fn


def unregister_operation_gate(name: str) -> None:        # para testes
    _gates.pop(name, None)


StarsGate = Callable[[int, int], Optional[ActionResult]]
_stars_gates: Dict[str, StarsGate] = {}


def register_stars_gate(name: str, fn: StarsGate) -> None:
    """`fn(empresa, estrela pretendida)` → recusa ou None: o que um sistema externo (Imóveis, 10 §16) exige para a empresa chegar àquela estrela."""
    if name in _stars_gates:
        raise ValueError(f"Porta de estrela duplicada: {name}")
    _stars_gates[name] = fn


def stars_refusal(company_id: int, stars: int) -> Optional[ActionResult]:
    for name in sorted(_stars_gates):
        refusal = _stars_gates[name](company_id, stars)
        if refusal is not None:
            return refusal
    return None


def operation_refusal(company: Company) -> Optional[ActionResult]:
    for name in sorted(_gates):
        refusal = _gates[name](company)
        if refusal is not None:
            return refusal
    return None


CityProvider = Callable[[int], Optional[int]]
_city_provider: Dict[str, CityProvider] = {}


def register_city_provider(name: str, fn: CityProvider) -> None:
    """`fn(empresa)` → cidade onde ela opera (Imóveis sabe; Empresas não pode importar Imóveis)."""
    _city_provider.clear()
    _city_provider[name] = fn


@steady
def city_of(company_id: int) -> Optional[int]:
    """Município onde a empresa opera; None se ninguém sabe responder (e então nada é cobrado em nome dele)."""
    return next((fn(company_id) for fn in _city_provider.values()), None)
