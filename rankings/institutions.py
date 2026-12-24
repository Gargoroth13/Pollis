"""
Rankings de empresas e escolas (design/14 §14.3.2, §14.3.3, §14.3.6, §14.3.8, §14.4.2). Só LÊ os registros dos sistemas donos (14.2, 14.7).

  - Maior empresa: estrelas; empate → funcionários. Só empresas que operam (a falida em liquidação ou arquivada não "existe no momento").
  - Maior empregador: o PROPRIETÁRIO, somando os funcionários de todas as empresas dele. O §14.3.6 admite "jogador ou empresa": por empresa o ranking
    repetiria o critério de desempate de "Maior empresa", e listar os dois contaria o mesmo funcionário duas vezes.
  - Maior produção: os produtos têm unidades diferentes e não podem ser somados às cegas (14.3.3). A unidade agregável é a produção a PREÇO-BASE do
    catálogo (unidades × preço-base, centavos): existe para todo produto e não oscila com o mercado. Conta o que foi produzido, não o vendido. Janela dos
    últimos 14 dias de competência fechados, como a do maior contribuinte (14.6: a mesma para todos).
  - Melhor escola: a qualidade do dia, calculada pelo sistema de Escolas; nenhuma pontuação própria.
  - Maior empresa já alcançada: estrelas e, no empate, o PICO de funcionários, refeito da trilha de contratações e saídas na varredura diária.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional

from django.db.models import Count, Q, Sum

from catalog.models import Product
from companies.constants import CompanyStatus, EventKind, PositionKind, PositionStatus, StockOperation
from companies.models import Company, Position, PositionEvent, StockMovement
from core import clock as game_clock
from ledger.money import competence_day_of, from_reais
from market.rollup import day_bounds
from schools.models import QualityDay

from . import params
from .constants import ENTITY_COMPANY, ENTITY_PLAYER, ENTITY_SCHOOL, Cat

_EMPLOYED = Q(positions__status=PositionStatus.FILLED.value) & ~Q(positions__kind=PositionKind.OWNER.value)


def _now(at: Optional[int]) -> int:
    return game_clock.now() if at is None else at


def biggest_company_rows(limit: Optional[int] = None, at: Optional[int] = None) -> List[Dict[str, Any]]:
    from .live import _limit, assign_ranks
    rows = Company.objects.filter(status=CompanyStatus.OPERATING.value).annotate(n=Count("positions", filter=_EMPLOYED)).order_by("-stars", "-n", "pk")[:_limit(limit)]
    return assign_ranks([{"entity_type": ENTITY_COMPANY, "entity_id": c.pk, "name": c.name, "value": [c.stars, c.n],
                          "detail": {"stars": c.stars, "employees": c.n, "type": c.type}} for c in rows])


def biggest_employer_rows(limit: Optional[int] = None, at: Optional[int] = None) -> List[Dict[str, Any]]:
    from .live import _limit, _player_names, assign_ranks
    owners = dict(Position.objects.filter(kind=PositionKind.OWNER.value, company__status=CompanyStatus.OPERATING.value).values_list("company_id", "holder_id"))
    totals: Dict[int, int] = defaultdict(int)
    companies: Dict[int, List[int]] = defaultdict(list)
    for r in Position.objects.filter(status=PositionStatus.FILLED.value).exclude(kind=PositionKind.OWNER.value).order_by().values("company_id").annotate(n=Count("id")):
        owner = owners.get(r["company_id"])
        if owner is not None:
            totals[owner] += r["n"]
            companies[owner].append(r["company_id"])
    top = sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))[:_limit(limit)]
    names = _player_names(p for p, _ in top)
    return assign_ranks([{"entity_type": ENTITY_PLAYER, "entity_id": p, "name": names.get(p, f"jogador #{p}"), "value": n,
                          "detail": {"employees": n, "companies": sorted(companies[p])}} for p, n in top])


def production_window(at: int) -> Dict[str, int]:
    today = competence_day_of(at)
    return {"first_day": today - params.PRODUCTION_WINDOW_DAYS, "last_day": today - 1, "days": params.PRODUCTION_WINDOW_DAYS}


def production_rows(limit: Optional[int] = None, at: Optional[int] = None) -> List[Dict[str, Any]]:
    from .live import _limit, assign_ranks
    w = production_window(_now(at))
    start, end = day_bounds(w["first_day"])[0], day_bounds(w["last_day"])[1]
    prices = {pk: from_reais(price) for pk, price in Product.objects.filter(base_price__isnull=False).values_list("pk", "base_price")}
    totals: Dict[int, int] = defaultdict(int)
    units: Dict[int, Dict[str, int]] = defaultdict(dict)
    unpriced: Dict[int, List[str]] = defaultdict(list)
    made = StockMovement.objects.filter(operation=StockOperation.PRODUCTION.value, at__gte=start, at__lt=end).order_by()
    for r in made.values("company_id", "product_id", "product__key").annotate(q=Sum("delta")):
        units[r["company_id"]][r["product__key"]] = r["q"]
        if r["product_id"] in prices:
            totals[r["company_id"]] += prices[r["product_id"]] * r["q"]
        else:
            unpriced[r["company_id"]].append(r["product__key"])                  # preço não especificado ≠ 0: fica à vista, não é somado
    top = sorted(((c, v) for c, v in totals.items() if v > 0), key=lambda kv: (-kv[1], kv[0]))[:_limit(limit)]
    names = dict(Company.objects.filter(pk__in=[c for c, _ in top]).values_list("pk", "name"))
    return assign_ranks([{"entity_type": ENTITY_COMPANY, "entity_id": c, "name": names[c], "value": v,
                          "detail": {"window": w, "units": dict(sorted(units[c].items())), "unit": "preço-base do catálogo", "unpriced": sorted(unpriced[c])}}
                         for c, v in top])


def best_school_rows(limit: Optional[int] = None, at: Optional[int] = None) -> List[Dict[str, Any]]:
    from .live import _limit, assign_ranks, entity_name
    day = competence_day_of(_now(at))
    rows = QualityDay.objects.filter(day=day).order_by("-quality", "school_id")[:_limit(limit)]
    return assign_ranks([{"entity_type": ENTITY_SCHOOL, "entity_id": q.school_id, "name": entity_name(ENTITY_SCHOOL, q.school_id), "value": q.quality,
                          "detail": {"day": q.day, "base_quality": q.base_quality, "teacher_bonus": q.teacher_bonus, "explained": q.explained}} for q in rows])


# --- recorde de maior empresa (14.4.2) ----------------------------------------------------------------------------------------

_JOINED, _LEFT = {EventKind.HIRED.value}, {EventKind.RESIGNED.value, EventKind.DISMISSED.value}


def employee_peak(company_id: int) -> Dict[str, Optional[int]]:
    """Maior nº simultâneo de funcionários que a empresa já teve e quando o atingiu, refeito da trilha imutável."""
    now = peak = 0
    reached = None
    for kind, at in PositionEvent.objects.filter(company_id=company_id, kind__in=_JOINED | _LEFT).order_by("id").values_list("kind", "at"):
        now += 1 if kind in _JOINED else -1
        if now > peak:
            peak, reached = now, at
    return {"employees": peak, "at": reached}


def check_company_record(company_id: int, at: int):
    from . import records
    company = Company.objects.get(pk=company_id)
    peak = employee_peak(company_id)
    reached = max(company.founded_at, peak["at"] or 0)

    def better(rec) -> bool:
        return (company.stars, peak["employees"]) > (rec.value, rec.metadata.get("peak_employees", 0))

    fields = {"entity_type": ENTITY_COMPANY, "entity_id": company_id, "value": company.stars,
              "metadata": {"stars": company.stars, "peak_employees": peak["employees"], "peak_at": peak["at"], "name": company.name}}
    return records._offer(Cat.COMPANY_RECORD, fields, better, reached)


def sweep_company_record(at: int):
    """Varredura diária: só quem pode bater o recorde é refeito (estrela maior, ou igual com contratação desde a última varredura)."""
    from . import records
    rec = records.current(Cat.COMPANY_RECORD)
    candidates = Company.objects.order_by("-stars", "pk")
    if rec is not None:
        hired = PositionEvent.objects.filter(kind=EventKind.HIRED.value, at__gte=at - 2 * 86_400).values("company_id")
        candidates = candidates.filter(Q(stars__gt=rec.value) | Q(stars=rec.value, pk__in=hired))
    outcome = None
    for company_id in candidates.values_list("pk", flat=True):
        outcome = check_company_record(company_id, at)
    return outcome


def register_namers() -> None:
    from schools.models import School
    from .live import register_entity_namer
    register_entity_namer(ENTITY_COMPANY, lambda pk: Company.objects.filter(pk=pk).values_list("name", flat=True).first())
    register_entity_namer(ENTITY_SCHOOL, lambda pk: School.objects.filter(pk=pk).values_list("name", flat=True).first())


def biggest_organization_rows(limit: Optional[int] = None, at: Optional[int] = None) -> List[Dict[str, Any]]:
    from military.services import organization_rows
    from .constants import ENTITY_ORGANIZATION
    from .live import _limit, assign_ranks
    return assign_ranks([{"entity_type": ENTITY_ORGANIZATION, "entity_id": r["pk"], "name": r["name"], "value": r["n"], "detail": {"members": r["n"]}}
                         for r in organization_rows()[:_limit(limit)]])
