"""Parâmetros da saúde pública (mandato do GD de 2026-12-27, parte 3) [PROV]."""
from __future__ import annotations

from decimal import Decimal
from typing import List

from companies.params import ProvisionalRow

COPAY_MAX_PERCENT = 50                    # GD 3.1: o Prefeito cobra do paciente de 0% a 50% do custo
DEFAULT_COPAY_PERCENT = 0                 # enquanto o Prefeito não decide: o Município paga tudo
DEFAULT_RESERVE_DAYS, MAX_RESERVE_DAYS = 3, 30
STORAGE_BASE_UNITS = 200                  # unidades de comida que a rede municipal guarda sem hospital construído
STORAGE_PER_HOSPITAL = 1_000              # cada hospital público construído na cidade (obra pública, 10 §18-19)
QOL_MAX_BONUS = Decimal("0.10")           # QoL Base dos moradores quando o Município paga 100% e atende todo mundo (um quarto do melhor apartamento, 10 §7)
WINDOW_DAYS = 7                           # participação, consumo e atendimento: média dos últimos 7 dias
RISK_CRITICAL_DAYS = 1                    # cobertura abaixo disto = risco crítico


def provisional_table() -> List[ProvisionalRow]:
    src = "GD 2026-12-27 (parte 3) [PROV]"
    return [ProvisionalRow("hospital", "copay_max_percent", str(COPAY_MAX_PERCENT), "coparticipação máxima do paciente", src, status="GD"),
            ProvisionalRow("hospital", "default_copay_percent", str(DEFAULT_COPAY_PERCENT), "antes da primeira decisão do Prefeito", src),
            ProvisionalRow("hospital", "reserve_days", f"{DEFAULT_RESERVE_DAYS}; máx. {MAX_RESERVE_DAYS}", "dias de reserva desejados", src),
            ProvisionalRow("hospital", "storage_units", f"{STORAGE_BASE_UNITS} + {STORAGE_PER_HOSPITAL} por hospital", "capacidade física de armazenamento", src),
            ProvisionalRow("hospital", "qol_max_bonus", str(QOL_MAX_BONUS), "× participação efetiva do Município × parte dos internados atendida", src),
            ProvisionalRow("hospital", "window_days", str(WINDOW_DAYS), "janela dos indicadores", src),
            ProvisionalRow("hospital", "risk_critical_days", str(RISK_CRITICAL_DAYS), "cobertura que já é risco crítico", src)]
