"""
`20`: mostra a conta que formou um número. Recebe o `Explained` que a regra devolveu (ou o dicionário guardado no registro) e nunca refaz a conta: cada linha é um passo da própria regra.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable, Dict

from django.utils.html import format_html, format_html_join
from django.utils.safestring import SafeString

from .fields import reais
from .texts import factor

def number(x: Any) -> str:
    return f"{float(x):.2f}".replace(".", ",")


def money(x: Any) -> str:
    return reais(int(Decimal(str(x))))


def _amount(step: Dict[str, Any], show: Callable[[Any], str]) -> str:
    """Um passo em notação de conta: soma, perda, fator ou limite."""
    kind, amount = step["kind"], Decimal(step["amount"])
    if kind == "multiply":
        return f"× {number(amount)}"
    if kind == "add":
        return f"{'−' if amount < 0 else '+'} {show(abs(amount))}"
    return {"base": "", "floor": "no mínimo ", "cap": "no máximo "}[kind] + show(amount)


def _steps(data: Dict[str, Any], show: Callable[[Any], str]) -> SafeString:
    rows = []
    for s in data["steps"]:
        if s["kind"] in ("floor", "cap") and not s["binding"]:
            continue
        inner = _steps(s["detail"], number if s["kind"] == "multiply" else show) if s.get("detail") else ""
        rows.append((_amount(s, show), factor(s["key"]), inner))
    return format_html("<ul>{}</ul>", format_html_join("", "<li><b>{}</b> {}{}</li>", rows))


def explained(ex: Any, show: Callable[[Any], str] = number) -> SafeString:
    """O valor e a conta aberta sob demanda. `show` formata valor e parcelas; fator de multiplicação é sempre número. Limite só aparece quando mudou o resultado (20.3)."""
    data = ex if isinstance(ex, dict) else ex.to_dict()
    return format_html('<details class="calc"><summary>{}</summary>{}</details>', show(data["value"]), _steps(data, show))
