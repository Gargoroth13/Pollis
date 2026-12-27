"""
Compara relatórios de `bot_rehearsal` (arquivos JSON): uma linha por ensaio, com os mesmos números tirados do mesmo jeito. Só lê os arquivos; não interpreta nem recomenda.

Os dias vêm do relógio de cada foto (`assessment.day_of`), nunca da posição dela na lista: um ensaio de 10 dias não tem dia 11. `crisis_day` é o primeiro dia com 10% da população em apuro; os tipos de
crise, a sustentabilidade, os custos públicos e a integridade do ensaio são de `assessment`. São critérios de leitura, não regras do jogo.
"""
from __future__ import annotations

from statistics import mean
from typing import Any, Dict, List, Optional

from . import assessment

LAST_DAYS = 3
KINDS = {"persistent_collapse": "colapso persistente", "systemic_crisis": "crise sistêmica", "temporary_crisis": "crise temporária", "localized_shortage": "desabastecimento localizado", "no_crisis_observed": "sem crise observada"}


def _average(rows: List[Dict[str, Any]], key: str) -> Optional[float]:
    values = [r[key] for r in rows if r.get(key) is not None]
    return round(mean(values), 3) if values else None


def summary(name: str, report: Dict[str, Any]) -> Dict[str, Any]:
    series, p = report["series"], report["parameters"]
    first, last, days = series[0], series[-1], assessment.daily(series)
    outcome, costs, facts = assessment.classify(series), assessment.public_costs(series), assessment.integrity(report)
    need = last.get("need") or {}
    population = last["population"]
    states = last["companies"]["states"]
    behaviour = report["behaviour"][-LAST_DAYS:]
    return {
        "name": name, "bots": report["bots"], "days": facts["days_effective"], "integrity": facts, "seed": p["seed"], "learning": p["learning"], "build": p["build"], "experiment": p["experiment"], "balance": p["balance"], "laws": p.get("laws", {}), "numbers": p.get("numbers", {}),
        "shocks": report["shocks"], "decisions": report["decisions"], "errors": report["errors"], "decisions_per_second": report["decisions_per_second"], "latency_ms": report["latency_ms"],
        "audit_findings": sum(len(v) for v in report["audits"].values()), "vacant_offices": len(report["vacant_offices"]),
        "outcome": outcome, "crisis_day": outcome["first_crisis_day"], "collapse_day": outcome["first_collapse_day"], "kind": outcome["kind"], "sustainable": outcome["sustainable"], "public_costs": costs, "need_at_end": need,
        "no_recovery_at_end": need.get("no_recovery", last["health"].get("stranded")), "public_net_cents": costs["net_cents"], "hospital_stays": last["health"]["stays_total"], "patients": last["health"]["patients"], "most_in_hospital": max(s["health"]["in_hospital"] for s in series),
        "in_hospital_at_end": last["health"]["in_hospital"], "hospital_fed": last["health"]["fed"], "hospital_food_cents": last["health"]["feeding_cost_cents"],
        "bread_per_person_day": round(sum(s["day_production"].get("bread", 0) for s in days) / max(1, sum(s["population"] * s.get("window_days", 1) for s in days)), 2), "food_day_cents_first": days[0]["food"]["day_cost_cents"], "food_day_cents_last": last["food"]["day_cost_cents"],
        "food_coverage_days_last": last["food"]["coverage_days"], "day_wage_median_last": last["day_wage"]["median"], "purchasing_power_days_last": last["food"]["purchasing_power_days"],
        "service_capacity_per_person_last": round(last["shops"].get("service_capacity_yesterday", 0) / population, 2), "service_used_per_person_last": round(last["shops"].get("service_used_yesterday", 0) / population, 2),
        "employed_share": round(last["employed"] / population, 2), "unemployed": last["unemployed"], "founded": last["companies"]["founded_total"], "bankruptcies": last["companies"]["bankruptcies_total"],
        "companies_in_trouble": sum(v for k, v in states.items() if k != "regular"), "companies_operating": sum(states.values()),
        "gini_first": first["wealth"]["gini"], "gini_last": last["wealth"]["gini"], "top10_share_last": last["wealth"]["top10_share"], "mobility": last["mobility_spearman"],
        "player_median_wealth_cents": last["wealth"]["median"], "money_by_kind_first": first["money_by_kind"], "money_by_kind_last": last["money_by_kind"], "open_debt_cents": last["debt"]["open_cents"],
        "kind_label": KINDS[outcome["kind"]], "votes": last["politics"]["votes_total"], "candidacies": last["politics"]["candidacies"],
        "behaviour": {k: _average(behaviour, k) for k in ("eats_when_hungry", "buys_when_out_of_food", "works_when_employed", "applies_when_unemployed", "repeated_refusals", "variety", "mean_reward")},
    }


COLUMNS = (("Ensaio", "name"), ("Bots", "bots"), ("Dias", "days"), ("Leitura", "kind_label"), ("1º dia de crise", "crisis_day"), ("1º dia de colapso", "collapse_day"), ("Internações", "hospital_stays"), ("Máx. internados", "most_in_hospital"), ("Sem recuperação", "no_recovery_at_end"),
           ("Pão/pessoa/dia", "bread_per_person_day"), ("Empresas em apuro", "companies_in_trouble"), ("Falências", "bankruptcies"), ("Gini", "gini_last"), ("Auditorias", "audit_findings"))


def table(rows: List[Dict[str, Any]]) -> str:
    """Tabela em Markdown; `—` é ausência (não aconteceu ou não se mede), nunca zero."""
    show = lambda v: "—" if v is None else str(v).replace(".", ",") if isinstance(v, float) else str(v)                       # noqa: E731
    lines = ["| " + " | ".join(t for t, _ in COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    return "\n".join(lines + ["| " + " | ".join(show(r[k]) for _, k in COLUMNS) + " |" for r in rows])
