"""Todos os números provisórios do jogo num lugar só: cada sistema declara os seus (`provisional_table`), aqui eles se juntam."""
from __future__ import annotations

from importlib import import_module
from pathlib import Path
from typing import Any, List

from django.apps import apps
from django.conf import settings


def sources() -> List[str]:
    """Módulos do projeto que declaram `provisional_table`, achados nos arquivos: sistema novo entra sozinho."""
    found, root = [], Path(settings.BASE_DIR)
    for config in apps.get_app_configs():
        folder = Path(config.path)
        if root in folder.parents:
            found += [f"{config.name}.{f.stem}" for f in sorted(folder.glob("*.py")) if "\ndef provisional_table(" in f.read_text(encoding="utf-8")]
    return sorted(found)


def collect() -> List[Any]:
    return [row for module in sources() for row in import_module(module).provisional_table()]
