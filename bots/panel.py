"""
Painel econômico técnico (GD 2026-12-30, seção 14): lê RELATÓRIOS de ensaio (o JSON de `bot_rehearsal`/`bot_resume` e, se houver, o `diagnostico.json` ao lado) e mostra a economia no tempo, de um ensaio
ou de até quatro lado a lado. É da equipe: fica fora da interface do jogador, não escreve nada e não interpreta — os números são os do relatório.

Os relatórios ficam em `settings.POLIS_REHEARSALS_DIR`. Só se abre arquivo que está na lista: nome vindo do navegador nunca vira caminho.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from django.conf import settings
from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe

from core import charts

from . import assessment, circulation

MOST = 4
Read = Callable[[Dict[str, Any]], Optional[float]]


def _get(*path: str) -> Read:
    def read(shot):
        for key in path:
            shot = shot.get(key) if isinstance(shot, dict) else None
        return None if shot is None or isinstance(shot, (dict, list)) else float(shot)
    return read


def _reais(*path: str) -> Read:
    read = _get(*path)
    return lambda s: None if (v := read(s)) is None else v / 100


def _share(part: Read, whole: Read) -> Read:
    return lambda s: None if (a := part(s)) is None or not (b := whole(s)) else 100 * a / b


def _flow(match: Callable[[list], bool]) -> Read:
    """Reais por dia de jogo do que casa com `match` na janela da foto."""
    return lambda s: None if s.get("flows") is None or not s.get("window_days") else sum(r[4] for r in s["flows"] if match(r)) / 100 / s["window_days"]


def _group(kind: str):
    classes = {n.value for n in circulation.CLASSES[kind]}
    return lambda r: r[2] in classes


governments = lambda s: sum(s["money_by_kind"].get(k, 0) for k in ("union", "state", "municipality")) / 100                                       # noqa: E731
plain = lambda v: f"{v:,.0f}".replace(",", ".")                                                                                                    # noqa: E731
two = lambda v: f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")                                                                # noqa: E731
money = lambda v: "R$ " + (plain(v) if abs(v) >= 100 else two(v))                                                                                 # noqa: E731
percent = lambda v: two(v) + "%"                                                                                                                 # noqa: E731

# grupo → [(chave estável, título, como ler, como mostrar)]
SERIES: Dict[str, List[Tuple[str, str, Read, Callable[[float], str]]]] = {
    "Dinheiro": [("players_money", "Com os jogadores", _reais("money_by_kind", "player"), money), ("companies_money", "Com as empresas", _reais("money_by_kind", "company"), money), ("governments_money", "Com os governos", governments, money),
                 ("union_money", "Com a União", _reais("money_by_kind", "union"), money), ("sink", "No sumidouro", _reais("money_by_kind", "sink"), money), ("circulation", "Movimentado por dia", _flow(lambda r: True), money)],
    "Fluxos por dia": [("work_income", "Salários e remunerações", _flow(_group("work")), money), ("owner_income", "Renda dos Donos", _flow(_group("owner_income")), money), ("taxes", "Impostos", _flow(_group("tax")), money), ("fees", "Taxas (viagem, correio)", _flow(_group("fee")), money),
                       ("trade", "Vendas", _flow(_group("trade")), money), ("public_spending", "Gasto dos governos com o setor privado", lambda s: None if not s.get("window_days") else s["day_public"].get("public_spending", 0) / 100 / s["window_days"], money)],
    "Riqueza": [("median_wealth", "Patrimônio mediano", _reais("wealth", "median"), money), ("gini", "Gini", _get("wealth", "gini"), two), ("top10", "Fatia dos 10% mais ricos", lambda s: None if (v := _get("wealth", "top10_share")(s)) is None else 100 * v, percent), ("mobility", "Mobilidade (1 = ninguém troca de lugar)", _get("mobility_spearman"), two)],
    "Preços e comida": [("bread_paid", "Pão: preço pago", _reais("bread", "paid_cents"), money), ("bread_reference", "Pão: referência", _reais("bread", "reference_cents"), money), ("food_day", "Um dia de comida", _reais("food", "day_cost_cents"), money),
                        ("purchasing_power", "Dias de comida que a renda mediana do dia compra", _get("food", "purchasing_power_days"), two), ("food_coverage", "Dias de comida em estoque", _get("food", "coverage_days"), two),
                        ("food_made", "Comida feita ÷ necessária (%)", _share(_get("food_balance", "produced_points"), _get("food_balance", "needed_points")), percent)],
    "Trabalho": [("employed", "Empregados (%)", _share(_get("employed"), _get("population")), percent), ("day_wage", "Salário mediano do dia", _reais("day_wage", "median"), money), ("service", "Vendas ÷ capacidade das lojas (%)", _share(_get("shops", "service_used_yesterday"), _get("shops", "service_capacity_yesterday")), percent)],
    "Empresas": [("companies", "Em operação", lambda s: float(sum(s["companies"]["states"].values())), plain), ("in_trouble", "Em apuro", lambda s: float(sum(v for k, v in s["companies"]["states"].items() if k != "regular")), plain), ("founded", "Fundadas (acumulado)", _get("companies", "founded_total"), plain),
                 ("bankruptcies", "Falências (acumulado)", _get("companies", "bankruptcies_total"), plain), ("hhi", "Concentração das vendas (HHI)", _get("companies", "sales_hhi"), two)],
    "Vida pública": [("in_hospital", "Internados (%)", _share(_get("health", "in_hospital"), _get("population")), percent), ("open_debt", "Dívida em aberto", _reais("debt", "open_cents"), money), ("voters", "Pessoas que já votaram", _get("politics", "voters"), plain), ("office_holders", "Ocupantes de cargo", _get("politics", "office_holders"), plain)]}


# --- arquivos -----------------------------------------------------------------------------------------------------------------------------------------------

def folder() -> Optional[Path]:
    path = getattr(settings, "POLIS_REHEARSALS_DIR", None)
    return Path(path) if path and Path(path).is_dir() else None


def names() -> List[str]:
    base = folder()
    return [] if base is None else sorted(p.stem for p in base.glob("*.json") if not p.name.endswith(".diag.json"))


def load(name: str) -> Optional[Dict[str, Any]]:
    if name not in names():
        return None
    report = json.loads((folder() / f"{name}.json").read_text(encoding="utf-8"))
    extra = folder() / f"{name}.diag.json"
    report["diagnosis"] = json.loads(extra.read_text(encoding="utf-8")) if extra.exists() else None
    return report


# --- tabelas e gráficos ----------------------------------------------------------------------------------------------------------------------------------------

def rows(report: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Uma linha por dia, uma coluna por indicador; vazio = não medido."""
    out = []
    for shot in assessment.daily(report["series"]):
        out.append({"day": shot["day"], **{key: None if (v := _safe(read, shot)) is None else round(v, 4) for group in SERIES.values() for key, _, read, _ in group}})
    return out


