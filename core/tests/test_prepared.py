"""Consultas preparadas: mesmo resultado do ORM, com a consulta montada uma vez; e recusa do que não cabe no contrato."""
import importlib
import pkgutil

from django.apps import apps
from django.db import connection
from django.test.utils import CaptureQueriesContext

from core.prepared import NotPreparable, first, prepared
from core.readscope import memo, read_scope
from players.models import Player
from players.tests.base import PlayerTestCase


def every_prepared():
    """Todas as consultas preparadas do projeto, para que uma nova entre no teste sozinha."""
    out = {}
    for app in apps.get_app_configs():
        if "site-packages" in app.path:
            continue
        for info in pkgutil.iter_modules([app.path]):
            if info.name in ("tests", "migrations", "management", "apps"):
                continue
            module = importlib.import_module(f"{app.name}.{info.name}")
            for name, value in vars(module).items():
                if callable(value) and hasattr(value, "query") and getattr(value, "__module__", "") == module.__name__ and hasattr(value, "__wrapped__"):
                    out[f"{module.__name__}.{name}"] = value
    return out


def plain(rows):
    return [r if isinstance(r, tuple) else {f.attname: getattr(r, f.attname) for f in type(r)._meta.concrete_fields} for r in rows]


class PreparedTests(PlayerTestCase):
    def arguments(self, fn):
        names = fn.__wrapped__.__code__.co_varnames[:fn.__wrapped__.__code__.co_argcount]
        text = {"kind": "player", "owner_ref": "", "key": "min_wage", "category": "x"}
        return [text.get(n, self.player.pk) for n in names]

    def test_every_prepared_query_returns_what_the_orm_returns(self):
        found = every_prepared()
        self.assertGreaterEqual(len(found), 25)
        for name, fn in sorted(found.items()):
            args = self.arguments(fn)
            with self.subTest(name):
                self.assertEqual(plain(fn(*args)), plain(fn.query(*args)))

    def test_related_objects_come_filled_without_another_query(self):
        @prepared
        def with_user(pk):
            return Player.objects.filter(pk=pk).select_related("user")
        with_user(self.player.pk)
        with CaptureQueriesContext(connection) as ctx:
            row = first(with_user(self.player.pk))
            self.assertEqual(row.user.username, "p1")
        self.assertEqual(len(ctx), 1)
        self.assertEqual(row, self.player)
        row.energy = 1
        row.save(update_fields=["energy"])
        self.assertEqual(Player.objects.get(pk=row.pk).energy, 1)

    def test_an_argument_that_changes_the_shape_or_disappears_is_refused(self):
        @prepared
        def ignores(pk):
            return Player.objects.all()
        with self.assertRaises(NotPreparable):
            ignores(1)

        @prepared
        def dictionaries(pk):
            return Player.objects.filter(pk=pk).values("pk")
        with self.assertRaises(NotPreparable):
            dictionaries(1)

    def test_other_argument_types_use_the_ordinary_orm(self):
        @prepared
        def by_pk(pk):
            return Player.objects.filter(pk=pk)
        self.assertEqual(by_pk(None), [])
        self.assertEqual(by_pk(self.player.pk), [self.player])


class MemoTests(PlayerTestCase):
    def test_memory_lasts_only_as_long_as_the_scope(self):
        calls = []

        @memo
        def read(x):
            calls.append(x)
            return x
        read(1), read(1)
        self.assertEqual(len(calls), 2)
        with read_scope():
            read(1), read(1), read(2)
            self.assertEqual(len(calls), 4)
        read(1)
        self.assertEqual(len(calls), 5)
