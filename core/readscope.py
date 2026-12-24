"""
Leitura repetida dentro de UMA operação só de leitura (observar um jogador, montar a máscara de ações). Fora de um `read_scope()` nada é guardado: o valor é sempre lido do
banco. Só pode envolver código que NÃO muda o que é guardado; quem escreve nunca abre um escopo. Por contexto (thread/tarefa): dois jogadores em paralelo não se veem.
"""
from __future__ import annotations

import contextlib
import contextvars
import functools
from typing import Any, Callable, Dict, Iterator, Optional

_scope: contextvars.ContextVar[Optional[Dict[Any, Any]]] = contextvars.ContextVar("polis_read_scope", default=None)


@contextlib.contextmanager
def read_scope() -> Iterator[None]:
    token = _scope.set({})
    try:
        yield
    finally:
        _scope.reset(token)


@contextlib.contextmanager
def nested_scope() -> Iterator[None]:
    """Usa o escopo que já existe, se houver; senão abre um. Serve a quem lê dentro de uma leitura maior."""
    if _scope.get() is not None:
        yield
    else:
        with read_scope():
            yield


def memo(fn):
    """Decorador: dentro de um escopo de leitura, a mesma chamada (argumentos posicionais e nomeados) só vai ao banco uma vez. Fora dele, nada muda."""
    @functools.wraps(fn)
    def inner(*args, **kwargs):
        if _scope.get() is None:
            return fn(*args, **kwargs)
        return once((fn.__module__, fn.__qualname__, args, tuple(sorted(kwargs.items()))), lambda: fn(*args, **kwargs))
    return inner


def once(key: Any, read: Callable[[], Any]) -> Any:
    memo = _scope.get()
    if memo is None:
        return read()
    if key not in memo:
        memo[key] = read()
    return memo[key]
