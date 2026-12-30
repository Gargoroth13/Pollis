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


_steady: contextvars.ContextVar[Optional[Dict[Any, Any]]] = contextvars.ContextVar("polis_steady_scope", default=None)


@contextlib.contextmanager
def steady_scope() -> Iterator[None]:
    """
    Trabalhar, Estudar e Lazer ESCREVEM (salário, estoque, skill), então não podem abrir um escopo de leitura. Mas há coisas que eles nunca mudam: o emprego, o cargo, a residência, a lei em
    vigor, a capital, as ações militares em curso. Só as funções marcadas com `steady` são guardadas aqui, e só até o fim da ação, com o jogador travado.
    """
    if _steady.get() is not None:
        yield
        return
    token = _steady.set({})
    try:
        yield
    finally:
        _steady.reset(token)


def steady_once(key: Any, read: Callable[[], Any]) -> Any:
    """`once` que também vale dentro de `steady_scope` (que tem preferência: ele atravessa os escopos de leitura abertos no meio, como os do catch-up)."""
    scope = _steady.get()
    scope = _scope.get() if scope is None else scope
    if scope is None:
        return read()
    if key not in scope:
        scope[key] = read()
    return scope[key]


def steady(fn):
    """`memo` que também vale dentro de `steady_scope`. Marque só leitura cujo resultado nenhuma ação do próprio jogador muda no meio."""
    @functools.wraps(fn)
    def inner(*args, **kwargs):
        if _scope.get() is None and _steady.get() is None:
            return fn(*args, **kwargs)
        return steady_once((fn.__module__, fn.__qualname__, args, tuple(sorted(kwargs.items()))), lambda: fn(*args, **kwargs))
    return inner


_pass: contextvars.ContextVar[Optional[Dict[Any, Any]]] = contextvars.ContextVar("polis_pass_scope", default=None)


@contextlib.contextmanager
def pass_scope() -> Iterator[None]:
    """Uma passada do agendador de Bots, com muitas decisões seguidas: guarda só o que `per_pass` marca, até a passada acabar."""
    token = _pass.set({})
    try:
        yield
    finally:
        _pass.reset(token)


def per_pass(fn):
    """Um número do mundo (nunca de uma pessoa) que pode ter alguns segundos, como numa página que ninguém recarregou. Nenhuma regra pode depender dele: a ação relê tudo."""
    @functools.wraps(fn)
    def inner(*args):
        seen = _pass.get()
        if seen is None:
            return fn(*args)
        key = (fn.__module__, fn.__qualname__, args)
        if key not in seen:
            seen[key] = fn(*args)
        return seen[key]
    return inner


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
