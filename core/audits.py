"""Todas as auditorias do jogo num lugar só (só leitura). Usado pelo ensaio, pelo comando `audit_all` e pela página de integridade da equipe."""
from __future__ import annotations

import time
from importlib import import_module
from typing import Any, Dict

AUDITS = ("ledger", "inventory", "companies", "contracts", "market", "schools", "properties", "budget", "legislation", "politics", "military", "insolvency", "rankings", "history", "hospital", "works",
          "procurement", "bots")
MAX_FINDINGS = 20


def audit_app(app: str) -> Dict[str, Any]:
    started = time.perf_counter()
    report = getattr(import_module(f"{app}.audit"), f"audit_{app}")()
    ok, findings = (report["ok"], report["findings"]) if isinstance(report, dict) else (report.ok, report.findings)
    return {"ok": bool(ok), "findings": [str(f) for f in findings][:MAX_FINDINGS], "total": len(findings), "seconds": round(time.perf_counter() - started, 2)}


def audit_everything() -> Dict[str, Dict[str, Any]]:
    return {app: audit_app(app) for app in AUDITS}
