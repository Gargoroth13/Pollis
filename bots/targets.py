"""
Candidatos a ALVO de cada ação que exige um (21 §21.20-21.21). O modelo escolhe a ação e, entre estes candidatos, o alvo.

Só entra aqui o que um jogador veria na interface (21 §21.17): o mural, as eleições, os leilões e anúncios abertos, o catálogo, as leis, as empresas visíveis e o que
é DELE (empresas, contratos, candidaturas, inventário, propriedades). Nada de saldo, inventário ou intenção de outro jogador. A lista é um recorte sorteado com o
gerador do Bot (reproduzível), não uma busca do melhor alvo; quem valida é o Action Registry, com a mesma regra do jogador.
"""
from __future__ import annotations

import functools
import random
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional

from django.db.models import Q

from budget import bonds, debt, params as budget_params
from budget.constants import Level
from budget.fiscal import account_of
from budget.models import Bond
from catalog import services as catalog
from catalog.constants import Channel
from catalog.models import Product
from companies import architects, delegation, jobs, params as company_params, production, profit, services as companies, stock
from companies.constants import ApplicationStatus, CompanyStatus, CompanyType, PositionKind, PositionStatus
from companies.models import Application, Company, CompanyAdministrator, Position, ProductionLine, StockItem
from contracts.models import Contract
from core.prepared import prepared
from core import clock as game_clock
from geography.models import City, Lot
from insolvency import services as insolvency
from inventory.auto import settings_of
from inventory.basket import edible_keys
from inventory.models import InventoryItem
from ledger import services as ledger
from ledger.money import competence_day_of
from hospital import policy as hospital
from legislation import catalog as laws_catalog, laws
from legislation.models import Proposal, Suggestion
from market import pricing, orders, search, subsidy
from market.models import Offer
from messaging import services as messaging
from messaging.models import Block, Message
from military import operations, params as military_params, services as military, supply
from military.constants import Facility
from military.models import Barracks, JoinRequest, Membership, Militia, Operation, Requisition, Soldier
from players import registry
from players.models import Player
from politics import provisional, rules as politics_rules, seats as politics_seats, services as politics_services
from politics.constants import Office
from politics.models import Candidacy, Election
from properties import params as property_params, rent
from properties.models import Auction, CompanyLocation, Listing, LotTitle, RentListing, Unit
from schools import expansion, materials, params as school_params, private, staff as school_staff, university
from procurement import services as procurement
from procurement.params import BUYS, HOSPITAL_FOODS
from procurement.services import stock_of
from schools.materials import max_materials
from schools.models import School, StaffApplication, StaffPosition
from schools.services import current_enrollment
from travel import services as travel
from travel.models import Journey, PlayerLocation
from works import services as works
from works.models import PublicWork

from . import business, firm, purpose, tuning, ventures
from .constants import Goal
from .seeds import derive_seed, rng_for

MAX_CANDIDATES = 6
ORDER_SHARE = 0.25                                     # parte do dinheiro que pode ficar presa em ordens de compra: o resto paga salários, estoque e comida
FULL_PANTRY = 8                                        # com ~3 dias de comida em casa, não compra mais: estocar 50 pães deixava o vizinho sem
SWITCH_WORKING_LINE = 0.001                            # heurística auxiliar (21 §21.59): trocar o que já funciona é raro, não proibido (empresa parada pode trocar sempre)
FOLLOW_SHORTAGE = 0.8                                  # com que frequência quem vai escolher um produto olha primeiro o que falta no Mercado
_SALARIES = (1_000, 2_000, 4_000)                      # centavos por Trabalhar: ofertas de partida; o Bot aprende quais atraem e quais quebram a empresa


@prepared
def _owned_companies(player_id):
    return Company.objects.filter(positions__holder_id=player_id, positions__kind=PositionKind.OWNER.value, status=CompanyStatus.OPERATING.value).order_by("pk")


@dataclass
class View:
    """O que o próprio jogador sabe e que vários enumeradores usam. Uma instância por decisão."""
    player_id: int
    rng: random.Random
    now: int
    personality: Optional[str] = None                 # do próprio Bot
    goal: Optional[str] = None

    def __post_init__(self):
        self.day = competence_day_of(self.now)
        self.money = ledger.available_of(ledger.player_account(self.player_id).pk)
        self.owned = _owned_companies(self.player_id)
        run = delegation.companies_run_by(self.player_id)                                    # as que administra em nome do Dono
        self.companies = self.owned if not run else [*self.owned, *Company.objects.filter(pk__in=run, status=CompanyStatus.OPERATING.value).order_by("pk")]
        self.mandate = politics_rules.mandate_of(self.player_id)

    @functools.cached_property
    def spare(self) -> int:
        """O que sobra depois de guardar `RESERVE_DAYS` dias da comida mais barata à venda: é com isto que se compra o que pode esperar. Planejamento de qualquer jogador prudente."""
        return max(0, self.money - purpose.day_of_food() * tuning.RESERVE_DAYS)

    @property
    def boss(self) -> bool:
        return bool(self.owned)

    def pick(self, items, k: int = MAX_CANDIDATES) -> List[Any]:
        items = list(items)
        return items if len(items) <= k else self.rng.sample(items, k)

    def cash(self, company: Company) -> int:
        return ledger.available_of(companies.company_account(company.pk).pk)

    def parties(self) -> List[Dict[str, Any]]:
        return [{"kind": "player", "id": self.player_id}] + [{"kind": "company", "id": c.pk} for c in self.companies]


Enumerator = Callable[[View], List[Any]]
ENUMERATORS: Dict[str, Enumerator] = {}


def _for(action_id: str):
    def add(fn: Enumerator) -> Enumerator:
        ENUMERATORS[action_id] = fn
        return fn
    return add


def candidates(player_id: int, action_id: str, rng: random.Random, view: View = None) -> List[Any]:
    """Alvos que a regra do jogo ACEITA agora (conferidos pelo registro, só leitura). Vazio = a ação existe, mas não há alvo útil para este jogador."""
    fn = ENUMERATORS.get(action_id)
    if fn is None:
        return []
    view = view or View(player_id, rng, game_clock.now())
    return registry.accepted_targets(player_id, action_id, view.pick(fn(view)))


