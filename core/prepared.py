"""
Consultas preparadas: a MESMA consulta do ORM, compilada para SQL uma vez por processo.

No laço dos Bots, montar o SQL custa várias vezes mais do que executá-lo (medido em 2026-12-24: ~0,35 ms para montar e ~0,03 ms para executar uma leitura por chave no SQLite). Quem lê
a mesma forma de consulta milhares de vezes por minuto a escreve assim:

    @prepared
    def _job_of(player_id):
        return Position.objects.filter(holder_id=player_id, status="filled").exclude(kind="owner").select_related("company")[:1]

    rows = _job_of(7)          # lista de instâncias (ou de tuplas, se a consulta usa `values_list`)

O corpo é ORM comum e roda uma única vez por banco, com marcadores no lugar dos argumentos; depois só os valores mudam. O resultado passa pelos mesmos conversores do Django. Limites,
verificados na primeira chamada (erro, nunca resultado errado): a FORMA não pode depender do valor dos argumentos e cada um precisa aparecer
na consulta. Argumento que não seja exatamente `int` ou `str` cai no ORM comum.
"""
from __future__ import annotations

import functools
from typing import Any, Callable, List

from django.db import connections
from django.db.models.query import ModelIterable, ValuesListIterable, get_related_populators

_INT_MARK = 2_100_000_000          # cabe num inteiro de 32 bits: acima disso o Django descarta a comparação com um IntegerField como impossível


class NotPreparable(TypeError):
    """A consulta não cabe no contrato: use o ORM normal."""


class _Plan:
    def __init__(self, build: Callable, args: tuple, using: str):
        marks = [_INT_MARK + i if isinstance(a, int) else f"\x02p{i}\x03" for i, a in enumerate(args)]
        queryset = build(*marks)
        self.using, self.model = queryset.db, queryset.model
        if self.using != using:
            raise NotPreparable("a consulta usa outro banco")
        compiler = queryset.query.get_compiler(using)
        self.sql, params = compiler.as_sql()
        places = {m: i for i, m in enumerate(marks)}
        self.params = tuple((True, places[p]) if isinstance(p, (int, str)) and not isinstance(p, bool) and p in places else (False, p) for p in params)
        missing = set(range(len(args))) - {i for used, i in self.params if used}
        if missing:
            raise NotPreparable(f"argumentos que não aparecem na consulta: {sorted(missing)}")
        self.compiler = compiler
        self.converters = compiler.get_converters([s[0] for s in compiler.select])
        kind = queryset._iterable_class
        if kind is ModelIterable:
            info = compiler.klass_info
            fields = info["select_fields"]
            self.start, self.end = fields[0], fields[-1] + 1
            self.names = [f[0].target.attname for f in compiler.select[self.start:self.end]]
            self.fetch_mode = queryset._fetch_mode
            self.populators = get_related_populators(info, compiler.select, using, self.fetch_mode)
            self.extra = [(name, col) for name, col in compiler.annotation_col_map.items()]
            if queryset._known_related_objects:
                raise NotPreparable("use o filtro pela chave, não pelo gerenciador de um objeto")
        elif kind is not ValuesListIterable:
            raise NotPreparable("só instâncias e values_list")
        self.instances = kind is ModelIterable

    def run(self, args: tuple) -> List[Any]:
        with connections[self.using].cursor() as cursor:
            cursor.execute(self.sql, tuple(args[v] if used else v for used, v in self.params))
            rows = cursor.fetchall()
        if not rows:
            return []
        if self.converters:
            rows = self.compiler.apply_converters(rows, self.converters)
        if not self.instances:
            return [tuple(r) for r in rows]
        out = []
        for row in rows:
            obj = self.model.from_db(self.using, self.names, row[self.start:self.end], fetch_mode=self.fetch_mode)
            for populate in self.populators:
                populate.populate(row, obj)
            for name, col in self.extra:
                setattr(obj, name, row[col])
            out.append(obj)
        return out


def prepared(build: Callable) -> Callable[..., List[Any]]:
    plans = {}

    @functools.wraps(build)
    def call(*args) -> List[Any]:
        if any(type(a) not in (int, str) for a in args):
            return list(build(*args))       # `None`, enum, lixo...: o ORM normal decide o que fazer com eles
        connection = connections["default"]
        key = (connection.vendor, tuple(type(a) for a in args))
        plan = plans.get(key)
        if plan is None:
            plan = plans[key] = _Plan(build, args, "default")
        return plan.run(args)

    call.query = build                      # a consulta original, para o teste de equivalência
    return call


def first(rows: List[Any]) -> Any:
    return rows[0] if rows else None