def _safe(read: Read, shot: Dict[str, Any]) -> Optional[float]:
    """Relatório antigo não tem todas as medidas: a que falta fica vazia."""
    try:
        return read(shot)
    except (KeyError, TypeError, AttributeError):
        return None


def to_csv(reports: Dict[str, Dict[str, Any]]) -> str:
    out = io.StringIO()
    columns = ["rehearsal", "day", *(key for group in SERIES.values() for key, *_ in group)]
    writer = csv.DictWriter(out, fieldnames=columns)
    writer.writeheader()
    for name, report in reports.items():
        writer.writerows({"rehearsal": name, **r} for r in rows(report))
    return out.getvalue()


def lines(title: str, many: Sequence[Tuple[str, Sequence[Tuple[int, Optional[float]]]]], show: Callable[[float], str]) -> SafeString:
    """Uma escala, uma linha por ensaio, na ordem pedida (a cor é do ensaio, em todos os gráficos). O valor aparece ao passar o mouse."""
    values = [v for _, points in many for _, v in points if v is not None]
    top, last = charts._nice(max(values, default=0)), max((d for _, points in many for d, _ in points), default=1)
    low = min(0.0, min(values, default=0.0))
    plot, wide = charts.H - charts.TOP - charts.BOTTOM, charts.W - charts.LEFT - 8
    x, y = (lambda d: charts.LEFT + wide * d / max(1, last)), (lambda v: charts.H - charts.BOTTOM - plot * (v - low) / ((top - low) or 1))
    body = []
    for i, (name, points) in enumerate(many):
        run: List[str] = []
        for d, v in [*points, (0, None)]:
            if v is None:
                if len(run) > 1:
                    body.append(f'<path class="line s{i}" d="M{"L".join(run)}"/>')
                run = []
            else:
                run.append(f"{x(d):.1f} {y(v):.1f}")
        body += [f'<g class="hit"><circle cx="{x(d):.1f}" cy="{y(v):.1f}" r="7" fill="transparent"/><title>{escape(name)}, dia {d}: {escape(show(v))}</title></g>' for d, v in points if v is not None]
    grid = []
    for part in (0, 0.5, 1):
        value = low + (top - low) * part
        grid.append(f'<line x1="{charts.LEFT}" x2="{charts.W}" y1="{y(value):.1f}" y2="{y(value):.1f}" class="grid"/><text x="{charts.LEFT - 8}" y="{y(value) + 4:.1f}" text-anchor="end">{escape(charts._axis(show(value)))}</text>')
    ticks = [f'<text x="{x(d):.1f}" y="{charts.H - 6}" text-anchor="{a}">dia {d}</text>' for d, a in ((0, "start"), (last // 2, "middle"), (last, "end"))]
    return mark_safe(f'<svg class="chart" viewBox="0 0 {charts.W} {charts.H}" role="img" aria-label="{escape(title)}">{"".join(grid)}{"".join(body)}{"".join(ticks)}</svg>')


def view(reports: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    tables = {name: rows(r) for name, r in reports.items()}
    groups = []
    for group, items in SERIES.items():
        shown = []
        for key, title, _, show in items:
            many = [(name, [(r["day"], r[key]) for r in t]) for name, t in tables.items()]
            if any(v is not None for _, points in many for _, v in points):
                ends = [(name, next((show(v) for _, v in reversed(points) if v is not None), "—")) for name, points in many]
                shown.append({"key": key, "title": title, "svg": lines(title, many, show), "ends": ends})
        groups.append({"name": group, "charts": shown})
    summary = []
    for name, r in reports.items():
        facts, outcome, books = assessment.integrity(r), assessment.classify(r["series"]), r.get("reconciliation") or circulation.reconcile(r["series"])
        summary.append({"ensaio": name, "Bots": facts["population_effective"], "dias": facts["days_effective"], "semente": facts["seed"], "aprende": "sim" if facts["learning"] else "não", "crise": outcome["kind"], "1º dia de crise": outcome["first_crisis_day"] or "—",
                        "sustentável": {True: "sim", False: "não", None: "não medido"}[outcome["sustainable"]], "contas": "fecham" if books["measured"] and not books["problems"] else "não medido" if not books["measured"] else f"{len(books['problems'])} diferenças",
                        "erros": r["errors"], "código": ((r.get("code") or {}).get("commit") or "—")[:7]})
    return {"names": list(reports), "groups": groups, "summary": summary, "diagnosis": {name: digest(r["diagnosis"]) for name, r in reports.items() if r.get("diagnosis")}}


def digest(d: Dict[str, Any]) -> Dict[str, Any]:
    """O diagnóstico em tabelas curtas, em reais."""
    r = lambda c: None if c is None else round(c / 100, 2)                                                                                                    # noqa: E731
    return {"Quem recebeu e quem pagou": [{"setor": k, "entrou": r(v["in"]), "saiu": r(v["out"]), "ficou": r(v["kept"]), "dentro do setor": r(v["inside"])} for k, v in d["money_by_sector"].items()],
            "Empresas por setor": [{"setor": k, "empresas": v["companies"], "receita": r(v["revenue"]), "material": r(v["material_sold"]), "salários": r(v["wages"]), "lucro": r(v["net_profit"]), "distribuído": r(v["profit_distributed"]), "caixa": r(v["cash"]), "margem": v["operating_margin"]} for k, v in d["sectors"].items()],
            "Governos": [{"governo": f"{g['level']} {g['territory'] or ''}", "dotação": r(g["granted"]), "arrecadou": r(g["own_revenue"]), "recebeu": r(g["transfers_in"]), "repassou": r(g["transfers_out"]), "gastou": r(g["spent_outside"]), "caixa": r(g["balance"]), "repasses": g["transfers"]} for g in d["governments"]],
            "Pessoas por papel": [{"papel": k, "pessoas": v["people"], "patrimônio mediano": r(v["median_full_net_worth"]), "caixa mediano": r(v["median_cash"]), **{f"renda: {i}": r(x) for i, x in v["income"].items()}} for k, v in d["roles"].items()],
            "Trabalho por semana": [{"dias": f"{w['from_day']}–{w['to_day']}", "Trabalhar": w["works"], "por pessoa e dia": w["works_per_person_day"], "quem recebeu": w["paid_people"], "salários": r(w["wages_cents"]), "gasto nas lojas": r(w["food_spending_cents"]),
                                     "salários ÷ gasto": w["wages_to_food"], **{f"rende ({k})": v["units_per_work"] for k, v in w["sectors"].items()}} for w in d.get("labour", [])],
            "O pão por semana": [{"dias": f"{w['from_day']}–{w['to_day']}", "preço": r(w["final"]["final_price"]), **{n: r(w["final"].get(k)) for n, k in (("imposto", "tax"), ("salários", "wages"), ("Dono", "owner_salary"), ("sobra", "margin"))}} for w in d["bread"]]}
