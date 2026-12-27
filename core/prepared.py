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
import weakref
from typing import Any, Callable, Dict, List, Optional, Tuple

from django.db import DatabaseError, connections, transaction
from django.db.models import Model
from django.db.models.query import ModelIterable, ValuesListIterable, get_related_populators

_INT64 = 2 ** 63
_INT_MARK = 2_100_000_000          # cabe num inteiro de 32 bits: acima disso o Django descarta a comparação com um IntegerField como impossível


class NotPreparable(TypeError):
    """A consulta não cabe no contrato: use o ORM normal."""


# --- o banco também guarda (só PostgreSQL) -------------------------------------------------------------------------------------
#
# `PREPARE` faz o servidor analisar cada forma uma vez por conexão; `EXECUTE` só manda os valores. Metade do tempo por decisão de um Bot era do servidor relendo o mesmo SQL. O texto, os valores e o
# resultado são os mesmos. A lista de formas pertence à conexão física: outra conexão (ou a mesma, reaberta) prepara de novo. Forma que o servidor não aceite preparar segue pelo caminho comum.

_names: Dict[str, str] = {}                                     # SQL → nome da forma, igual em todas as conexões do processo
_refused: set = set()                                           # SQL que o servidor não prepara (tipo de parâmetro indeterminado)
_known: "weakref.WeakKeyDictionary[Any, set]" = weakref.WeakKeyDictionary()          # conexão física → nomes já preparados nela


def execute(cursor, connection, sql: str, params) -> None:
    if connection.vendor != "postgresql" or sql in _refused or not params:
        cursor.execute(sql, params)
        return
    name = _names.get(sql)
    ready = _known.setdefault(connection.connection, set())
    if name is None or name not in ready:
        name = name or f"polis_{len(_names)}"
        parts = sql.split("%s")
        text = f"PREPARE {name} AS " + "".join(p + (f"${i}" if i < len(parts) else "") for i, p in enumerate(parts, 1))
        try:
            with transaction.atomic(using=connection.alias, savepoint=sql not in _names):         # a primeira vez no processo pode falhar sem estragar a transação de quem chamou
                cursor.execute(text.replace("%%", "%"))
        except DatabaseError:
            if sql in _names:
                raise
            _refused.add(sql)
            cursor.execute(sql, params)
            return
        _names[sql] = name
        ready.add(name)
    cursor.execute(f"EXECUTE {name} ({', '.join(['%s'] * len(params))})" + (f" /* {sql.replace('%', '%%')} */" if connection.queries_logged else ""), params)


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
            execute(cursor, connections[self.using], self.sql, tuple(args[v] if used else v for used, v in self.params))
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
        if any(type(a) not in (int, str) or (type(a) is int and not -_INT64 <= a < _INT64) for a in args):
            return list(build(*args))       # `None`, enum, número fora de 64 bits, lixo...: o ORM normal decide o que fazer com eles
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


# --- gravação de UMA linha ---------------------------------------------------------------------------------------------------
#
# `Model.save()` e `objects.create()` montam o mesmo INSERT ou UPDATE a cada chamada. Aqui a forma é montada uma vez; os valores passam pelos mesmos `pre_save` e conversores de cada campo, e as
# restrições do banco continuam valendo. Só serve a modelo simples: sem herança, sem `save()` próprio (validação ou imutabilidade não podem ser puladas) e sem expressão no valor.

_writes: Dict[tuple, tuple] = {}


def _writable(model, fields: Optional[Tuple[str, ...]], adding: bool) -> tuple:
    connection = connections["default"]
    key = (connection.vendor, model, fields, adding)
    if key not in _writes:
        meta, quote = model._meta, connection.ops.quote_name
        if meta.parents or meta.proxy or model.save is not Model.save:
            raise NotPreparable(f"{model.__name__} precisa do save() normal")
        chosen = [f for f in meta.local_concrete_fields if not f.primary_key and (fields is None or f.name in fields or f.attname in fields)]
        if fields is not None and len(chosen) != len(fields):
            raise NotPreparable(f"campos desconhecidos em {fields}")
        if any(hasattr(f, "get_placeholder") or f.generated or getattr(f, "db_returning", False) for f in chosen):
            raise NotPreparable(f"{model.__name__} tem campo calculado pelo banco")
        table, pk = quote(meta.db_table), quote(meta.pk.column)
        if adding:
            sql = f"INSERT INTO {table} ({', '.join(quote(f.column) for f in chosen)}) VALUES ({', '.join(['%s'] * len(chosen))}) RETURNING {pk}"
        else:
            sql = f"UPDATE {table} SET {', '.join(f'{quote(f.column)} = %s' for f in chosen)} WHERE {pk} = %s"
        _writes[key] = (sql, tuple(chosen))
    return _writes[key]


def _values(obj: Model, chosen: tuple, adding: bool) -> list:
    connection, out = connections["default"], []
    for f in chosen:
        value = f.pre_save(obj, adding)
        if hasattr(value, "resolve_expression"):
            raise NotPreparable(f"{f.name} é uma expressão")
        out.append(f.get_db_prep_save(value, connection))
    return out


def update_row(obj: Model, fields: Optional[Tuple[str, ...]] = None) -> None:
    """O mesmo que `obj.save()` (ou `save(update_fields=...)`) numa linha que já existe. Se ela não existe mais, é erro, nunca uma linha nova."""
    sql, chosen = _writable(type(obj), fields, False)
    with transaction.mark_for_rollback_on_error(using="default"), connections["default"].cursor() as cursor:
        execute(cursor, connections["default"], sql, [*_values(obj, chosen, False), obj.pk])
        if cursor.rowcount != 1:
            raise DatabaseError(f"{type(obj).__name__} {obj.pk} não existe")


def insert_row(obj: Model) -> Model:
    """O mesmo que `obj.save()` de um objeto novo com chave automática."""
    if obj.pk is not None:
        raise NotPreparable("insert_row é para chave automática")
    sql, chosen = _writable(type(obj), None, True)
    with transaction.mark_for_rollback_on_error(using="default"), connections["default"].cursor() as cursor:
        execute(cursor, connections["default"], sql, _values(obj, chosen, True))
        obj.pk = cursor.fetchone()[0]
    obj._state.adding, obj._state.db = False, "default"
    return obj
