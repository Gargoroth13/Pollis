"""
Ensaio persistente (GD 2026-12-30, seção 13): a pasta de um ensaio guarda tudo que é preciso para continuar de onde ele parou, em outro processo ou outra sessão.

  mundo.sqlite3        o banco em uso. Depois de uma queda ele pode estar no meio de um passo: nunca se retoma dele
  ponto-<n>.sqlite3    cópia do banco ENTRE dois passos
  ponto.json           qual cópia vale, o relógio, o que o ensaio sabe e o banco não (`rehearsal.fresh_state`), as opções completas e o commit do código
  relatorio.json       o relatório da última parada

O que mais precisaria ser salvo já está no banco: Bots (memória, próxima avaliação), modelos treinados, fila de eventos e agenda do mundo. Não há gerador aleatório a guardar: todo sorteio nasce de
uma semente derivada de (Bot, nº da avaliação) (`bots.seeds`), e o relógio é o instante salvo. Por isso um ensaio interrompido e retomado dá o mesmo resultado que um contínuo
(`bots/tests/test_checkpoint.py`).

O `ponto.json` é trocado de uma vez (`os.replace`) só depois da cópia pronta: uma queda durante o salvamento deixa o ponto anterior intacto.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

from django.conf import settings
from django.db import connection

FORMAT = 1
PRAGMAS = "PRAGMA synchronous=OFF; PRAGMA cache_size=-200000;"           # o diário fica no disco: matar o processo não corrompe o banco em uso


class CheckpointError(Exception):
    pass


def code_version() -> Dict[str, Any]:
    """Commit e se havia mudança não registrada. Sem git, None: não se inventa."""
    def git(*args) -> Optional[str]:
        try:
            return subprocess.run(["git", *args], cwd=settings.BASE_DIR, capture_output=True, text=True, timeout=20, check=True).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None
    status = git("status", "--porcelain", "--untracked-files=no")
    return {"commit": git("rev-parse", "HEAD"), "dirty": None if status is None else bool(status)}


class Store:
    def __init__(self, folder, options: Dict[str, Any], *, every_seconds: float = 600.0):
        self.folder, self.options, self.every, self.last, self.code = Path(folder), options, every_seconds, time.monotonic(), code_version()

    @property
    def world(self) -> Path:
        return self.folder / "mundo.sqlite3"

    @property
    def index(self) -> Path:
        return self.folder / "ponto.json"

    def persist(self, state: Dict[str, Any], final: bool) -> None:
        if final or time.monotonic() - self.last >= self.every:
            self.save(state)
            self.last = time.monotonic()

    def save(self, state: Dict[str, Any]) -> Path:
        from core import clock as game_clock
        if connection.in_atomic_block:
            raise CheckpointError("salvar no meio de uma transação guardaria um mundo pela metade")
        before = json.loads(self.index.read_text(encoding="utf-8")) if self.index.exists() else {"number": 0, "database": None}
        number = before["number"] + 1
        copy = self.folder / f"ponto-{number}.sqlite3"
        shutil.copyfile(self.world, copy)
        data = {"format": FORMAT, "number": number, "database": copy.name, "clock": game_clock.now(), "code": self.code, "options": self.options, "state": state, "saved_real_at": int(time.time())}
        waiting = self.folder / "ponto.json.novo"
        waiting.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
        os.replace(waiting, self.index)
        if before["database"]:
            (self.folder / before["database"]).unlink(missing_ok=True)
        return copy


def load(folder) -> Dict[str, Any]:
    path = Path(folder) / "ponto.json"
    if not path.exists():
        raise CheckpointError(f"não há ponto salvo em {folder}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("format") != FORMAT or not (Path(folder) / data["database"]).exists():
        raise CheckpointError("ponto de outro formato, ou com o banco faltando")
    return data


@contextlib.contextmanager
def database(path: Path, *, create: bool) -> Iterator[None]:
    """A conexão padrão passa a ser este arquivo. `create` monta um mundo vazio; sem ele, o arquivo tem de existir."""
    if connection.vendor != "sqlite":
        raise CheckpointError("o ensaio persistente usa SQLite: rode sem DATABASE_URL")
    from django.core.management import call_command
    if create == path.exists():
        raise CheckpointError(f"{path} já existe" if create else f"{path} não existe")
    before = {"NAME": connection.settings_dict["NAME"], "OPTIONS": connection.settings_dict["OPTIONS"]}
    connection.close()
    connection.settings_dict.update(NAME=str(path), OPTIONS={**before["OPTIONS"], "init_command": PRAGMAS})
    try:
        if create:
            call_command("migrate", verbosity=0, interactive=False)
        yield
    finally:
        connection.close()
        connection.settings_dict.update(before)


def restore(folder, data: Dict[str, Any]) -> Path:
    """O banco em uso volta a ser a cópia do ponto."""
    world = Path(folder) / "mundo.sqlite3"
    for extra in ("", "-journal", "-wal", "-shm"):
        Path(str(world) + extra).unlink(missing_ok=True)
    shutil.copyfile(Path(folder) / data["database"], world)
    return world
