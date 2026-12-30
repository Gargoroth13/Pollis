"""
Leitura de um ensaio (mandato do GD de 2026-12-27, seção 5): dias contados pelo relógio, tipos de crise e custos públicos. Só lê a série de fotos do relatório.

  DIA N        o instante `at` da foto, contado do começo do ensaio: (N−1, N]. A foto inicial é o dia 0 e nunca conta como dia vivido. Vale para relatórios antigos: usa só `at`.
  APURO        parte da população hospitalizada ou sem saída naquele dia: `max(internados, sem_recuperacao) ÷ população`.
  CRISE        apuro ≥ 10%.  COLAPSO: apuro ≥ 25%.

Classificação (`classify`), da mais grave para a mais leve:
  persistent_collapse   colapso nos últimos 7 dias seguidos, ou nos dias todos desde que começou quando faltavam menos de 7 e o ensaio terminou nele com alguém sem recuperação
  systemic_crisis       crise por 3 dias seguidos ou mais que continuava no fim, ou crise que voltou depois de uma melhora e continuava no fim
  temporary_crisis      houve crise, e os últimos 3 dias já foram normais
  localized_shortage    nenhuma crise nacional, mas alguma cidade passou 2 dias seguidos com 25% ou mais dos moradores sem comida ao alcance
  no_crisis_observed    nada disso. NÃO quer dizer sustentável: `sustainable` só é verdadeiro com pelo menos `MIN_DAYS` dias, produção de comida que cobre o consumo no último terço,
                        riqueza mediana que não caiu no último terço e menos de 20% das empresas em apuro. Faltando medida, é None.
Limiares são critério de leitura, não regra do jogo.
"""
from __future__ import annotations

from math import ceil
from typing import Any, Dict, List, Optional

DAY = 86_400
CRISIS_SHARE, COLLAPSE_SHARE, LOCAL_SHARE, TROUBLED_COMPANIES = 0.10, 0.25, 0.25, 0.20
PERSISTENT_DAYS, SYSTEMIC_DAYS, CALM_DAYS, LOCAL_DAYS, MIN_DAYS = 7, 3, 3, 2, 30


def day_of(shot: Dict[str, Any], started_at: int) -> int:
    """Em que dia do ensaio a foto cai. Uma tolerância de um minuto: a foto tirada na virada é do dia que acabou."""
    return max(0, ceil((shot["at"] - started_at - 60) / DAY))


