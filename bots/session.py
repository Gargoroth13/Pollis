"""
Uma sessão de ensaio: as mesmas opções montam o mesmo ambiente no começo e na retomada. Os comandos `bot_rehearsal` e `bot_resume` só leem argumentos e chamam daqui.
"""
from __future__ import annotations

import contextlib
import json
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, Optional

from django.conf import settings

START = 1_750_000_000                       # instante de jogo em que todo ensaio começa


@contextlib.contextmanager
def balance(changes: Dict[str, Any]) -> Iterator[None]:
    """Números de `players.balance` trocados só enquanto o ensaio roda."""
    before = getattr(settings, "POLIS_BALANCE", None)
    settings.POLIS_BALANCE = {**(before or {}), **changes}
    try:
        yield
    finally:
        settings.POLIS_BALANCE = before


@contextlib.contextmanager
def environment(options: Dict[str, Any], now: int) -> Iterator[None]:
    """Relógio e variações do ensaio. As leis entram depois, em `laws`: há leis por produto, e elas precisam do catálogo no banco."""
    from core import clock as game_clock, experimental
    from . import tuning
    with game_clock.use_clock(game_clock.ManualClock(now)), experimental.experiment(options["experiment"]), tuning.override(options["agent"]), balance(options["balance"]):
        yield


def begin(options: Dict[str, Any], say: Callable[[str], None]):
    """Mundo novo num banco vazio: relógio, catálogo, cenário e a rodada de Bots. Chamar dentro de `environment` e de `variants.override`."""
    from . import population, scenario
    run = population.start_run("ensaio", target_population=options["bots"], creation_interval_real_seconds=1, global_seed=options["seed"])
    say(json.dumps(scenario.apply(run, options["scenario"]), ensure_ascii=False))
    run.refresh_from_db()
    return run


def prepare_world() -> None:
    from catalog.loader import sync_catalog
    from core import clock as game_clock
    from core.models import WorldClock
    WorldClock.load()
    WorldClock.objects.update(world_processed_until=game_clock.now())
    sync_catalog()


def play(run, options: Dict[str, Any], *, say: Callable[[str], None], days: float, max_seconds: Optional[float], partial: Optional[Path] = None, state=None, persist=None) -> Dict[str, Any]:
    from . import rehearsal, shocks
    save = None if partial is None else lambda data: partial.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
    return finish(options, days, rehearsal.rehearse(run, days=days, step_seconds=options["step"], train_every=options["train_every"], learn=options["learning"], planned=shocks.parse(options["shocks"]),
                                                    max_seconds=max_seconds, checkpoint=save, progress=say, state=state, persist=persist))


def finish(options: Dict[str, Any], days: float, report: Dict[str, Any]) -> Dict[str, Any]:
    from . import assessment, tuning
    from .checkpoint import code_version
    report["parameters"] = {**options, "days": days, "agent": {**tuning.DEFAULTS, **options["agent"]}}
    report["code"] = code_version()
    report["integrity"], report["outcome"], report["public_costs"] = assessment.integrity(report), assessment.classify(report["series"]), assessment.public_costs(report["series"])
    return report


def write(report: Dict[str, Any], out: Path, partial: Optional[Path] = None) -> None:
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    if partial is not None:
        partial.unlink(missing_ok=True)


def headline(report: Dict[str, Any]) -> str:
    return json.dumps({k: report[k] for k in ("bots", "decisions", "errors", "seconds", "decisions_per_second", "interrupted", "reconciliation", "hardship", "vacant_offices", "integrity", "outcome", "public_costs", "audits")}, ensure_ascii=False, indent=1)
