"""
Leitura repetida dentro de UMA operação só de leitura (observar um jogador, montar a máscara de ações). Fora de um `read_scope()` nada é guardado: o valor é sempre lido do
banco. Só pode envolver código que NÃO muda o que é guardado; quem escreve nunca abre um escopo. Por contexto (thread/tarefa): dois jogadores em paralelo não se veem.
"""
from __future__ import annotations

import contextlib
import contextvars
from typing import Any, Callable, Dict, Iterator, Optional

_scope: contextvars.ContextVar[Optional[Dict[Any, Any]]] = contextvars.ContextVar("polis_read_scope", default=None)


@contextlib.contextmanager
def read_scope() -> Iterator[None]:
    token = _scope.set({})
    try:
        yield
    finally:
        _scope.reset(token)


def once(key: Any, read: Callable[[], Any]) -> Any:
    memo = _scope.get()
    if memo is None:
        return read()
    if key not in memo:
        memo[key] = read()
    return memo[key]