def daily(series: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Uma foto por dia vivido (a última de cada dia), com `day`. Fotos do primeiro instante ficam de fora."""
    if not series:
        return []
    started = series[0]["at"]
    by_day = {day_of(s, started): s for s in series[1:]}
    return [{**s, "day": d} for d, s in sorted(by_day.items()) if d > 0]


def distress(shot: Dict[str, Any]) -> float:
    health, need = shot["health"], shot.get("need") or {}
    return round(max(health["in_hospital"], need.get("no_recovery", health.get("stranded", 0))) / max(1, shot["population"]), 4)


def _streak(flags: List[bool]) -> int:
    """Quantos dias seguidos, contando do fim."""
    n = 0
    for f in reversed(flags):
        if not f:
            break
        n += 1
    return n


def _longest(flags: List[bool]) -> int:
    best = n = 0
    for f in flags:
        n = n + 1 if f else 0
        best = max(best, n)
    return best


def _local(days: List[Dict[str, Any]]) -> List[str]:
    """Cidades que passaram `LOCAL_DAYS` dias seguidos com muita gente sem comida ao alcance."""
    names = sorted({c for d in days for c in (d.get("cities") or {})})
    short = lambda d, c: (row := (d.get("cities") or {}).get(c)) is not None and row["residents"] > 0 and row["without_food_in_reach"] / row["residents"] >= LOCAL_SHARE                       # noqa: E731
    return [c for c in names if _longest([short(d, c) for d in days]) >= LOCAL_DAYS]


def classify(series: List[Dict[str, Any]]) -> Dict[str, Any]:
    days = daily(series)
    share = [distress(d) for d in days]
    crisis, collapse = [x >= CRISIS_SHARE for x in share], [x >= COLLAPSE_SHARE for x in share]
    running, deep = _streak(crisis), _streak(collapse)
    stuck = bool(days) and ((days[-1].get("need") or {}).get("no_recovery", days[-1]["health"].get("stranded", 0)) > 0)
    relapsed = any(crisis) and bool(running) and running < sum(crisis)
    local = _local(days)
    if deep >= PERSISTENT_DAYS or (deep and deep == sum(collapse) and deep == running and stuck and deep >= SYSTEMIC_DAYS):
        kind = "persistent_collapse"
    elif running >= SYSTEMIC_DAYS or (running and relapsed):
        kind = "systemic_crisis"
    elif any(crisis):
        kind = "temporary_crisis" if running == 0 and len(days) >= CALM_DAYS and not any(crisis[-CALM_DAYS:]) else "systemic_crisis" if running else "temporary_crisis"
    else:
        kind = "localized_shortage" if local else "no_crisis_observed"
    first = lambda flags: next((d["day"] for d, f in zip(days, flags) if f), None)                                                                                    # noqa: E731
    return {"kind": kind, "first_crisis_day": first(crisis), "first_collapse_day": first(collapse), "crisis_days": sum(crisis), "longest_crisis_days": _longest(crisis), "worst_share": max(share, default=None),
            "cities_with_shortage": local, "days_observed": len(days), **sustainability(days, kind)}


def sustainability(days: List[Dict[str, Any]], kind: str) -> Dict[str, Any]:
    """Nunca por ausência de erro técnico: cada condição é medida, e a que falta medir deixa a resposta em aberto."""
    last = days[-max(1, len(days) // 3):]
    if not days:
        return {"sustainable": None, "conditions": {}}
    balance = [d.get("food_balance") for d in last]
    wealth = [d["wealth"]["median"] for d in last]
    states = days[-1]["companies"]["states"]
    troubled = sum(v for k, v in states.items() if k != "regular") / max(1, sum(states.values()))
    checks = {"long_enough": len(days) >= MIN_DAYS, "no_crisis": kind in ("no_crisis_observed", "localized_shortage"),
              "food_covers_consumption": None if any(b is None or b.get("produced_points") is None for b in balance) else sum(b["produced_points"] for b in balance) >= sum(b["needed_points"] for b in balance),
              "median_wealth_holds": wealth[-1] >= wealth[0], "companies_healthy": troubled < TROUBLED_COMPANIES}
    known = [v for v in checks.values() if v is not None]
    return {"sustainable": False if False in known else None if None in checks.values() else True, "conditions": checks}


def public_costs(series: List[Dict[str, Any]]) -> Dict[str, Any]:
    """5.4: o que os governos gastaram com gente e empresas, o que voltou (pacientes e ressarcimento entre governos) e o líquido. O ressarcimento entre governos não é custo do conjunto: aparece à parte."""
    # TODAS as janelas entram: `daily` guarda uma foto por dia, e um ensaio que termina perto da virada tem duas no último. A que ficava de fora sumia com R$ 7.546,20 do ensaio de 90 dias (auditoria do GD, 2026-12-30).
    rows = [s["day_public"] for s in series[1:]]
    total = lambda key: sum(int(r.get(key, 0)) for r in rows)                                                                                                            # noqa: E731
    gross, paid_back = total("public_spending"), total("patient_payments")
    return {"gross_cents": gross, "refunds_from_people_cents": paid_back, "net_cents": gross - paid_back, "between_governments_cents": total("reimbursements"), "tax_cents": total("tax"), "revenue_cents": total("public_revenue"),
            "hospital_food_cents": series[-1]["health"]["feeding_cost_cents"] if series else 0}


def integrity(report: Dict[str, Any]) -> Dict[str, Any]:
    """O que de fato aconteceu no ensaio, para nunca ler o pedido como se fosse o feito."""
    p, series = report.get("parameters") or {}, report["series"]
    effective = round((series[-1]["at"] - series[0]["at"]) / DAY, 2)
    audits = report.get("audits") or {}
    return {"population_target": p.get("bots"), "population_effective": series[-1]["population"], "days_requested": p.get("days"), "days_effective": effective, "seed": p.get("seed"),
            "experimental": report.get("experimental") or p.get("experiment") or {}, "balance_changes": p.get("balance") or {}, "scenario_changes": p.get("build"), "learning": p.get("learning"),
            "interrupted": report.get("interrupted"), "errors": report["errors"], "shocks": len(report.get("shocks") or []), "audits_completed": sorted(audits), "audits_with_findings": sorted(k for k, v in audits.items() if v),
            "complete": report.get("interrupted") is None and p.get("days") is not None and abs(effective - float(p["days"])) < 0.05}