def _share(amount: int, *percents: int) -> List[int]:
    return [v for v in dict.fromkeys(amount * p // 100 for p in percents) if v > 0]


# --- vida pessoal ------------------------------------------------------------------------------------------------------------------

@_for("travel")
def _travel(v):
    """Alguns lugares quaisquer e as sedes dos governos com inscrição de candidatura aberta (é preciso estar lá, 06.5): informação pública."""
    if purpose.on():
        return _useful_trips(v)
    seats = {politics_seats.seat_of(Office(o), t) for o, t in Election.objects.filter(status="registration", registration_ends_at__gt=v.now).values_list("office", "territory")}
    return v.pick(sorted(seats - {None}), 3) + v.pick(Lot.objects.order_by("pk").values_list("pk", flat=True), 3)


def _useful_trips(v) -> List[int]:
    """A sede onde só falta a presença para a pessoa se candidatar; e, para quem é curioso, um bairro aonde nunca foi, de vez em quando, se a passagem é troco (até 1% do que sobra)."""
    out = set()
    if politics_rules.open_candidacy(v.player_id) is None and v.mandate is None:
        for pk, office, territory in Election.objects.filter(status="registration", registration_ends_at__gt=v.now).values_list("pk", "office", "territory"):
            refusal = politics_services.candidacy_refusal(v.player_id, {"election": pk}, v.now)
            if refusal is not None and refusal.code == "NOT_AT_GOVERNMENT_SEAT":
                out.add(politics_seats.seat_of(Office(office), territory))
    trips = sorted(out - {None})
    if not trips and purpose.curious(v.personality, v.goal) and not Journey.objects.filter(player_id=v.player_id, departed_at__gt=v.now - purpose.TRIP_DAYS * 86_400).exists():
        been = set(Journey.objects.filter(player_id=v.player_id).values_list("destination__neighborhood_id", flat=True))
        new = Lot.objects.exclude(neighborhood_id__in=been).order_by("pk")
        here = PlayerLocation.objects.select_related("lot").filter(player_id=v.player_id).first()
        if here is not None:
            trips = [lot.pk for lot in v.pick(new.exclude(neighborhood_id=here.lot.neighborhood_id), 3) if travel.quote_travel(here.lot, lot).amount * 100 <= v.spare]
    return trips


@_for("consume")
def _consume(v):
    return edible_keys(v.player_id)


@_for("send_item")
def _send_item(v):
    if purpose.on():
        return purpose.gifts(v.player_id, v.personality, v.now)
    items = v.pick(InventoryItem.objects.filter(player_id=v.player_id, quantity__gt=0).values_list("product__key", flat=True), 2)
    others = v.pick(Player.objects.exclude(pk=v.player_id).values_list("pk", flat=True), 2)
    return [{"recipient": o, "product": p, "quantity": 1} for o in others for p in items]


@_for("auto_consumption")
def _auto(v):
    return [] if settings_of(v.player_id).get("enabled") else [{"enabled": True, "preferred": None}]


@_for("enroll_course")
def _enroll_course(v):
    city = university.university_city(v.player_id)
    if purpose.on():
        k = purpose.favourite_course(v.player_id, sorted(set(university.COURSES) - set(university.diplomas_of(v.player_id))))
        price = 0 if k is None else university.price_of(city, k) if city is not None else school_params.COURSE_PRICE_CENTS[k]
        return [{"course": k}] if k is not None and purpose.afford_course(v.goal, v.spare, price) else []
    return [{"course": k} for k in university.COURSES if city is None or university.price_of(city, k) <= v.spare]              # estudar é investimento, mas não com o dinheiro da comida


def _city_schools(v):
    gov = _own_government(v)
    return [] if gov is None or gov[0] is not Level.MUNICIPALITY else v.pick(School.objects.filter(kind="public", neighborhood__city_id=gov[1]).order_by("pk"), 3)


@_for("set_school_budget")
def _school_budget(v):
    """Um orçamento de 30 dias que cabe no caixa: de 5% a 20% dele, por escola, só quando ainda não há um ou o ciclo está no fim do dinheiro."""
    city = _own_city(v)
    if city is None:
        return []
    cash, out = ledger.available_of(account_of(Level.MUNICIPALITY, city).pk), []
    for s in _city_schools(v):
        now = school_staff.budget_view(s.pk, v.now)
        if now["amount_cents"] is None or now["left_cents"] * 10 < now["amount_cents"]:
            out += [{"school": s.pk, "amount_cents": now["spent_cents"] + cash * share // 100} for share in (5, 20) if cash * share // 100 > 0]
    return out


def _graduates(v, courses, k: int = 3) -> List[int]:
    return v.pick(Player.objects.filter(diplomas__course__in=courses).exclude(pk=v.player_id).distinct().order_by("pk").values_list("pk", flat=True), k)


@_for("appoint_director")
def _appoint_director(v):
    return [{"school": s.pk, "player": p, "salary_cents": v.rng.choice(_SALARIES)} for s in _city_schools(v) if school_staff.director_of(s.pk) is None for p in _graduates(v, ("pedagogy", "administration"))]


@_for("set_school_salary")
def _school_salary(v):
    job = school_staff.job_of(v.player_id)
    mine = StaffPosition.objects.filter(school_id=job.school_id, kind="teacher").exclude(status="closed") if job is not None and job.kind == "director" else StaffPosition.objects.none()
    directors = StaffPosition.objects.filter(school__in=[s.pk for s in _city_schools(v)], kind="director", status="filled")
    return [{"position": pk, "salary_cents": c} for pk, now in v.pick([*mine.values_list("pk", "salary"), *directors.values_list("pk", "salary")], 3) for c in _SALARIES if c != now]


@_for("buy_school_materials")
def _school_materials(v):
    job = school_staff.job_of(v.player_id)
    if job is None or job.kind != "director":
        return []
    free = materials.max_materials(job.school.stars) - job.school.materials
    left = school_staff.budget_view(job.school_id, v.now)["left_cents"] or 0
    rows = Offer.objects.filter(status="open", product__key="school_supplies").exclude(company__type="retail").order_by("unit_price_cents", "pk")[:3]
    return [{"school": job.school_id, "offer": o.pk, "quantity": q} for o in rows for q in {min(o.remaining, free, left // o.unit_price_cents)} if q > 0]


def _fair_course(v, course, low, high) -> int:
    """De metade ao dobro do preço de partida do jogo, pela cabeça de quem governa."""
    return min(high, max(low, school_params.COURSE_PRICE_CENTS[course] * rng_for(derive_seed("fair course", v.player_id, course)).randint(5, 20) // 10))


@_for("set_course_price")
def _course_price(v):
    city = _own_city(v)
    if city is None:
        return []
    course = v.rng.choice(sorted(university.COURSES))
    low, high = university.price_bounds()
    now = university.price_of(city, course)
    if purpose.on():                                           # o preço que ESTE prefeito acha justo, sempre o mesmo: perto dele, não mexe
        fair = _fair_course(v, course, low, high)
        return [] if abs(fair - now) * 10 < max(1, now) else [{"city": city, "course": course, "price_cents": fair}]
    return [{"city": city, "course": course, "price_cents": p} for p in sorted({min(high, max(low, now * share // 100)) for share in (70, 130)}) if p != now]


@_for("set_school_tuition")
def _tuition(v):
    out = []
    for c in v.companies:
        school = private.school_of(c.pk) if c.type == CompanyType.SCHOOL.value else None
        if school is not None:
            now = private.tuition_of(school.pk)
            out += [{"school": school.pk, "daily_cents": p} for p in ((500, 1_000, 2_000) if now is None else (now * 8 // 10, now * 12 // 10)) if p > 0]
    return out


@_for("supply_private_school")
def _supply_private(v):
    out = []
    for c in v.companies:
        school = private.school_of(c.pk) if c.type == CompanyType.SCHOOL.value else None
        units = 0 if school is None else min(stock.quantity_of(c.pk, "school_supplies"), materials.max_materials(school.stars) - school.materials)
        if units > 0:
            out.append({"school": school.pk, "quantity": units})
    return out


@_for("open_school_expansion")
def _open_expansion(v):
    mine = [s for s in (private.school_of(c.pk) for c in v.companies if c.type == CompanyType.SCHOOL.value) if s is not None]
    return [{"school": s.pk, "price_cents": int(works.price_ceiling(expansion.project_key(s.stars + 1)).value) * share // 100} for s in (*_city_schools(v), *mine) if s.stars < 5 for share in (80, 100)]


@_for("cancel_school_expansion")
def _cancel_expansion(v):
    return [{"expansion": r["expansion"]} for r in expansion.listing(20) if r["status"] in ("open", "building")] if v.mandate is not None or v.companies else []


@_for("take_school_expansion")
def _take_expansion(v):
    builders = [c for c in v.companies if c.type == CompanyType.CONSTRUCTION.value]
    return [{"expansion": r["expansion"], "company": c.pk} for c in builders for r in expansion.listing(20) if r["status"] == "open"]


_ADMIN_SETS = (["hire", "salaries"], ["purchases", "sales", "offers"], ["production", "stock", "purchases", "offers", "sales"], [p.value for p in delegation.Permission])


@_for("grant_administrator")
def _grant(v):
    rows = Position.objects.filter(company__in=v.owned, kind=PositionKind.ADMINISTRATOR.value, status=PositionStatus.FILLED.value).values_list("company_id", "holder_id")
    have = {(r.company_id, r.player_id) for r in CompanyAdministrator.objects.filter(company__in=v.owned, revoked_at=None)}
    return [{"company": c, "player": p, "permissions": list(powers), "daily_limit_cents": limit} for c, p in rows if (c, p) not in have for powers in _ADMIN_SETS for limit in (50_000, 500_000)]


@_for("revoke_administrator")
def _revoke(v):
    return [{"company": r.company_id, "player": r.player_id} for r in CompanyAdministrator.objects.filter(company__in=v.owned, revoked_at=None)]


@_for("offer_architect_project")
def _offer_architect(v):
    builders = [c for c in v.companies if c.type == CompanyType.CONSTRUCTION.value and not architects.employed(c.pk)]
    return [{"company": c.pk, "player": p, "project": k, "fee_cents": fee} for c in builders for k in sorted(company_params.ARCHITECT_PROJECTS) if c.stars >= company_params.CONSTRUCTION_PROJECTS[k].min_stars
            for p in _graduates(v, ("architecture",), 2) for fee in (50_000, 200_000)]


@_for("accept_architect_project")
def _accept_architect(v):
    return [{"proposal": r["proposal"]} for r in architects.view(architect_id=v.player_id) if r["status"] == "offered"]


@_for("end_architect_project")
def _end_architect(v):
    rows = [*architects.view(architect_id=v.player_id), *(r for c in v.companies for r in architects.view(company_id=c.pk))]
    return [{"proposal": r["proposal"]} for r in rows if r["status"] in ("offered", "accepted")]


@_for("open_teacher_position")
def _open_teacher(v):
    job = school_staff.job_of(v.player_id)
    if job is None or job.kind != "director" or StaffPosition.objects.filter(school_id=job.school_id, status="open").count() >= 3:
        return []
    return [{"school": job.school_id, "salary_cents": c} for c in _SALARIES]


@_for("apply_teacher")
def _apply_teacher(v):
    return [{"position": p["position"]} for p in school_staff.openings(MAX_CANDIDATES)]


@_for("hire_teacher")
def _hire_teacher(v):
    return [{"application": a} for a in StaffApplication.objects.filter(pending=True, position__status="open", position__school__staff__holder_id=v.player_id, position__school__staff__status="filled",
                                                                       position__school__staff__kind="director").values_list("pk", flat=True)[:MAX_CANDIDATES]]


@_for("dismiss_school_staff")
def _dismiss_school(v):
    job = school_staff.job_of(v.player_id)
    mine = StaffPosition.objects.filter(school_id=job.school_id, kind="teacher").exclude(status="closed") if job is not None and job.kind == "director" else StaffPosition.objects.none()
    directors = StaffPosition.objects.filter(school__in=[s.pk for s in _city_schools(v)], kind="director", status="filled")
    return [{"position": p} for p in (*mine.values_list("pk", flat=True), *directors.values_list("pk", flat=True))]


@_for("change_school")
def _change_school(v):
    here = current_enrollment(v.player_id)
    if here is None:
        return []
    return [{"school": s} for s in School.objects.filter(neighborhood_id=here.school.neighborhood_id).exclude(pk=here.school_id).values_list("pk", flat=True)]


# --- empresas ------------------------------------------------------------------------------------------------------------------------

@_for("found_company")
def _found(v):
    staffed = set(Position.objects.filter(company__in=v.companies, status=PositionStatus.FILLED.value).exclude(kind=PositionKind.OWNER.value).values_list("company_id", flat=True))
    if any(c.pk not in staffed for c in v.companies):
        return []                                          # primeiro faz funcionar a que já tem
    kinds = [t for t in CompanyType if t is not CompanyType.FINANCIAL and int(companies.founding_cost(t.value).value) <= v.spare]
    if firm.on() and v.rng.random() >= ventures.EXPLORE:
        good = ventures.sectors()                          # onde há lugar; a Construtora vive de obra encomendada
        kinds = [t for t in kinds if t.value in good or (t is CompanyType.CONSTRUCTION and PublicWork.objects.filter(status="open").exists())]
    return [{"type": t.value, "name": f"{t.value.title()} {v.player_id}-{v.day}", "owner_salary_cents": v.rng.choice((0, *_SALARIES))} for t in kinds]


@_for("fund_company")
def _fund(v):
    return [{"company": c.pk, "amount_cents": a} for c in v.companies for a in _share(v.spare, 10, 30, 60)]


@_for("distribute_profit")
def _profit(v):
    return [{"company": c.pk, "amount_cents": a} for c in v.companies for a in _share(int(profit.distributable(c.pk).value), 50, 100)]


@_for("upgrade_company")
@_for("renounce_owner_pay")
@_for("reactivate_owner_pay")
def _own_company(v):
    return [{"company": c.pk} for c in v.owned]


@_for("open_position")
def _open_position(v):
    if firm.on():
        return firm.vacancies(list(v.companies), v.now)
    out = []
    for c in v.companies:
        if Position.objects.filter(company=c, status=PositionStatus.OPEN.value).count() < 3:            # não inunda o próprio mural
            kinds = sorted(company_params.HIRABLE_KINDS[CompanyType(c.type)], key=lambda k: k.value)
            essential = [k for k in kinds if k in (PositionKind.WORKER, PositionKind.SALESPERSON)]            # quem produz ou vende: sem ele a empresa não funciona
            if essential and not Position.objects.filter(company=c, kind__in=[k.value for k in essential], status=PositionStatus.FILLED.value).exists():
                kinds = essential
            out += [{"company": c.pk, "kind": k.value, "salary_cents": v.rng.choice(_SALARIES), "requirements": {}} for k in kinds]
    return out


@_for("close_position")
def _close_position(v):
    if firm.on():
        return [{"position": p} for p in firm.stale_vacancies([c.pk for c in v.companies], v.now)]
    return [{"position": p} for p in Position.objects.filter(company__in=v.companies, status=PositionStatus.OPEN.value).values_list("pk", flat=True)]


@_for("dismiss_employee")
def _dismiss(v):
    """Empresa sem caixa para os salários: alguém da função repetida. Fora isso, qualquer um."""
    tight = business.needs([c.pk for c in v.owned]).trim
    if firm.on():
        return [{"position": p} for c in v.owned if c.pk in tight for p in firm.leaving(c)]             # dispensar alguém de quem se precisa não é uma opção que um Dono considere
    if tight:
        return [{"position": p} for p in Position.objects.filter(company_id__in=tight, status=PositionStatus.FILLED.value, kind__in=set(business.ESSENTIAL.values())).values_list("pk", flat=True)]
    return [{"position": p} for p in Position.objects.filter(company__in=v.companies, status=PositionStatus.FILLED.value)
            .exclude(kind=PositionKind.OWNER.value).values_list("pk", flat=True)]


@_for("apply_position")
def _apply(v):
    """As vagas que ele atende: as de maior salário e uma amostra das outras."""
    rows = jobs.mural(v.player_id, open_to_me=True, by_salary=True)
    return [{"position": r["position"]} for r in rows[:3] + v.pick(rows[3:], 3)]


@_for("withdraw_application")
def _withdraw_application(v):
    if purpose.on() and not Position.objects.filter(holder_id=v.player_id, status=PositionStatus.FILLED.value).exclude(kind=PositionKind.OWNER.value).exists():
        return []                                              # quem procura emprego não retira a própria candidatura
    return [{"application": a} for a in Application.objects.filter(applicant_id=v.player_id, status=ApplicationStatus.PENDING.value).values_list("pk", flat=True)]


@_for("approve_application")
def _approve(v):
    return [{"application": r["application"]} for c in v.companies for r in jobs.pending_applications(v.player_id, c.pk)]


ENUMERATORS["reject_application"] = _approve


@_for("set_production")
def _set_production(v):
    out = []
    for c in v.companies:
        line = production.line_of(c.pk)
        now = line.product.key if line is not None and line.product_id else None
        if now is not None and not business.idle(c.pk, v.now) and v.rng.random() >= SWITCH_WORKING_LINE:
            continue                                       # a empresa já produz: trocar para a produção, perde os insumos e deixa os clientes sem fornecedor
        possible = [r["product"] for r in production.producible_products(c.pk) if r["available"] and r["product"] != now]
        short = [p for p in possible if p in business.in_short_supply()] if v.rng.random() < FOLLOW_SHORTAGE else []
        short = [p for p in short if business.can_start(p)] or short              # o que falta e dá para fazer já, senão o que falta
        good = ventures.products(c.type, possible) if firm.on() and not short and v.rng.random() >= ventures.EXPLORE else []
        out += [{"company": c.pk, "product": p} for p in short or good or possible]
    return out


@_for("start_construction")
def _start(v):
    out = []
    for c in v.companies:
        if c.type == CompanyType.CONSTRUCTION.value:
            lots = v.pick(LotTitle.objects.filter(owner_kind="company", owner_id=c.pk).values_list("lot_id", flat=True), 3)
            keys = [k for k, p in company_params.CONSTRUCTION_PROJECTS.items() if p.min_stars <= c.stars]
            out += [{"company": c.pk, "project": k, "lot": lot} for lot in lots for k in keys] or [{"company": c.pk, "project": k} for k in keys]
    return out


@_for("bid_liquidation")
def _bid_liquidation(v):
    out = []
    for r in v.pick(insolvency.open_lots(), 4):
        price = r["min_bid_cents"] if r["top_bid_cents"] is None else r["top_bid_cents"] * 105 // 100 + 1
        out += [{"lot": r["lot"], "bidder": p, "amount_cents": price} for p in v.parties()]
    return out


# --- mercado -----------------------------------------------------------------------------------------------------------------------------

@_for("create_offer")
def _create_offer(v):
    """Anuncia o que a empresa tem livre, entre os limites públicos de preço (P-03): o Bot aprende que margem vende."""
    out, kept = [], business.promised([c.pk for c in v.companies])
    for c in v.companies:
        inputs = business.inputs_of(c.pk)
        for item in StockItem.objects.filter(company=c).select_related("product"):
            if item.product.key in inputs:
                continue                                   # é o que a própria equipe vai usar
            free = item.quantity - stock.reserved_of(c.pk, item.product_id) - kept.get((c.pk, item.product.key), 0)
            if firm.on() and free > 0:
                price = firm.asking_price(c, item.product, firm.books(c, v.now), v.now, Decimal(v.rng.choice((98, 100, 102))) / 100)
                out += [] if price is None else [{"company": c.pk, "product": item.product.key, "quantity": free, "unit_price_cents": price}]
                continue
            price = _price(v, item.product, (-60, -30, -10, 0, 20, 50)) if free > 0 else None
            if price is not None:
                floor = business.break_even(c.pk, item.product.key, v.now) if tuning.get("margin") else None
                price = price if floor is None else min(max(price, floor), pricing.limits_of(item.product).highest)
                out.append({"company": c.pk, "product": item.product.key, "quantity": free, "unit_price_cents": price})
    return out


def _price(v, product, positions) -> Optional[int]:
    """Um preço dentro dos limites: 0 = a referência; −100 = o mínimo permitido; +100 = o máximo. Só usa o que a página do produto mostra a qualquer um."""
    limits = pricing.limits_of(product)
    if limits is None:
        return None
    where = v.rng.choice(positions)
    edge = limits.highest if where > 0 else limits.lowest
    ref = min(max(limits.reference, limits.lowest), limits.highest)
    return min(limits.highest, max(limits.lowest, int(ref + (edge - ref) * abs(where) / 100)))


@_for("cancel_offer")
def _cancel_offer(v):
    """Primeiro o anúncio que segura a mercadoria de um contrato; sem isso, qualquer um."""
    if firm.on():
        return [{"offer": o} for o in business.blocking_offers([c.pk for c in v.companies])]                     # retirar um anúncio que vende não serve para nada
    return [{"offer": o} for o in business.blocking_offers([c.pk for c in v.companies]) or Offer.objects.filter(company__in=v.companies, status="open").values_list("pk", flat=True)]


def _wanted(v) -> List[Dict[str, Any]]:
    """O que o jogador e as empresas dele podem encomendar: comida para si; insumos da receita ou mercadoria para a empresa."""
    out = [({"kind": "player", "id": v.player_id}, key, v.spare) for key in _foods()]
    for c in v.companies:
        if c.type == CompanyType.RETAIL.value:
            keys = [k for k in _foods() if business.on_sale().get(k)]                                # loja só encomenda o que alguém já vende: ordem que ninguém atende prende o caixa
        else:
            keys = sorted(business.inputs_of(c.pk))
        out += [({"kind": "company", "id": c.pk}, key, v.cash(c)) for key in keys]
    return out


def _foods() -> List[str]:
    return sorted(Product.objects.filter(food__nutrition_amount__gt=0, base_price__isnull=False).values_list("key", flat=True))


@_for("create_order")
def _create_order(v):
    """Encomenda perto do preço-base público, sem repetir o que já está encomendado."""
    already = {(o.buyer_kind, o.buyer_id, o.product.key) for o in (*orders.own("player", [v.player_id]), *orders.own("company", [c.pk for c in v.companies]))}
    out = []
    for buyer, key, cash in v.pick(_wanted(v)):
        price = _price(v, catalog.get_product(key), (-80, -40, -10, 10))
        tied = business.tied_cents(buyer["kind"], buyer["id"])
        units = min(8 if buyer["kind"] == "player" else 50, (int((cash + tied) * ORDER_SHARE) - tied) // price)
        if units > 0 and (buyer["kind"], buyer["id"], key) not in already:
            out.append({"buyer": buyer, "product": key, "quantity": units, "unit_price_cents": price})
    return out


@_for("cancel_order")
def _cancel_order(v):
    """Com dinheiro preso e fazendo falta, as ordens de quem está apertado; senão, qualquer uma."""
    mine = [*orders.own("player", [v.player_id]), *orders.own("company", [c.pk for c in v.companies])]
    tight = set(business.tied_up(v.player_id, [c.pk for c in v.owned], business.needs([c.pk for c in v.owned]).supply))
    return [{"order": o.pk} for o in ([o for o in mine if (o.buyer_kind, o.buyer_id) in tight] or mine)]


@_for("fill_order")
def _fill_order(v):
    """Pedidos que a própria empresa consegue atender com o estoque livre de agora, do que paga mais para o que paga menos."""
    out = []
    for c in v.companies:
        free = {i.product.key: i.quantity - stock.reserved_of(c.pk, i.product_id) for i in StockItem.objects.filter(company=c).select_related("product")}
        have = [k for k, n in free.items() if n > 0]
        rows = orders.listing(buyer_kind="player" if c.type == CompanyType.RETAIL.value else "company", products=have, exclude_companies=[c.pk], limit=MAX_CANDIDATES) if have else []
        out += [{"order": r["order"], "company": c.pk, "quantity": min(r["remaining"], free[r["product"]])} for r in rows]
    return out


@_for("buy_offer")
def _buy_offer(v):
    """
    Comida e bens do Varejo para si; insumos da receita (ou mercadoria do Varejo) para as próprias empresas. A mesma pesquisa do jogador humano: compara a oferta mais
    barata de CADA produto entre todas as ofertas, com o filtro de preço e finalidade antes do limite.
    """
    out = []
    if v.money > 0:
        me = {"kind": "player", "id": v.player_id}
        pantry = sum(InventoryItem.objects.filter(player_id=v.player_id, product__is_consumable=True).values_list("quantity", flat=True))
        for r in () if pantry >= FULL_PANTRY else v.pick(search.cheapest_per_product(search.Query(purpose="food", audience="player", wallet=v.money, sells_now=True)), 3):
            fits = subsidy.affordable_units(catalog.get_product(r["product"]), r["unit_price_cents"], v.player_id, r["company"], v.money, min(4, r["remaining"], r["sells_now"]))
            out += [{"offer": r["offer"], "quantity": q, "buyer": me} for q in sorted({1, fits}) if 0 < q <= fits]
        goods = search.cheapest_per_product(search.Query(purpose="consumer_goods", audience="player", wallet=v.spare, sells_now=True), 10) if v.spare > 0 else []
        out += [{"offer": r["offer"], "quantity": 1, "buyer": me} for r in v.pick(goods, 1)]
    for c in v.companies:
        cash = v.cash(c)
        if cash <= 0:
            continue
        query = search.Query(audience="company", max_price=cash, exclude_companies=tuple(x.pk for x in v.companies))
        if c.type == CompanyType.RETAIL.value:
            if not Position.objects.filter(company=c, kind=PositionKind.SALESPERSON.value, status=PositionStatus.FILLED.value).exists():
                continue                                   # sem vendedor a loja não vende: encher a prateleira só tira a comida de circulação
            sold = frozenset(p.key for p in Product.objects.all() if Channel.RETAIL_SALE.value in p.commercial_channels)
            rows = v.pick(search.cheapest_per_product(replace(query, products=sold)), 3)
        else:
            inputs = business.inputs_of(c.pk)
            if not inputs:
                continue
            rows = search.cheapest_per_product(replace(query, products=frozenset(inputs)))
        for r in rows:
            most = firm.purchase(c, r["product"], v.now) if firm.on() else 50
            if most:
                out.append({"offer": r["offer"], "quantity": max(1, min(r["remaining"], cash // (2 * r["unit_price_cents"]), most)), "buyer": {"kind": "company", "id": c.pk}})
    return out


# --- contratos -------------------------------------------------------------------------------------------------------------------------

@_for("propose_contract")
def _propose_contract(v):
    """Compra de insumos: o Dono procura uma empresa que produz o que a receita dele pede e propõe perto do preço-base (referência pública)."""
    out = []
    for c in v.companies:
        for need in sorted(business.inputs_of(c.pk)):
            makers = ProductionLine.objects.filter(product__key=need, company__status=CompanyStatus.OPERATING.value).exclude(company__in=v.companies)
            item = catalog.get_product(need)
            for maker in v.pick(makers.values_list("company_id", flat=True), 2):
                price = _price(v, item, (-20, 0, 10))
                out.append({"type": "supply", "role": "buyer", "proposer": {"kind": "company", "id": c.pk}, "counterparty": {"kind": "company", "id": maker},
                            "terms": {"product": need, "quantity": v.rng.choice((5, 10, 20)), "unit_price_cents": price}, "frequency": "daily",
                            "starts_on": v.day + 1, "ends_on": v.day + 7})
    return out + _public_purchases(v)


def _government_party(v) -> List[Dict[str, Any]]:
    gov = _own_government(v)
    return [] if gov is None else [{"kind": "government", "id": account_of(*gov).pk}]


def _public_purchases(v):
    """O governo do Bot propõe comprar o que tem uso para ele (Materiais escolares, equipamento do Exército) de quem produz, até o teto."""
    out = []
    for party in _government_party(v):
        city = _own_city(v)
        seen = None if city is None else hospital.indicators(city, v.now)
        short = 0 if seen is None else seen["missing_units"]
        buying = set() if not short else {c.terms.get("product") for c in Contract.objects.filter(party_b_kind="government", party_b_id=party["id"], status__in=("proposed", "active"))}
        for product in BUYS[_own_government(v)[0]]:
            if product in HOSPITAL_FOODS and (not short or product in buying):
                continue                                                       # a reserva está coberta, ou já há um contrato a caminho
            makers = set(ProductionLine.objects.filter(product__key=product, company__status=CompanyStatus.OPERATING.value).values_list("company_id", flat=True))
            makers |= set(Offer.objects.filter(status="open", product__key=product, company__type=CompanyType.INDUSTRIAL.value).values_list("company_id", flat=True))              # quem tem para vender, mesmo sem produzir mais
            for maker in v.pick(sorted(makers), 2):
                limits = pricing.limits_of(catalog.get_product(product))
                price = int(procurement.price_ceiling(product).value * v.rng.choice((80, 90, 100)) / 100)
                price = price if limits is None else max(limits.lowest, min(limits.highest, price))
                out.append({"type": "government", "role": "buyer", "proposer": party, "counterparty": {"kind": "company", "id": maker},
                            "terms": {"product": product, "quantity": max(1, -(-short // 7) + int(seen["demand_per_day"])) if product in HOSPITAL_FOODS else v.rng.choice((10, 30)), "unit_price_cents": price}, "frequency": "daily", "starts_on": v.day + 1, "ends_on": v.day + 7})
    return out


@_for("supply_school")
def _supply_school(v):
    job = school_staff.job_of(v.player_id)
    schools_ = _city_schools(v) + ([job.school] if job is not None and job.kind == "director" else [])
    out = []
    for s in schools_:
        n = min(stock_of(account_of(Level.MUNICIPALITY, s.neighborhood.city_id).pk, "school_supplies"), max_materials(s.stars) - s.materials)
        out += [{"school": s.pk, "quantity": n}] if n > 0 else []
    return out


def _my_contracts(v, *statuses) -> List[Dict[str, Any]]:
    out = []
    for p in v.parties() + _government_party(v):
        for side in ("party_a", "party_b"):
            rows = Contract.objects.filter(**{f"{side}_kind": p["kind"], f"{side}_id": p["id"]}, status__in=statuses)
            out += [{"contract": c, "party": p} for c in rows.values_list("pk", flat=True)]
    return out


@_for("accept_contract")
def _accept_contract(v):
    return _my_contracts(v, "proposed")


ENUMERATORS["decline_contract"] = _accept_contract
ENUMERATORS["withdraw_contract"] = _accept_contract


@_for("break_contract")
def _break_contract(v):
    return _my_contracts(v, "active", "defaulted")


# --- imóveis ----------------------------------------------------------------------------------------------------------------------------

def _titles(v) -> List[Dict[str, Any]]:
    out = []
    for p in v.parties():
        out += [{"lot": lot, "owner": p} for lot in LotTitle.objects.filter(owner_kind=p["kind"], owner_id=p["id"]).values_list("lot_id", flat=True)]
    return out


def _spare_titles(v) -> List[Dict[str, Any]]:
    """Os lotes que não abrigam empresa: vender (ou mudar o uso de) a terra da própria fazenda a faz parar."""
    titles = _titles(v)
    used = set(CompanyLocation.objects.filter(lot_id__in=[t["lot"] for t in titles]).values_list("lot_id", flat=True)) if titles else set()
    return [t for t in titles if t["lot"] not in used]


def _landless(v) -> List[Company]:
    """Matrizes sem terreno: não produzem nada até comprar um lote rural."""
    matrices = [c for c in v.companies if c.type == CompanyType.MATRIX.value]
    placed = set(CompanyLocation.objects.filter(company__in=matrices).values_list("company_id", flat=True)) if matrices else set()
    return [c for c in matrices if c.pk not in placed]


@_for("bid_auction")
def _bid_auction(v):
    out = []
    mine = purpose.land_budget(v.goal, v.spare, LotTitle.objects.filter(owner_kind="player", owner_id=v.player_id).count()) if purpose.on() else 0
    for c in _landless(v)[:1]:
        for a in v.pick(Auction.objects.filter(status="open", ends_at__gt=v.now, lot__category="rural"), 2):
            price = a.min_bid_cents if a.top_bid_cents is None else a.top_bid_cents * 105 // 100 + 1
            out.append({"auction": a.pk, "bidder": {"kind": "company", "id": c.pk}, "amount": price})
    for a in v.pick(Auction.objects.filter(status="open", ends_at__gt=v.now), 4):
        price = a.min_bid_cents if a.top_bid_cents is None else a.top_bid_cents * 105 // 100 + 1
        if purpose.on():
            out += [{"auction": a.pk, "bidder": {"kind": "player", "id": v.player_id}, "amount": price}] if price <= mine else []             # a empresa dele só disputa terreno que ela usa (acima)
            continue
        out += [{"auction": a.pk, "bidder": p, "amount": price} for p in v.parties() if p["kind"] != "player" or price <= v.spare]
    return out


@_for("list_property")
def _list_property(v):
    from properties.services import last_paid_price
    if purpose.on():                                           # vende quem precisa do dinheiro, pelo que o lote vale; quem vive de imóveis, com 20% de ganho sobre o que pagou
        needy, trader = v.spare == 0, v.goal == Goal.PROPERTIES.value
        out = []
        for t in _spare_titles(v) if needy or trader else []:
            worth, paid = purpose.fair_price(t["lot"], v.now), last_paid_price(t["lot"]) or 0
            out.append({**t, "price": worth if needy else max(worth, paid * 6 // 5)})
        return out
    return [{**t, "price": (last_paid_price(t["lot"]) or 100_000) * v.rng.choice((100, 120, 150)) // 100} for t in _spare_titles(v)]


@_for("unlist_property")
def _unlist(v):
    return [{"listing": li.pk, "party": p} for p in v.parties() for li in Listing.objects.filter(seller_kind=p["kind"], seller_id=p["id"], status="open")]


@_for("buy_property")
def _buy_property(v):
    rows = v.pick(Listing.objects.filter(status="open", price_cents__lte=v.spare).values_list("pk", flat=True), 3)
    if purpose.on():                                           # até o que o lote vale (e 10% a mais), dentro do que ele separa para terra: comprar caro para revender mais caro ao próximo é uma bolha, não um plano
        budget = purpose.land_budget(v.goal, v.spare, LotTitle.objects.filter(owner_kind="player", owner_id=v.player_id).count())
        rows = [pk for pk, lot, price in Listing.objects.filter(pk__in=rows, price_cents__lte=budget).exclude(seller_kind="player", seller_id=v.player_id).values_list("pk", "lot_id", "price_cents") if price * 10 <= purpose.fair_price(lot, v.now) * 11]
    farms = [{"listing": li, "party": {"kind": "company", "id": c.pk}} for c in _landless(v)[:1]
             for li in v.pick(Listing.objects.filter(status="open", lot__category="rural", price_cents__lte=v.cash(c)).values_list("pk", flat=True), 2)]
    return farms + [{"listing": li, "party": {"kind": "player", "id": v.player_id}} for li in rows]


def _own_units(v):
    lots = [t["lot"] for t in _titles(v)]
    return Unit.objects.filter(building__lot_id__in=lots).select_related("building")


@_for("set_residence")
def _set_residence(v):
    leased = [c.terms.get("lot") for c in Contract.objects.filter(type="rent", status="active", party_b_kind="player", party_b_id=v.player_id)]
    units = list(_own_units(v)) + list(Unit.objects.filter(building__lot_id__in=[x for x in leased if x]).select_related("building"))
    return [{"unit": u.pk} for u in units]


@_for("list_rent")
def _list_rent(v):
    owners = {t["lot"]: t["owner"] for t in _titles(v)}
    return [{"unit": u.pk, "owner": owners[u.building.lot_id], "amount": v.rng.choice((500, 1_000, 2_000)), "frequency": "daily"} for u in v.pick(_own_units(v))]


@_for("unlist_rent")
def _unlist_rent(v):
    return [{"listing": r, "owner": p} for p in v.parties()
            for r in RentListing.objects.filter(landlord_kind=p["kind"], landlord_id=p["id"], status="open").values_list("pk", flat=True)]


@_for("rent_unit")
def _rent_unit(v):
    """Casa para si; prédio comercial ou industrial para a empresa que ainda não tem onde ficar."""
    rows = v.pick(RentListing.objects.filter(status="open", unit__building__family="residential").values_list("pk", flat=True), 4)
    out = [{"listing": r, "tenant": {"kind": "player", "id": v.player_id}, "starts_on": v.day + 1, "ends_on": v.day + 30} for r in rows]
    placed = set(CompanyLocation.objects.filter(company__in=v.companies).values_list("company_id", flat=True)) if v.companies else set()
    for c in v.companies:
        family = property_params.COMPANY_BUILDING_FAMILY.get(CompanyType(c.type))
        if c.pk not in placed and family is not None:
            offers = RentListing.objects.filter(status="open", unit__building__family=family.value, amount_cents__lte=max(0, v.cash(c)) // 7)
            out += [{"listing": r, "tenant": {"kind": "company", "id": c.pk}, "starts_on": v.day + 1, "ends_on": v.day + 30} for r in v.pick(offers.values_list("pk", flat=True), 2)]
    return out


@_for("renew_rent")
def _renew_rent(v):
    """Nos últimos dias do aluguel: o locador pede o que a lei deixa, ou o mesmo; o inquilino propõe manter o valor."""
    out = []
    for p in v.parties():
        for c in Contract.objects.filter(type="rent", status__in=("active", "defaulted"), ends_on__gte=v.day, ends_on__lte=v.day + property_params.RENT_RENEWAL_WINDOW_DAYS).filter(
                Q(party_a_kind=p["kind"], party_a_id=p["id"]) | Q(party_b_kind=p["kind"], party_b_id=p["id"])):
            landlord = (c.party_a_kind, c.party_a_id) == (p["kind"], p["id"])
            amounts = {c.terms["amount_cents"], int(rent.highest_renewal(c).value)} if landlord else {c.terms["amount_cents"]}
            out += [{"contract": c.pk, "party": p, "amount": a, "ends_on": c.ends_on + 30} for a in sorted(amounts)]
    return out


@_for("set_company_location")
def _locate(v):
    placed = set(CompanyLocation.objects.filter(company__in=v.companies).values_list("company_id", flat=True))
    rented = [{"company": c.party_b_id, "lot": c.terms["lot"]} for c in Contract.objects.filter(type="rent", status__in=("active", "defaulted"), party_b_kind="company", party_b_id__in=[c.pk for c in v.companies], starts_on__lte=v.day)
              if c.party_b_id not in placed] if v.companies else []
    return rented + [{"company": t["owner"]["id"], "lot": t["lot"]} for t in _titles(v) if t["owner"]["kind"] == "company" and t["owner"]["id"] not in placed]


@_for("change_lot_use")
def _lot_use(v):
    return [{"lot": t["lot"], "owner": t["owner"], "use": u} for t in v.pick(_spare_titles(v), 2) for u in ("residential", "commercial", "industrial")]


# --- política e governo --------------------------------------------------------------------------------------------------------------------

@_for("register_candidacy")
def _candidacy(v):
    return [{"election": e} for e in v.pick(Election.objects.filter(status="registration", registration_ends_at__gt=v.now).values_list("pk", flat=True), 12)]


@_for("vote")
def _vote(v):
    out = []
    for e in Election.objects.filter(status="voting", voting_ends_at__gt=v.now).exclude(votes__voter_id=v.player_id):
        if politics_rules.resides_in(v.player_id, Office(e.office), e.territory):
            out += [{"election": e.pk, "candidate": c} for c in Candidacy.objects.filter(election=e).values_list("player_id", flat=True)]
    return out


@_for("name_substitute")
def _substitute(v):
    if v.mandate is None or (purpose.on() and politics_services.substitute_of(v.mandate) is not None):
        return []                                              # já há um: trocar de herdeiro a cada hora não muda nada
    return [{"player": p} for p in v.pick(Player.objects.exclude(pk=v.player_id).values_list("pk", flat=True))]


def _law_change(v) -> List[Dict[str, Any]]:
    """Muda UM parâmetro de uma lei em um passo de 1/10 da faixa, a partir dos valores vigentes (a proposta leva o conjunto completo)."""
    if purpose.on():
        return purpose.agenda(v.player_id, v.boss, v.rng, v.now)
    out = []
    products = [laws_catalog.get(k) for f in laws_catalog.families() for k in v.pick(laws_catalog.family_keys(f), 1)]
    for spec in (*v.pick(laws_catalog.all_laws(), 3), *(s for s in products if s is not None and laws.in_force(s.key))):
        current = {p.name: laws.value(spec.key, p.name) for p in spec.params}
        movable = [p for p in spec.params if current[p.name] is not None]
        if movable:
            p = v.rng.choice(movable)
            out.append({"law": spec.key, "params": {**current, p.name: _nudge(v, p, current[p.name])}})
    return out


def _nudge(v, p, value):
    low, high = Decimal(str(p.minimum)), Decimal(str(p.maximum))
    step = (high - low) / 10
    if p.kind == "int":
        step = max(Decimal(1), step.to_integral_value())
    new = min(high, max(low, Decimal(str(value)) + step * v.rng.choice((-1, 1))))
    return int(new) if p.kind == "int" else format(new.normalize(), "f")


ENUMERATORS["propose_law"] = _law_change
ENUMERATORS["suggest_law"] = _law_change


@_for("cast_vote")
def _cast(v):
    if purpose.on():
        out = []
        for pk, key, params in Proposal.objects.filter(pk__in=purpose.laws_to_vote(v.player_id)).values_list("pk", "law_key", "params"):
            side = purpose.support(v.player_id, v.boss, key, params)
            out += [{"proposal": pk, "choice": c} for c in (("yes",) if side > 0 else ("no",) if side < 0 else ("yes", "no"))]
        return out
    return [{"proposal": p, "choice": c} for p in Proposal.objects.filter(status__in=("voting", "override_voting")).values_list("pk", flat=True) for c in ("yes", "no")]


@_for("sanction_proposal")
def _sanction(v):
    return [{"proposal": p} for p in Proposal.objects.filter(status="sanction").values_list("pk", flat=True)]


ENUMERATORS["veto_proposal"] = _sanction


@_for("edit_proposal")
def _edit_proposal(v):
    out = []
    for p in Proposal.objects.filter(author_id=v.player_id, status="discussion").exclude(params=None):
        spec = laws_catalog.get(p.law_key)
        movable = [q for q in spec.params if p.params.get(q.name) is not None] if spec is not None else []
        if purpose.on():
            movable = [(q, new) for q in movable if (new := purpose.step_to_ideal(v.player_id, v.boss, spec, q, p.params[q.name])) is not None]
            out += [{"proposal": p.pk, "params": {**p.params, q.name: new}} for q, new in movable[:1]]
        elif movable:
            q = v.rng.choice(movable)
            out.append({"proposal": p.pk, "params": {**p.params, q.name: _nudge(v, q, p.params[q.name])}})
    return out


@_for("withdraw_proposal")
def _withdraw_proposal(v):
    return [{"proposal": p} for p in Proposal.objects.filter(author_id=v.player_id, status="discussion").values_list("pk", flat=True)]


@_for("adopt_suggestion")
def _adopt(v):
    if purpose.on():
        return [{"suggestion": pk} for pk, key, params in Suggestion.objects.filter(status="pending").values_list("pk", "law_key", "params") if purpose.support(v.player_id, v.boss, key, params) > 0]
    return [{"suggestion": s} for s in Suggestion.objects.filter(status="pending").values_list("pk", flat=True)]


@_for("dismiss_suggestion")
def _dismiss_suggestion(v):
    if purpose.on():
        return [{"suggestion": pk} for pk, key, params in Suggestion.objects.filter(status="pending").values_list("pk", "law_key", "params") if purpose.support(v.player_id, v.boss, key, params) <= 0]
    return _adopt(v)


@_for("budget_transfer")
def _transfer(v):
    if v.mandate is None or v.mandate.office not in (Office.PRESIDENT.value, Office.GOVERNOR.value):
        return []
    if v.mandate.office == Office.PRESIDENT.value:
        from geography.models import State
        origin, below, level = (Level.UNION, 0), State.objects.values_list("pk", flat=True), Level.STATE
    else:
        origin, below, level = (Level.STATE, v.mandate.territory), City.objects.filter(state_id=v.mandate.territory).values_list("pk", flat=True), Level.MUNICIPALITY
    if purpose.on():
        return purpose.transfers(*origin, level, list(below))
    amounts = _share(ledger.available_of(account_of(*origin).pk), 5, 15)
    return [{"from": {"level": origin[0].value, "id": origin[1]}, "to": {"level": level.value, "id": t}, "amount": a} for t in v.pick(below, 3) for a in amounts]


_EXECUTIVE = {Office.PRESIDENT.value: Level.UNION, Office.GOVERNOR.value: Level.STATE, Office.MAYOR.value: Level.MUNICIPALITY}


def _own_government(v):
    level = None if v.mandate is None else _EXECUTIVE.get(v.mandate.office)
    return None if level is None else (level, 0 if level is Level.UNION else v.mandate.territory)


def _own_city(v) -> Optional[int]:
    gov = _own_government(v)
    return gov[1] if gov is not None and gov[0] is Level.MUNICIPALITY else None


@_for("choose_provisional_president")
def _provisional(v):
    if v.mandate is None or v.mandate.office != Office.DEPUTY.value:
        return []
    return [{"deputy": d} for d in v.pick(provisional.view().get("electable", ()))]


@_for("set_hospital_policy")
def _hospital_policy(v):
    city = _own_city(v)
    if city is None:
        return []
    now = hospital.policy_of(city)
    options = [{"city": city, "copay_percent": c, "reserve_days": d} for c in (0, 20, 50) for d in (3, 7)]
    return [o for o in options if (o["copay_percent"], o["reserve_days"]) != (now["copay_percent"], now["reserve_days"])]


@_for("buy_hospital_food")
def _hospital_food(v):
    """Só compra na loja o que falta para a reserva que ele mesmo definiu."""
    city = _own_city(v)
    missing = 0 if city is None else hospital.indicators(city, v.now)["missing_units"]
    if not missing:
        return []
    cash = ledger.available_of(account_of(Level.MUNICIPALITY, city).pk)
    rows = search.cheapest_per_product(search.Query(purpose="food", audience="player", max_price=cash, sells_now=True), 5)
    return [{"city": city, "offer": r["offer"], "quantity": q} for r in rows for q in {min(missing, r["sells_now"], cash // r["unit_price_cents"])} if q > 0]


@_for("create_public_work")
def _create_work(v):
    """Obras que o governo do Bot pode abrir: um lote institucional vazio do território, ao preço-teto ou um pouco abaixo dele."""
    gov = _own_government(v)
    if gov is None:
        return []
    level, territory = gov
    where = {Level.UNION: {}, Level.STATE: {"neighborhood__city__state_id": territory}, Level.MUNICIPALITY: {"neighborhood__city_id": territory}}[level]
    if purpose.on() and PublicWork.objects.filter(level=level.value, territory=territory, status="open").exists() and not Company.objects.filter(type=CompanyType.CONSTRUCTION.value, status=CompanyStatus.OPERATING.value).exists():
        return []                                              # já há uma obra esperando e nenhuma Construtora no país: outra só prenderia mais dinheiro
    lots = Lot.objects.filter(category="institutional", occupation="empty", title__isnull=True, government_seats__isnull=True, barracks__isnull=True, **where).exclude(
        public_works__status__in=("open", "building")).order_by("pk").values_list("pk", flat=True)[:2]
    return [{"government": {"level": level.value, "id": territory}, "kind": k, "lot": lot, "price_cents": int(works.price_ceiling(k).value) * share // 100, "goal": "Obra pública"}
            for lot in lots for k in works.kinds() for share in (80, 100)]


@_for("cancel_public_work")
def _cancel_work(v):
    gov = _own_government(v)
    return [] if gov is None else [{"work": w} for w in PublicWork.objects.filter(level=gov[0].value, territory=gov[1], status__in=("open", "building")).values_list("pk", flat=True)]


@_for("take_public_work")
def _take_work(v):
    mine = [c for c in v.companies if c.type == CompanyType.CONSTRUCTION.value]
    return [{"work": w, "company": c.pk} for c in mine for w in PublicWork.objects.filter(status="open").order_by("-price_cents").values_list("pk", flat=True)[:MAX_CANDIDATES]]


@_for("open_public_auction")
def _public_auction(v):
    gov = _own_government(v)
    if gov is None or gov[0] is not Level.MUNICIPALITY:
        return []
    lots = Lot.objects.filter(neighborhood__city_id=gov[1], occupation="empty", title__isnull=True, category__in=("residential", "commercial", "industrial", "rural")).exclude(auctions__status="open")
    return [{"lot": pk} for pk in v.pick(lots.order_by("pk").values_list("pk", flat=True), 4)]


@_for("issue_bond")
def _issue_bond(v):
    if v.mandate is None:
        return []
    level = {Office.PRESIDENT.value: Level.UNION, Office.GOVERNOR.value: Level.STATE, Office.MAYOR.value: Level.MUNICIPALITY}.get(v.mandate.office)
    if level is None:
        return []
    ident = v.mandate.territory if level is not Level.UNION else 0
    room = int(debt.room(level, ident).value)
    if room < 1_000 or Bond.objects.filter(level=level.value, territory_id=ident, status="offered").exists():         # oferta parada: ninguém quis; outra igual não ajuda
        return []
    out = []
    for term, share in ((budget_params.BOND_MIN_TERM_DAYS, 60), (30, 40), (budget_params.bond_max_term(), 80)):
        rate = (budget_params.bond_max_rate(term) * share / 100).quantize(Decimal("0.0001"))
        out.append({"government": {"level": level.value, "id": ident}, "principal_cents": int(Decimal(room * share) / 100 / (1 + rate)), "interest_rate": str(rate), "term_days": term})
    return out


@_for("buy_bond")
def _buy_bond(v):
    return [{"bond": b["bond"]} for b in v.pick(bonds.offers()) if b["principal_cents"] <= v.spare and b["buyable_at"] <= v.now and b["issuer"] != v.player_id]


@_for("withdraw_bond")
def _withdraw_bond(v):
    return [{"bond": b["bond"]} for b in v.pick(bonds.offers())] if v.mandate is not None else []


@_for("set_budget_plan")
def _plan(v):
    if v.mandate is None or v.mandate.office != Office.MAYOR.value:
        return []
    available = ledger.available_of(account_of(Level.MUNICIPALITY, v.mandate.territory).pk)
    if available <= 0:
        return []
    from budget.constants import FLOOR_AREAS
    return [{"city": v.mandate.territory, "lines": {a.value: available * share // 100 for a in FLOOR_AREAS}} for share in (15, 25, 33)
            if all(share >= budget_params.floor_pct(a) for a in FLOOR_AREAS)]


@_for("confirm_budget_plan")
def _confirm(v):
    return [{"city": v.mandate.territory}] if v.mandate is not None and v.mandate.office == Office.MAYOR.value else []


# --- Exército e milícias ----------------------------------------------------------------------------------------------------------------------

@_for("set_army_vacancies")
def _vacancies(v):
    return [{"barracks": b, "quantity": q} for b in v.pick(Barracks.objects.values_list("pk", flat=True), 3) for q in (1, 5)] if v.mandate is not None else []


@_for("enlist")
def _enlist(v):
    return [{"barracks": b} for b in Barracks.objects.filter(vacancies__gt=0).values_list("pk", flat=True)]


@_for("appoint_officer")
def _appoint(v):
    soldiers = v.pick(Soldier.objects.filter(ended_at__isnull=True).exclude(player_id=v.player_id).values_list("player_id", flat=True), 3)
    return [{"player": p, "rank": r} for p in soldiers for r in ("marshal", "general", "captain")]


@_for("found_militia")
def _found_militia(v):
    if v.spare < 2 * military_params.MILITIA_FOUNDING_COST_CENTS:
        return []                                          # custa 100 dias de salário mínimo: quem gasta tudo nisso no primeiro dia passa fome no quinto (num ensaio, 17 de 40 fizeram isso)
    return [{"name": f"Milícia {v.player_id}-{v.day}"}]


@_for("request_militia")
def _request_militia(v):
    if purpose.on():                                           # quem foi recusado não insiste na mesma porta antes de um mês
        refused = set(JoinRequest.objects.filter(player_id=v.player_id, status="rejected", decided_at__gt=v.now - 30 * 86_400).values_list("militia_id", flat=True))
        return [{"militia": m} for m in v.pick(Militia.objects.exclude(leader=None).exclude(pk__in=refused).values_list("pk", flat=True), 3)]
    return [{"militia": m} for m in v.pick(Militia.objects.exclude(leader=None).values_list("pk", flat=True), 3)]


@_for("decide_militia_request")
def _decide_militia(v):
    return [{"request": r, "approve": ok} for r in JoinRequest.objects.filter(militia__leader_id=v.player_id, status="pending").values_list("pk", flat=True) for ok in (True, False)]


@_for("lead_militia")
def _lead_militia(v):
    others = Membership.objects.filter(militia__leader_id=v.player_id, ended_at__isnull=True).exclude(player_id=v.player_id).values_list("player_id", flat=True)
    return [{"player": p, "act": a} for p in v.pick(others, 2) for a in ("remove", "successor", "transfer")]


@_for("set_militia_anonymity")
def _anonymity(v):
    return [{"anonymous": not a} for a in Militia.objects.filter(leader_id=v.player_id).values_list("anonymous", flat=True)]


@_for("donate_militia")
def _donate_militia(v):
    mine = Membership.objects.filter(player_id=v.player_id, ended_at__isnull=True).values_list("militia_id", flat=True).first()
    if mine is not None and purpose.on():
        return purpose.dues(v.player_id, mine, v.spare, v.now)
    return [] if mine is None else [{"militia": mine, "amount_cents": a} for a in _share(v.spare, 1, 5)]


@_for("upgrade_militia")
def _upgrade_militia(v):
    return [{"facility": f.value} for f in Facility]


@_for("militia_produce")
def _militia_produce(v):
    return [{"product": k} for k in supply.RECIPES]


@_for("open_requisition")
def _open_requisition(v):
    """O que falta às receitas da própria milícia, perto do preço de referência."""
    mine = Militia.objects.filter(leader_id=v.player_id).first()
    if mine is None:
        return []
    space, cash = supply.free_space(mine), ledger.available_of(military.bank_of(mine.pk).pk)
    out = []
    for product in v.pick(supply.requisition_products(), 3):
        price = _price(v, product, (0, 20, 50))
        units = min(space, 20, cash // (2 * price)) if price else 0
        if units > 0:
            out.append({"product": product.key, "quantity": units, "unit_price_cents": price})
    return out


@_for("cancel_requisition")
def _cancel_requisition(v):
    return [{"requisition": r} for r in Requisition.objects.filter(militia__leader_id=v.player_id, status="open").values_list("pk", flat=True)]


@_for("fill_requisition")
def _fill_requisition(v):
    """O anúncio é público e não diz quem compra (19 §19.11)."""
    out = []
    for c in v.companies:
        if c.type in (CompanyType.MATRIX.value, CompanyType.INDUSTRIAL.value):
            free = {i.product.key: i.quantity - stock.reserved_of(c.pk, i.product_id) for i in StockItem.objects.filter(company=c).select_related("product")}
            out += [{"requisition": r["requisition"], "company": c.pk} for r in supply.listing() if free.get(r["product"], 0) >= r["quantity"]]
    return out


@_for("declare_operation")
def _declare_operation(v):
    """A própria cidade e a capital do país; pacífica ou violenta. Quem é de fora não sabe a força do Exército: o Bot aprende pelo resultado."""
    from geography.services import national_capital
    from politics.rules import residence_city
    capital = national_capital()
    places = {c for c in (residence_city(v.player_id), capital) if c is not None}
    return [{"city": c, "kind": k, "seat": seat} for c in sorted(places) for k in ("peaceful", "violent") for seat in ((False, True) if c == capital else (False,))]


def _operations_of_my_militia(v):
    mine = Membership.objects.filter(player_id=v.player_id, ended_at__isnull=True).values_list("militia_id", flat=True).first()
    return list(Operation.objects.filter(militia_id=mine, status="active").values_list("pk", flat=True)) if mine else []


@_for("join_operation")
def _join_operation(v):
    return [{"operation": o} for o in _operations_of_my_militia(v)]


@_for("mobilize_soldiers")
def _mobilize_soldiers(v):
    """O oficial vê a própria tropa em prontidão e escolhe quanto dela mandar."""
    me = military.soldier_of(v.player_id)
    if me is None or me.rank == "soldier":
        return []
    out = []
    for op in operations.active().values():
        ready = len(operations.available(op, me, v.now))
        out += [{"operation": op.pk, "quantity": q} for q in sorted({max(1, ready // 2), ready})] if ready else []
    return out


@_for("request_reinforcements")
def _request_reinforcements(v):
    return [{"operation": op.pk} for op in operations.active().values()]


# --- comunicação (R-07) --------------------------------------------------------------------------------------------------------------------------
# Frases prontas, sem modelo de linguagem. Ninguém interpreta o texto: quem decide preço e aceite são as ações de sempre. Um Bot fala UMA vez por assunto, e não puxa conversa à toa.

@_for("send_message")
def _send_message(v):
    """Sobre uma proposta de contrato que ele fez e espera resposta há um dia: um lembrete ao outro lado."""
    out, said = [], set(Message.objects.filter(sender_id=v.player_id, contract__isnull=False).values_list("contract_id", flat=True))
    for p in v.parties():
        for c in Contract.objects.filter(status="proposed", created_at__lt=v.now - 86_400).filter(Q(party_a_kind=p["kind"], party_a_id=p["id"], proposed_by="a") | Q(party_b_kind=p["kind"], party_b_id=p["id"], proposed_by="b")).exclude(pk__in=said)[:3]:
            other = messaging.contract_sides(c)[1 if c.proposed_by == "a" else 0] - {v.player_id}
            out += [{"recipient": who, "contract": c.pk, "text": f"Olá! A proposta do contrato #{c.pk} está esperando a sua resposta."} for who in sorted(other)[:1]]
    return out


@_for("talk_requisition")
def _talk_requisition(v):
    """O interessado que tem o produto pergunta se o pedido continua de pé; quem pediu responde a quem ainda não teve resposta."""
    out = [{"requisition": t["requisition"], "talk": t["talk"], "text": "Sim, o pedido continua valendo nestas condições."} for t in messaging.talks(v.player_id) if t["open"] and t["leader"] and not any(m["mine"] for m in t["messages"])]
    if messaging.can_supply(v.player_id):
        have = {key for c in v.companies for key in StockItem.objects.filter(company=c, quantity__gt=0).values_list("product__key", flat=True)}
        out += [{"requisition": r, "text": "Tenho o produto. O pedido ainda está valendo?"} for r in Requisition.objects.filter(status="open", product__key__in=have).exclude(talks__seller_id=v.player_id).values_list("pk", flat=True)[:3]]
    return out


@_for("block_player")
def _block_player(v):
    """Quem escreveu três ou mais vezes sem que ele tenha respondido uma só."""
    from collections import Counter
    wrote = Counter(Message.objects.filter(recipient_id=v.player_id, talk__isnull=True).values_list("sender_id", flat=True))
    answered = set(Message.objects.filter(sender_id=v.player_id, talk__isnull=True).values_list("recipient_id", flat=True))
    return [{"player": p} for p, n in wrote.items() if n >= 3 and p not in answered]


@_for("unblock_player")
def _unblock_player(v):
    return [{"player": p} for p in Block.objects.filter(owner_id=v.player_id, at__lt=v.now - 30 * 86_400).values_list("blocked_id", flat=True)]


@_for("report_message")
def _report_message(v):
    """Denunciar exige julgar um texto, e Bot não lê texto: nunca denuncia."""
    return []
