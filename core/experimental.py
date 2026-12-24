"""
Parâmetros EXPERIMENTAIS: valores que o Game Director ainda não aprovou e que só existem dentro de um ensaio.

Regra (decisão do GD de 2026-12-24: propostas ficam experimentais até aprovação): no jogo normal `value(chave)` é SEMPRE None, e o sistema que depende dela recusa a
operação ou deixa o efeito desligado (NULL ≠ 0). Um ensaio isolado liga um conjunto de valores explicitamente, com `experiment({...})` ou pela variável de ambiente
`POLIS_EXPERIMENT` (caminho de um JSON), que o comando de ensaio e os seus processos usam. O conjunto ativo sai no relatório do ensaio.

Declarar uma chave aqui NÃO aprova nada: só dá nome, tipo e fonte à lacuna. Aprovado o valor, ele vai para o `params` do sistema dono e a chave sai daqui.
"""
from __future__ import annotations

import contextlib
import json
import os
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional


@dataclass(frozen=True)
class Parameter:
    key: str
    parse: Callable[[Any], Any]
    note: str
    source: str               # documento e decisão que deixou a lacuna


_declared: Dict[str, Parameter] = {}
_active: Dict[str, Any] = {}
_loaded = False


def declare(key: str, parse: Callable[[Any], Any], note: str, source: str) -> None:
    if key in _declared:
        raise ValueError(f"parâmetro experimental duplicado: {key}")
    _declared[key] = Parameter(key, parse, note, source)


def decimal(value: Any) -> Decimal:
    return Decimal(str(value))


def table(value: Any) -> Dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("esperado um objeto")
    return dict(value)


def value(key: str) -> Optional[Any]:
    """O valor do ensaio em curso, ou None (não aprovado)."""
    if key not in _declared:
        raise KeyError(f"parâmetro experimental não declarado: {key}")
    _load()
    return _active.get(key)


def activate(values: Mapping[str, Any]) -> None:
    unknown = sorted(set(values) - set(_declared))
    if unknown:
        raise ValueError(f"parâmetros experimentais desconhecidos: {unknown}")
    parsed = {k: _declared[k].parse(v) for k, v in values.items()}
    _active.clear()
    _active.update(parsed)


def _load() -> None:
    """Processo filho de um ensaio: lê o conjunto do ambiente uma vez."""
    global _loaded
    if not _loaded:
        _loaded = True
        path = os.environ.get("POLIS_EXPERIMENT")
        if path:
            with open(path, encoding="utf-8") as f:
                activate(json.load(f))


@contextlib.contextmanager
def experiment(values: Mapping[str, Any]) -> Iterator[None]:
    before = dict(_active)
    _load()
    activate(values)
    try:
        yield
    finally:
        _active.clear()
        _active.update(before)


def active() -> Dict[str, Any]:
    _load()
    return {k: str(v) if isinstance(v, Decimal) else v for k, v in sorted(_active.items())}


def declared() -> List[Parameter]:
    return [p for _, p in sorted(_declared.items())]
