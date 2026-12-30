"""
Formulários das ações do jogador (SITEMAP §1.3). Cada ação do Action Registry que exige alvo tem aqui os CAMPOS que montam esse alvo. É só apresentação: as opções são
atalhos do que o jogador pode ver, e quem valida é o registro, com a mesma regra dos Bots. Dinheiro é digitado em reais e vira centavos aqui.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Dict, List, Optional, Tuple

from budget import bonds
from budget.constants import MUNICIPAL_AREAS, Level
from budget.authority import provisional_of
from budget.govs import account_of, gov_of
from django.db.models import Q

from catalog.models import Product
from catalog import services as catalog
from companies import architects, jobs, params as company_params, production, stock
from companies.constants import CompanyStatus, CompanyType, PositionKind, PositionStatus
from companies.delegation import Permission, companies_run_by
from companies.models import Application, Company, Position, StockItem
from contracts.models import Contract
from core import clock as game_clock
from geography.constants import LABELS, Category
from geography.models import City, Lot, State
from insolvency import services as insolvency
from inventory import basket
from inventory.models import InventoryItem
from ledger.money import competence_day_of
from legislation import catalog as laws_catalog, laws
from legislation.models import Proposal, Suggestion
from legislation.proposals import proposer_refusal
from market import orders, pricing
from market.models import Offer
from military import params as military_params, supply
from military.constants import Facility
from messaging import services as messaging
from messaging.models import Block, Message
from military.models import Barracks, JoinRequest, Membership, Militia, Operation, Requisition, Soldier
from players.models import Player
from works import services as works
from politics.models import Candidacy, Election, GovernmentSeat, Mandate
from properties.rent import highest_renewal
from properties.models import Auction, Listing, LotTitle, RentListing, Unit
from politics import provisional
from procurement.params import BUYS
from schools import expansion, staff as school_staff, university
from schools.models import School, StaffApplication, StaffPosition
from schools.services import current_enrollment

from .texts import AREAS, CARGOS, FACILITIES, OFFICES, PARAM_SIDE, RANKS, law_value

Option = Tuple[Any, str]
MAX_OPTIONS = 300


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    kind: str = "int"                                   # choice | int | money | text | bool | json
    options: Optional[Callable[[int], List[Option]]] = None
    required: bool = True
    help: str = ""
    empty: str = ""                                     # código do motivo quando não há opção (sem ele: "Nada disponível")


def reais(cents: Any) -> str:
    value = f"{Decimal(int(cents or 0)) / 100:,.2f}"
    return "R$ " + value.replace(",", "·").replace(".", ",").replace("·", ".")


def player_name(player_id: int) -> str:
    return Player.objects.filter(pk=player_id).values_list("user__username", flat=True).first() or f"jogador {player_id}"


def party_name(kind: str, pk: int) -> str:
    if kind == "government":
        level, territory = gov_of(pk) or (Level.UNION, 0)
        place = {Level.UNION: None, Level.STATE: State, Level.MUNICIPALITY: City}[level]
        return "União" if place is None else f"{'Estado' if level is Level.STATE else 'Município'} de {place.objects.get(pk=territory).name}"
    return (Company.objects.filter(pk=pk).values_list("name", flat=True).first() or f"empresa {pk}") if kind == "company" else player_name(pk)


def my_companies(p: int) -> List[Company]:
    """As de que ele é Dono e as que administra com poderes dados pelo Dono."""
    return list(Company.objects.filter(Q(positions__holder_id=p, positions__kind=PositionKind.OWNER.value) | Q(pk__in=companies_run_by(p)), status=CompanyStatus.OPERATING.value).distinct().order_by("name", "pk"))


def owned_companies(p: int) -> List[Company]:
    return list(Company.objects.filter(positions__holder_id=p, positions__kind=PositionKind.OWNER.value, status=CompanyStatus.OPERATING.value).order_by("name", "pk"))


# --- opções ------------------------------------------------------------------------------------------------------------------------------

def _companies(p):
    return [(c.pk, c.name) for c in my_companies(p)]


def _stocked(p):
    keys = {r["product"] for c in my_companies(p) for r in stock.stock_of(c.pk)}
    return [(x.key, _priced(x)) for x in Product.objects.filter(key__in=keys).order_by("name")]


def _priced(product) -> str:
    """O produto com a faixa de preço que o Mercado aceita agora (P-03): o jogador sabe antes de tentar."""
    limits = pricing.limits_of(product)
    return product.name if limits is None else f"{product.name} · de {reais(limits.lowest)} a {reais(limits.highest)} (referência {reais(int(limits.reference))})"


def _my_orders(p):
    rows = (*orders.own("player", [p]), *orders.own("company", [c.pk for c in my_companies(p)]))
    return [(o.pk, f"{o.product.name} · {reais(o.unit_price_cents)} · faltam {o.remaining}") for o in rows]


def _orders_to_fill(p):
    """Só pedidos de produtos que alguma empresa do jogador tem em estoque: o filtro vem antes do limite."""
    mine = my_companies(p)
    have = list(StockItem.objects.filter(company__in=mine, quantity__gt=0).values_list("product__key", flat=True).distinct())
    return [(r["order"], f"{r['product_name']} · {reais(r['unit_price_cents'])} · {r['remaining']} un.") for r in orders.listing(products=have, exclude_companies=[c.pk for c in mine])] if have else []


def _my_offers(p):
    return [(o.pk, f"{o.company.name} · {o.product.name} · {reais(o.unit_price_cents)} · {o.remaining} un.")
            for o in Offer.objects.filter(company__in=my_companies(p), status="open").select_related("company", "product")]


def _builders(p):
    return [(c.pk, c.name) for c in my_companies(p) if c.type == CompanyType.CONSTRUCTION.value]


def _me_or_companies(p):
    return [({"kind": "player", "id": p}, "Eu")] + [({"kind": "company", "id": c.pk}, c.name) for c in my_companies(p)]


def _blocked(p):
    return list(Block.objects.filter(owner_id=p).order_by("blocked__user__username").values_list("blocked_id", "blocked__user__username"))


def _talkable(p):
    """Requisições abertas em que ele pode falar: as da própria milícia e, para quem tem Matriz ou Indústria, as dos outros. Sem dizer de qual milícia são: a negociação é anônima."""
    calls = Requisition.objects.filter(status="open").select_related("product")
    calls = calls if messaging.can_supply(p) else calls.filter(militia__leader_id=p)
    return [(r.pk, f"Requisição #{r.pk}: {r.quantity} {r.product.name}, {reais(r.unit_price_cents)} cada") for r in calls.order_by("-pk")[:MAX_OPTIONS]]


def _talks(p):
    return [(t["talk"], f"Requisição #{t['requisition']}, interessado nº {t['number']}") for t in messaging.talks(p) if t["open"] and t["leader"]]


def _received(p):
    return [(m.pk, f"nº {m.pk}, {'na requisição #' + str(m.talk.requisition_id) if m.talk_id else 'de ' + m.sender.user.username}: {m.text[:60]}") for m in Message.objects.filter(recipient_id=p, report__isnull=True).select_related("sender__user", "talk").order_by("-pk")[:MAX_OPTIONS]]


def _players(p):
    return list(Player.objects.exclude(pk=p).order_by("user__username").values_list("pk", "user__username")[:MAX_OPTIONS])


SEAT_NAMES = {"union": "Sede do Governo", "state": "Sede do Estado", "municipality": "Prefeitura"}


def _lots(p):
    rows = Lot.objects.select_related("neighborhood__city").order_by("neighborhood__city__name", "neighborhood__name", "pk")
    places = [(s.lot_id, f"{SEAT_NAMES[s.level]} · {s.lot.neighborhood.city.name} · {s.lot.neighborhood.name} · lote {s.lot_id}")
              for s in GovernmentSeat.objects.select_related("lot__neighborhood__city").order_by("level", "territory")]          # as sedes primeiro: é aonde se vai para se candidatar
    taken = {pk for pk, _ in places}
    return places + [(x.pk, f"{x.neighborhood.city.name} · {x.neighborhood.name} · lote {x.pk} ({LABELS[Category(x.category)]})") for x in rows.exclude(pk__in=taken)[:MAX_OPTIONS]]


def _my_items(p, **flt):
    return [(i.product.key, f"{i.product.name} ({i.quantity})") for i in InventoryItem.objects.filter(player_id=p, quantity__gt=0, **flt).select_related("product")]


def _food(p):
    """O que dá para comer: inventário e cesta inicial (D-20)."""
    options, box = _my_items(p, product__is_consumable=True), basket.view(p)
    if box is None or not box["remaining"]:
        return options
    return [(box["product"], f"{box['name']} (cesta inicial: {box['remaining']})")] + [o for o in options if o[0] != box["product"]]


def _positions(status, owner=False):
    def read(p):
        rows = Position.objects.filter(company__in=my_companies(p), status=status).select_related("company", "holder__user")
        rows = rows if owner else rows.exclude(kind=PositionKind.OWNER.value)
        return [(x.pk, f"{x.company.name} · {CARGOS[x.kind]} · {reais(x.salary)}" + (f" · {x.holder.user.username}" if x.holder_id else "")) for x in rows]
    return read


def _mural(p):
    return [(r["position"], f"{r['company_name'] if 'company_name' in r else party_name('company', r['company'])} · {CARGOS[r['kind']]} · {reais(r['salary_cents'] if 'salary_cents' in r else r['salary'])}")
            for r in jobs.mural(p, open_to_me=True, by_salary=True)]


def _applications(p):
    return [(r["application"], f"{c.name} · {player_name(r['applicant'] if 'applicant' in r else r['player'])}") for c in my_companies(p) for r in jobs.pending_applications(p, c.pk)]


def _my_applications(p):
    return [(a.pk, f"{a.position.company.name} · {CARGOS[a.position.kind]}") for a in Application.objects.filter(applicant_id=p, status="pending").select_related("position__company")]


def _products(p):
    out = {}
    for c in my_companies(p):
        for r in production.producible_products(c.pk):
            if r["available"]:
                out[r["product"]] = catalog.get_product(r["product"]).name
    return sorted(out.items(), key=lambda kv: kv[1])


def _all_products(p):
    return list(Product.objects.order_by("name").values_list("key", "name"))


def _projects(p):
    return [(k, getattr(v, "name", k)) for k, v in company_params.CONSTRUCTION_PROJECTS.items() if not k.startswith("public_")]


def _mine(p, kind: str, ident: str) -> Q:
    """Filtro "é meu ou de uma empresa minha", no banco e antes de qualquer limite."""
    return Q(**{kind: "player", ident: p}) | Q(**{kind: "company", f"{ident}__in": [c.pk for c in my_companies(p)]})


def _contracts(*statuses):
    def read(p):
        mine = _mine(p, "party_a_kind", "party_a_id") | _mine(p, "party_b_kind", "party_b_id") | Q(party_b_kind="government", party_b_id__in=[v["id"] for v, _ in _contract_parties(p) if v["kind"] == "government"])
        return [(c.pk, f"#{c.pk} {c.type}: {party_name(c.party_a_kind, c.party_a_id)} ↔ {party_name(c.party_b_kind, c.party_b_id)}")
                for c in Contract.objects.filter(mine, status__in=statuses).order_by("-pk")[:MAX_OPTIONS]]
    return read


def _government_accounts(p):
    return [(account_of(Level.UNION, 0).pk, "União")] + [(account_of(Level.MUNICIPALITY, c.pk).pk, f"Município de {c.name}") for c in City.objects.order_by("name")[:MAX_OPTIONS]]


def _public_products(p):
    return [(k, catalog.get_product(k).name) for goods in BUYS.values() for k in goods]


def _any_company(p):
    return [(c.pk, c.name) for c in Company.objects.filter(status="operating").order_by("name")[:MAX_OPTIONS]]


def _contract_parties(p):
    """Eu, minhas empresas e, se eu ocupar um cargo executivo, o meu governo."""
    m = Mandate.objects.filter(holder_id=p, ended_at__isnull=True, office__in=("president", "governor", "mayor")).first()
    if m is None:
        return _me_or_companies(p)
    level = {"president": Level.UNION, "governor": Level.STATE, "mayor": Level.MUNICIPALITY}[m.office]
    return [*_me_or_companies(p), ({"kind": "government", "id": account_of(level, 0 if level is Level.UNION else m.territory).pk}, "O meu governo")]


def _auctions(p):
    return [(a.pk, f"Lote {a.lot_id} · mínimo {reais(a.min_bid_cents)} · lance atual {reais(a.top_bid_cents) if a.top_bid_cents else 'nenhum'}")
            for a in Auction.objects.filter(status="open", ends_at__gt=game_clock.now()).order_by("ends_at")[:MAX_OPTIONS]]


def _liquidation(p):
    return [(r["lot"], f"{r.get('product') or 'terreno'} · mínimo {reais(r['min_bid_cents'])}") for r in insolvency.open_lots()]


def _my_lots(p):
    companies_ = [c.pk for c in my_companies(p)]
    rows = LotTitle.objects.filter(owner_kind="player", owner_id=p) | LotTitle.objects.filter(owner_kind="company", owner_id__in=companies_)
    return [(t.lot_id, f"Lote {t.lot_id} ({party_name(t.owner_kind, t.owner_id)})") for t in rows]


def _my_units(p):
    return [(u.pk, f"Lote {u.building.lot_id}, unidade {u.index}") for u in Unit.objects.filter(building__lot_id__in=[pk for pk, _ in _my_lots(p)]).select_related("building")]


def _rentals_to_renew(p):
    """Os aluguéis em que o jogador (ou empresa dele) é parte, com até quando vão, quanto se paga e o máximo que a lei deixa pedir na renovação."""
    from .details import day_label
    mine = _mine(p, "party_a_kind", "party_a_id") | _mine(p, "party_b_kind", "party_b_id")
    return [(c.pk, f"#{c.pk} lote {c.terms['lot']}: {reais(c.terms['amount_cents'])}, até {day_label(c.ends_on)}; na renovação, no máximo {reais(int(highest_renewal(c).value))}")
            for c in Contract.objects.filter(mine, type="rent", status__in=("active", "defaulted"), ends_on__isnull=False).order_by("ends_on")[:MAX_OPTIONS]]


def _residences(p):
    leased = [c.terms.get("lot") for c in Contract.objects.filter(type="rent", status="active", party_b_kind="player", party_b_id=p)]
    rented = [(u.pk, f"Lote {u.building.lot_id}, unidade {u.index} (alugada)") for u in Unit.objects.filter(building__lot_id__in=[x for x in leased if x]).select_related("building")]
    homes = [(u.pk, f"Lote {u.building.lot_id}, unidade {u.index}") for u in Unit.objects.filter(building__family="residential", building__lot_id__in=[pk for pk, _ in _my_lots(p)]).select_related("building")]
    return [(None, "Moradia inicial")] + homes + rented


def _listings(mine):
    def read(p):
        own = _mine(p, "seller_kind", "seller_id")
        return [(x.pk, f"Lote {x.lot_id} · {reais(x.price_cents)}") for x in Listing.objects.filter(own if mine else ~own, status="open").order_by("price_cents")[:MAX_OPTIONS]]
    return read


def _rentals(mine):
    def read(p):
        own = _mine(p, "landlord_kind", "landlord_id")
        return [(x.pk, f"Unidade {x.unit_id} · {reais(x.amount_cents)} · {x.frequency}")
                for x in RentListing.objects.filter(own if mine else ~own, status="open").order_by("amount_cents")[:MAX_OPTIONS]]
    return read


def _schools(p):
    here = current_enrollment(p)
    return [] if here is None else list(School.objects.filter(neighborhood_id=here.school.neighborhood_id).exclude(pk=here.school_id).values_list("pk", "name"))


def _seat(e) -> str:
    """Cargo e lugar de uma eleição."""
    if e.office == "governor":
        return f"Governador · {State.objects.filter(pk=e.territory).values_list('name', flat=True).first()}"
    if e.office == "mayor":
        return f"Prefeito · {City.objects.filter(pk=e.territory).values_list('name', flat=True).first()}"
    return OFFICES[e.office]


def _elections(status):
    return lambda p: [(e.pk, _seat(e)) for e in Election.objects.filter(status=status).order_by("office", "territory")]


def _candidates(p):
    return [(c.player_id, f"{c.player.user.username} ({_seat(c.election)})")
            for c in Candidacy.objects.filter(election__status="voting").select_related("player__user", "election")]


def _law_changes(p):
    """Um parâmetro por vez, mostrando o valor em vigor; os outros parâmetros da mesma lei seguem como estão."""
    now = laws.all_in_force()
    specs = [*laws_catalog.all_laws(), *(s for f in laws_catalog.families() for s in map(laws_catalog.get, laws_catalog.family_keys(f)) if s is not None)]
    return [({"law": s.key, "param": x.name}, f"{s.name}{PARAM_SIDE.get(x.name, '')} (em vigor: {law_value(x.name, {**s.defaults(), **now.get(s.key, {})}[x.name], s.key)})") for s in specs for x in s.params]


def _my_drafts(p):
    return [({"proposal": x.pk, "param": k}, f"#{x.pk} {x.law_key} · {k} = {v}") for x in Proposal.objects.filter(author_id=p, status="discussion") for k, v in (x.params or {}).items()]


def _company_parties(p):
    return [({"kind": "company", "id": c.pk}, c.name) for c in my_companies(p)]


def _other_companies(p):
    rows = Company.objects.filter(status=CompanyStatus.OPERATING.value).exclude(pk__in=[c.pk for c in my_companies(p)]).order_by("name")
    return [({"kind": "company", "id": pk}, name) for pk, name in rows.values_list("pk", "name")[:MAX_OPTIONS]]


def _player_parties(p):
    return [({"kind": "player", "id": pk}, name) for pk, name in _players(p)]


def _proposals(*statuses):
    return lambda p: [(x.pk, f"#{x.pk} {x.law_key}") for x in Proposal.objects.filter(status__in=statuses).order_by("-pk")[:MAX_OPTIONS]]


def _suggestions(p):
    return [(s.pk, f"#{s.pk} {s.law_key}") for s in Suggestion.objects.filter(status="pending").order_by("-pk")[:MAX_OPTIONS]]


def _governments(p):
    return [({"level": "union", "id": 0}, "União")] + [({"level": "state", "id": pk}, n) for pk, n in State.objects.order_by("name").values_list("pk", "name")] + [
        ({"level": "municipality", "id": pk}, n) for pk, n in City.objects.order_by("name").values_list("pk", "name")]


EXECUTIVE = {"president": Level.UNION, "governor": Level.STATE, "mayor": Level.MUNICIPALITY}


def _i_govern(p) -> List[Tuple[Level, int]]:
    return [(EXECUTIVE[office], territory or 0) for office, territory in Mandate.objects.filter(holder_id=p, ended_at__isnull=True, office__in=EXECUTIVE).values_list("office", "territory")]


def _my_governments(p):
    """Só os governos de que o jogador é titular: oferecer os outros seria convidar a uma recusa."""
    mine = {(level.value, 0 if level is Level.UNION else territory) for level, territory in _i_govern(p)}
    return [(g, name) for g, name in _governments(p) if (g["level"], g["id"]) in mine] if mine else []


def _my_cities(p):
    ids = [territory for level, territory in _i_govern(p) if level is Level.MUNICIPALITY]
    return list(City.objects.filter(pk__in=ids).order_by("name").values_list("pk", "name"))


def _cities_i_answer_for(p):
    """As de que é Prefeito e, para o essencial, as sem Prefeito por que responde (mandato do GD de 2026-12-27, 5.2)."""
    mayors = Mandate.objects.filter(office="mayor", ended_at__isnull=True).values_list("territory", flat=True)
    vacant = City.objects.exclude(pk__in=list(mayors)).order_by("name").values_list("pk", "name")
    return _my_cities(p) + [(pk, name) for pk, name in vacant if provisional_of(Level.MUNICIPALITY, pk) == p]


def _ranks(p):
    """Presidente nomeia o Marechal; Marechal, Generais; General, Capitães (19 §19.3)."""
    soldier = Soldier.objects.filter(player_id=p, ended_at__isnull=True).values_list("rank", flat=True).first()
    allowed = (["marshal"] if (Level.UNION, 0) in _i_govern(p) else []) + {"marshal": ["general"], "general": ["captain"]}.get(soldier, [])
    return [(rank, RANKS[rank]) for rank in allowed]


def _public_kinds(p):
    return [(k, f"{company_params.CONSTRUCTION_PROJECTS[k].name} · até {reais(int(works.price_ceiling(k).value))}") for k in works.kinds()]


def _lot_label(x):
    return f"{x.neighborhood.city.name} · {x.neighborhood.name} · lote {x.pk}"


def _public_lots(p):
    rows = Lot.objects.select_related("neighborhood__city").filter(category="institutional", occupation="empty", title__isnull=True, government_seats__isnull=True, barracks__isnull=True)
    return [(x.pk, _lot_label(x)) for x in rows.exclude(public_works__status__in=("open", "building")).order_by("neighborhood__city__name", "pk")[:MAX_OPTIONS]]


def _auctionable_lots(p):
    """Terrenos do Município de que o jogador é Prefeito: o filtro vem antes do limite."""
    cities = Mandate.objects.filter(holder_id=p, office="mayor", ended_at__isnull=True).values_list("territory", flat=True)
    rows = Lot.objects.select_related("neighborhood__city").filter(neighborhood__city_id__in=list(cities), occupation="empty", title__isnull=True, category__in=("residential", "commercial", "industrial", "rural"))
    return [(x.pk, f"{_lot_label(x)} ({LABELS[Category(x.category)]})") for x in rows.exclude(auctions__status="open").order_by("category", "pk")[:MAX_OPTIONS]]


def _open_works(p):
    return [(w["work"], f"{w['name']} · {w['city']} · {reais(w['price_cents'])}") for w in works.listing("open")]


def _active_works(p):
    return [(w["work"], f"{w['name']} · {w['city']} · {reais(w['price_cents'])}") for w in works.listing() if w["status"] in ("open", "building")]


def _courses(p):
    return [(c["course"], f"{c['name']} · {c['days']} dias" + (f" · {c['days_done']} já cumpridos" if c["days_done"] else "")) for c in university.view(p)["courses"] if not c["graduated"]]


def _teacher_openings(p):
    return [(o["position"], f"{o['school']} · {o['city']} · {reais(o['salary'])}") for o in school_staff.openings()]


def _public_schools(p):
    """Só as escolas que o jogador administra: as da cidade de que é Prefeito e a que dirige."""
    cities = list(Mandate.objects.filter(holder_id=p, office="mayor", ended_at__isnull=True).values_list("territory", flat=True))
    rows = School.objects.select_related("neighborhood__city").filter(kind="public").filter(Q(neighborhood__city_id__in=cities) | Q(staff__holder_id=p, staff__kind="director", staff__status="filled"))
    return [(s.pk, f"{s.name} · {s.neighborhood.city.name}") for s in rows.distinct().order_by("name")[:MAX_OPTIONS]]


def _school_supplies(p):
    rows = Offer.objects.filter(status="open", product__key="school_supplies").exclude(company__type="retail").select_related("company").order_by("unit_price_cents", "pk")[:MAX_OPTIONS]
    return [(o.pk, f"{o.company.name} · {reais(o.unit_price_cents)} · {o.remaining} un.") for o in rows]


def _all_courses(p):
    return [(c.key, c.name) for c in university.COURSES.values()]


def _private_schools(p):
    return [(s.pk, s.name) for s in School.objects.filter(company__in=[c.pk for c in my_companies(p)], closed_at=None).order_by("name")]


def _any_school_i_run(p):
    return [*_public_schools(p), *_private_schools(p)]


def _expansions(*statuses):
    return lambda p: [(r["expansion"], f"{r['name']} → {r['to_stars']}★ · {reais(r['price_cents'])} · Construtora {r['min_stars']}★ ou mais") for r in expansion.listing(MAX_OPTIONS) if r["status"] in statuses]


def _own_companies(p):
    return [(c.pk, c.name) for c in owned_companies(p)]


def _administrators(p):
    rows = Position.objects.filter(company__in=[c.pk for c in owned_companies(p)], kind=PositionKind.ADMINISTRATOR.value, status=PositionStatus.FILLED.value).select_related("holder__user", "company")
    return [(r.holder_id, f"{r.holder.user.username} · {r.company.name}") for r in rows.order_by("pk")[:MAX_OPTIONS]]


def _architects(p):
    return list(Player.objects.filter(diplomas__course="architecture").exclude(pk=p).order_by("user__username").values_list("pk", "user__username")[:MAX_OPTIONS])


def _luxury(p):
    return [(k, company_params.CONSTRUCTION_PROJECTS[k].name) for k in sorted(company_params.ARCHITECT_PROJECTS)]


def _architect_offers(*statuses):
    def read(p):
        rows = {r["proposal"]: r for r in architects.view(architect_id=p)}
        for c in my_companies(p):
            rows.update({r["proposal"]: r for r in architects.view(company_id=c.pk)})
        return [(k, f"{r['company_name']} · {r['project_name']} · {reais(r['fee_cents'])}") for k, r in rows.items() if r["status"] in statuses]
    return read


PERMISSIONS = {Permission.HIRE: "Pode contratar?", Permission.DISMISS: "Pode demitir?", Permission.SALARIES: "Pode definir salários?", Permission.PRODUCTION: "Pode decidir a produção?", Permission.STOCK: "Pode mexer no estoque?",
               Permission.PURCHASES: "Pode comprar?", Permission.SALES: "Pode vender?", Permission.OFFERS: "Pode anunciar?"}


def _teacher_applications(p):
    rows = StaffApplication.objects.select_related("player__user", "position").filter(pending=True, position__status="open", position__school__in=[pk for pk, _ in _public_schools(p)])
    return [(a.pk, f"{a.player.user.username} · {reais(a.position.salary)}") for a in rows.order_by("pk")[:MAX_OPTIONS]]


def _school_staff(p):
    rows = StaffPosition.objects.select_related("holder__user", "school").filter(school__in=[pk for pk, _ in _public_schools(p)]).exclude(status="closed")
    return [(s.pk, f"{'Diretor' if s.kind == 'director' else 'Professor'} · {s.holder.user.username if s.holder_id else 'vaga aberta'} · {s.school.name}") for s in rows.order_by("school_id", "pk")[:MAX_OPTIONS]]


def _bonds(p):
    return [(b["bond"], f"{b['government']['level']} · {reais(b['principal_cents'])} → {reais(b['total_due_cents'])} em {b['term_days']} dias") for b in bonds.offers()]


def _provisional_candidates(p):
    return [(pk, player_name(pk)) for pk in provisional.view().get("electable", ())]


def _food_offers(p):
    rows = Offer.objects.filter(status="open", company__type="retail", product__food__nutrition_amount__gt=0).select_related("product", "company").order_by("unit_price_cents", "pk")[:MAX_OPTIONS]
    return [(o.pk, f"{o.company.name} · {o.product.name} · {reais(o.unit_price_cents)} · {o.remaining} un.") for o in rows]


def _cities(p):
    return list(City.objects.order_by("name").values_list("pk", "name"))


def _barracks(p):
    return [(b.pk, f"{b.city.name} · {b.vacancies} vaga(s)") for b in Barracks.objects.select_related("city")]


def _soldiers(p):
    return [(s.player_id, f"{s.player.user.username} ({RANKS[s.rank]})") for s in Soldier.objects.filter(ended_at__isnull=True).select_related("player__user")[:MAX_OPTIONS]]


def _militias(p):
    return list(Militia.objects.order_by("name").values_list("pk", "name")[:MAX_OPTIONS])


def _facilities(p):
    m = Militia.objects.filter(leader_id=p).first()
    return [(f.value, f"{FACILITIES[f.value]} {getattr(m, f.value)} → {getattr(m, f.value) + 1} · {reais(military_params.FACILITY_COST_CENTS[getattr(m, f.value) + 1])}")
            for f in Facility if m is not None and getattr(m, f.value) < military_params.MAX_FACILITY]


def _militia_recipes(p):
    return [(k, f"{catalog.get_product(k).name} (usa {', '.join(i.name for i in catalog.recipe_of(k).inputs)})") for k in supply.RECIPES]


def _requisition_products(p):
    return [(x.key, f"{x.name} · referência {reais(int(limits.reference))}") for x in supply.requisition_products() if (limits := pricing.limits_of(x)) is not None]


def _requisition_label(r):
    return f"{r['quantity']} × {r['name']} a {reais(r['unit_price_cents'])}"


def _open_requisitions(p):
    return [(r["requisition"], _requisition_label(r)) for r in supply.listing(MAX_OPTIONS)]


def _my_requisitions(p):
    m = Militia.objects.filter(leader_id=p).first()
    return [(r["requisition"], _requisition_label(r)) for r in supply.own_requisitions(m.pk) if r["status"] == "open"] if m is not None else []


def _suppliers(p):
    return [(c.pk, c.name) for c in my_companies(p) if c.type in ("matrix", "industrial")]


def _operation_label(op):
    return f"{op.militia.name} em {op.city.name}" + (" (Sede do Governo)" if op.seat else "")


def _running_operations(p):
    return [(op.pk, _operation_label(op)) for op in Operation.objects.select_related("militia", "city").filter(status="active").order_by("pk")]


def _militia_operations(p):
    return [(op.pk, _operation_label(op)) for op in Operation.objects.select_related("militia", "city").filter(status="active", militia__memberships__player_id=p, militia__memberships__ended_at__isnull=True)]


def _militia_requests(p):
    return [(r.pk, r.player.user.username) for r in JoinRequest.objects.filter(militia__leader_id=p, status="pending").select_related("player__user")]


def _militia_members(p):
    return [(m.player_id, m.player.user.username) for m in Membership.objects.filter(militia__leader_id=p, ended_at__isnull=True).exclude(player_id=p).select_related("player__user")]


def fixed(*pairs: Option):
    return lambda p: list(pairs)


FREQUENCY = fixed(("daily", "Por dia"), ("weekly", "Por semana"), ("monthly", "Por mês"))
TYPES = fixed(("matrix", "Matriz"), ("industrial", "Industrial"), ("retail", "Varejo"), ("construction", "Construtora"), ("services", "Serviços"))
KINDS = fixed(("worker", "Funcionário"), ("salesperson", "Vendedor"), ("engineer", "Engenheiro"), ("lawyer", "Advogado"))
USES = fixed(("residential", "Residencial"), ("commercial", "Comercial"), ("industrial", "Industrial"), ("institutional", "Institucional"), ("special", "Especial"), ("rural", "Rural"))


def C(name, label, options, **kw):
    return Field(name, label, "choice", options, **kw)


def M(name, label, **kw):
    return Field(name, label, "money", **kw)


_LAW = (C("change", "O que mudar", _law_changes), Field("value", "Novo valor", "text"), Field("description", "Justificativa", "text", required=False))
_SCHEDULE = (C("frequency", "Frequência", fixed(("once", "Uma vez"), ("daily", "Por dia"), ("weekly", "Por semana"), ("monthly", "Por mês"))),
             Field("starts_on", "Começa em (dias a partir de hoje)", "day"), Field("ends_on", "Termina em (dias a partir de hoje)", "day", required=False),
             M("penalty_cents", "Multa por quebra (R$)", required=False))

OFFICE = "NOT_OFFICE_HOLDER"

# Ações cujo alvo é um valor simples: o único campo é o próprio alvo.
SCALAR = {"travel": C("lot", "Destino", _lots), "consume": C("product", "Item", _food)}

FIELDS: Dict[str, Tuple[Field, ...]] = {
    "send_message": (C("recipient", "Para", _players), C("contract", "Sobre um contrato", _contracts("proposed", "active", "defaulted"), required=False), Field("text", "Mensagem", "long")),
    "talk_requisition": (C("requisition", "Requisição", _talkable), C("talk", "Responder a (só para quem pediu)", _talks, required=False), Field("text", "Mensagem", "long")), "block_player": (C("player", "Jogador", _players),), "unblock_player": (C("player", "Jogador", _blocked),),
    "report_message": (C("message", "Mensagem", _received), Field("reason", "Por que está denunciando", "text")),
    "send_item": (C("recipient", "Para", _players), C("product", "Item", _my_items), Field("quantity", "Quantidade")),
    "auto_consumption": (Field("enabled", "Ligar", "bool"), C("preferred", "Alimento preferido", lambda p: [(None, "Sem preferência")] + _food(p))),
    "change_school": (C("school", "Escola", _schools),),
    "enroll_course": (C("course", "Curso", _courses),), "leave_course": (), "resign_school": (),
    "apply_teacher": (C("position", "Vaga", _teacher_openings),), "open_teacher_position": (C("school", "Escola", _public_schools), M("salary_cents", "Salário por Trabalhar (R$)")),
    "hire_teacher": (C("application", "Candidatura", _teacher_applications),), "dismiss_school_staff": (C("position", "Quem", _school_staff),),
    "set_school_budget": (C("school", "Escola", _public_schools), M("amount_cents", "Orçamento de 30 dias (R$)", help="Vale para salários e materiais; o que sobrar não acumula")),
    "set_school_salary": (C("position", "Cargo", _school_staff), M("salary_cents", "Novo salário por Trabalhar (R$)")),
    "buy_school_materials": (C("school", "Escola", _public_schools), C("offer", "Oferta", _school_supplies), Field("quantity", "Quantidade")),
    "set_course_price": (C("city", "Cidade", _my_cities, empty=OFFICE), C("course", "Curso", _all_courses), M("price_cents", "Preço do curso (R$)")),
    "set_school_tuition": (C("school", "Escola", _private_schools), M("daily_cents", "Mensalidade cobrada por dia (R$)")),
    "supply_private_school": (C("school", "Escola", _private_schools), Field("quantity", "Quantidade", help="Sai do estoque da empresa")),
    "open_school_expansion": (C("school", "Escola", _any_school_i_run), M("price_cents", "Quanto pagar à Construtora (R$)")),
    "cancel_school_expansion": (C("expansion", "Ampliação", _expansions("open", "building")),),
    "take_school_expansion": (C("expansion", "Ampliação", _expansions("open")), C("company", "Construtora", _builders)),
    "grant_administrator": (C("company", "Empresa", _own_companies), C("player", "Administrador", _administrators), *(Field(f"may_{p.value}", label, "choice", fixed(("yes", "Sim"), ("no", "Não"))) for p, label in PERMISSIONS.items()),
                            M("daily_limit_cents", "Limite de gasto por dia (R$)")),
    "revoke_administrator": (C("company", "Empresa", _own_companies), C("player", "Administrador", _administrators)),
    "offer_architect_project": (C("company", "Construtora", _builders), C("player", "Arquiteto", _architects), C("project", "Obra", _luxury), M("fee_cents", "Honorário (R$)")),
    "accept_architect_project": (C("proposal", "Projeto", _architect_offers("offered")),),
    "end_architect_project": (C("proposal", "Projeto", _architect_offers("offered", "accepted")),),
    "appoint_director": (C("school", "Escola", _public_schools), C("player", "Diretor", _players), M("salary_cents", "Salário por Trabalhar (R$)")),
    "found_company": (C("type", "Tipo", TYPES), Field("name", "Nome", "text"), M("owner_salary_cents", "Salário do Dono por dia (R$)")),
    "fund_company": (C("company", "Empresa", _companies), M("amount_cents", "Valor (R$)")),
    "upgrade_company": (C("company", "Empresa", _companies),),
    "renounce_owner_pay": (C("company", "Empresa", _companies),),
    "reactivate_owner_pay": (C("company", "Empresa", _companies),),
    "distribute_profit": (C("company", "Empresa", _companies), M("amount_cents", "Valor (R$)")),
    "open_position": (C("company", "Empresa", _companies), C("kind", "Cargo", KINDS), M("salary_cents", "Salário por Trabalhar (R$)"),
                      *(Field(f"needs_{k}", name, required=False) for k, name in (("intelligence", "Inteligência mínima"), ("physical", "Físico mínimo"), ("charisma", "Carisma mínimo")))),
    "close_position": (C("position", "Vaga", _positions(PositionStatus.OPEN.value)),),
    "dismiss_employee": (C("position", "Funcionário", _positions(PositionStatus.FILLED.value)),),
    "apply_position": (C("position", "Vaga", _mural),), "withdraw_application": (C("application", "Candidatura", _my_applications),),
    "approve_application": (C("application", "Candidato", _applications),), "reject_application": (C("application", "Candidato", _applications),),
    "set_production": (C("company", "Empresa", _companies), C("product", "Produto", _products)),
    "start_construction": (C("company", "Construtora", _builders), C("project", "Projeto", _projects), C("lot", "Lote", _my_lots, required=False)),
    "set_company_location": (C("company", "Empresa", _companies), C("lot", "Lote", lambda p: [(None, "Sem local")] + _my_lots(p))),
    "bid_liquidation": (C("lot", "Ativo", _liquidation), C("bidder", "Em nome de", _me_or_companies), M("amount_cents", "Lance (R$)")),
    "propose_contract:supply": (C("role", "Você vai", fixed(("seller", "Fornecer"), ("buyer", "Comprar"))), C("proposer", "Sua empresa", _company_parties),
                                C("counterparty", "Com a empresa", _other_companies), C("product", "Produto", _all_products), Field("quantity", "Quantidade por entrega"),
                                M("unit_price_cents", "Preço por unidade (R$)"), *_SCHEDULE),
    "propose_contract:government": (C("role", "Você vai", fixed(("seller", "Fornecer ao governo"), ("buyer", "Comprar pelo governo"))), C("company", "Empresa", _any_company), C("government", "Governo", _government_accounts),
                                    C("product", "Produto", _public_products), Field("quantity", "Quantidade por entrega"), M("unit_price_cents", "Preço por unidade (R$)"), *_SCHEDULE),
    "supply_school": (C("school", "Escola", _public_schools), Field("quantity", "Quantidade")),
    "propose_contract:loan": (C("role", "Você vai", fixed(("lender", "Emprestar"), ("borrower", "Tomar emprestado"))), C("counterparty", "Com", _player_parties),
                              M("principal_cents", "Valor (R$)"), Field("interest_pct", "Juros totais (%)", "text"), Field("installments", "Parcelas"),
                              C("frequency", "Frequência", FREQUENCY)),
    "buy_offer": (Field("offer", "Número da oferta", help="Está na lista de ofertas desta página"), Field("quantity", "Quantidade"), C("buyer", "Para", _me_or_companies)),
    "create_offer": (C("company", "Empresa", _companies), C("product", "Produto", _stocked), Field("quantity", "Quantidade"), M("unit_price_cents", "Preço por unidade (R$)")),
    "cancel_offer": (C("offer", "Oferta", _my_offers),),
    "create_order": (C("buyer", "Quem compra", _me_or_companies), C("product", "Produto", _all_products), Field("quantity", "Quantidade"),
                     M("unit_price_cents", "Preço por unidade (R$)", help="O valor total fica reservado até a entrega ou o cancelamento")),
    "fill_order": (C("order", "Pedido", _orders_to_fill), C("company", "Vender por", _companies), Field("quantity", "Quantidade")),
    "cancel_order": (C("order", "Meu pedido", _my_orders),),
    "accept_contract": (C("contract", "Proposta", _contracts("proposed")), C("party", "Em nome de", _contract_parties)),
    "decline_contract": (C("contract", "Proposta", _contracts("proposed")), C("party", "Em nome de", _contract_parties)),
    "withdraw_contract": (C("contract", "Proposta", _contracts("proposed")), C("party", "Em nome de", _contract_parties)),
    "break_contract": (C("contract", "Contrato", _contracts("active", "defaulted")), C("party", "Em nome de", _contract_parties)),
    "bid_auction": (C("auction", "Leilão", _auctions), C("bidder", "Em nome de", _me_or_companies), M("amount", "Lance (R$)")),
    "list_property": (C("lot", "Lote", _my_lots), C("owner", "Dono", _me_or_companies), M("price", "Preço (R$)")),
    "unlist_property": (C("listing", "Anúncio", _listings(True)), C("party", "Em nome de", _me_or_companies)),
    "buy_property": (C("listing", "Imóvel", _listings(False)), C("party", "Em nome de", _me_or_companies)),
    "set_residence": (C("unit", "Moradia", _residences),),
    "list_rent": (C("unit", "Unidade", _my_units), C("owner", "Dono", _me_or_companies), M("amount", "Aluguel (R$)"), C("frequency", "Cobrança", FREQUENCY)),
    "unlist_rent": (C("listing", "Anúncio", _rentals(True)), C("owner", "Dono", _me_or_companies)),
    "rent_unit": (C("listing", "Anúncio", _rentals(False)), C("tenant", "Inquilino", _me_or_companies),
                  Field("starts_on", "Começa em (dias a partir de hoje)", "day"), Field("ends_on", "Termina em (dias a partir de hoje)", "day")),
    "renew_rent": (C("contract", "Aluguel", _rentals_to_renew), C("party", "Em nome de", _contract_parties), M("amount", "Novo aluguel (R$)"), Field("ends_on", "Novo fim (dias a partir de hoje)", "day")),
    "change_lot_use": (C("lot", "Lote", _my_lots), C("owner", "Dono", _me_or_companies), C("use", "Novo uso", USES)),
    "register_candidacy": (C("election", "Eleição", _elections("registration")),),
    "vote": (C("election", "Eleição", _elections("voting")), C("candidate", "Candidato", _candidates)),
    "name_substitute": (C("player", "Substituto", lambda p: [(None, "Ninguém")] + _players(p)),),
    "propose_law": (C("change", "O que mudar", lambda p: _law_changes(p) if proposer_refusal(p) is None else [], empty="NOT_A_PROPOSER"), *_LAW[1:]), "suggest_law": _LAW,
    "edit_proposal": (C("change", "O que mudar", _my_drafts), Field("value", "Novo valor", "text"), Field("description", "Justificativa", "text", required=False)),
    "withdraw_proposal": (C("proposal", "Proposta", _proposals("discussion")),),
    "cast_vote": (C("proposal", "Proposta", _proposals("voting", "override_voting")), C("choice", "Voto", fixed(("yes", "Sim"), ("no", "Não"), ("abstain", "Abstenção")))),
    "sanction_proposal": (C("proposal", "Proposta", _proposals("sanction")),),
    "veto_proposal": (C("proposal", "Proposta", _proposals("sanction")), Field("justification", "Justificativa", "text", required=False)),
    "adopt_suggestion": (C("suggestion", "Sugestão", _suggestions),), "dismiss_suggestion": (C("suggestion", "Sugestão", _suggestions),),
    "choose_provisional_president": (C("deputy", "Deputado", _provisional_candidates),),
    "set_hospital_policy": (C("city", "Cidade", _my_cities, empty=OFFICE), Field("copay_percent", "Parte do paciente (%)", help="De 0 a 50% do custo da comida; ele paga só o que tiver"),
                            Field("reserve_days", "Dias de reserva desejados", help="A página do Governo mostra quantos dias o estoque cobre")),
    "buy_hospital_food": (C("city", "Cidade", _cities_i_answer_for, empty=OFFICE), C("offer", "Oferta", _food_offers), Field("quantity", "Quantidade")),
    "create_public_work": (C("government", "Governo", _my_governments, empty=OFFICE), C("kind", "O que construir", _public_kinds), C("lot", "Lote público", _public_lots), M("price_cents", "Preço (R$)"),
                           Field("goal", "Objetivo", "text")),
    "take_public_work": (C("work", "Obra", _open_works), C("company", "Construtora", _builders)), "cancel_public_work": (C("work", "Obra", _active_works),),
    "open_public_auction": (C("lot", "Terreno público", _auctionable_lots),),
    "budget_transfer": (C("from", "De", _my_governments, empty=OFFICE), C("to", "Para", _governments), M("amount", "Valor (R$)"), Field("reason", "Motivo", "text", required=False)),
    "set_budget_plan": (C("city", "Cidade", _my_cities, empty=OFFICE), *(M(f"area_{a.value}", f"{AREAS[a.value]} (R$)", required=False) for a in MUNICIPAL_AREAS)),
    "confirm_budget_plan": (C("city", "Cidade", _my_cities, empty=OFFICE),),
    "issue_bond": (C("government", "Governo", _my_governments, empty=OFFICE), M("principal_cents", "Valor (R$)"), Field("interest_rate", "Juros totais (%)", "text"), Field("term_days", "Prazo (dias)")),
    "withdraw_bond": (C("bond", "Título", _bonds),), "buy_bond": (C("bond", "Título", _bonds),),
    "set_army_vacancies": (C("barracks", "Quartel", lambda p: _barracks(p) if (Level.UNION, 0) in _i_govern(p) else [], empty="NOT_PRESIDENT"), Field("quantity", "Vagas")),
    "enlist": (C("barracks", "Quartel", _barracks),),
    "appoint_officer": (C("player", "Militar", _soldiers), C("rank", "Patente", _ranks, empty="CANNOT_APPOINT")),
    "found_militia": (Field("name", "Nome", "text"),), "request_militia": (C("militia", "Milícia", _militias),),
    "decide_militia_request": (C("request", "Pedido", _militia_requests), Field("approve", "Aprovar", "bool")),
    "lead_militia": (C("player", "Membro", _militia_members), C("act", "Ato", fixed(("remove", "Remover"), ("successor", "Designar sucessor"), ("transfer", "Passar a liderança")))),
    "set_militia_anonymity": (Field("anonymous", "Ocultar membros", "bool"),),
    "donate_militia": (C("militia", "Milícia", _militias), M("amount_cents", "Valor (R$)")),
    "upgrade_militia": (C("facility", "O que melhorar", _facilities),),
    "militia_produce": (C("product", "O que produzir", _militia_recipes),),
    "open_requisition": (C("product", "Produto", _requisition_products), Field("quantity", "Quantidade"), M("unit_price_cents", "Preço por unidade (R$)")),
    "cancel_requisition": (C("requisition", "Requisição", _my_requisitions),),
    "fill_requisition": (C("requisition", "Requisição", _open_requisitions), C("company", "Empresa", _suppliers)),
    "declare_operation": (C("city", "Cidade", _cities), C("kind", "Tipo", fixed(("peaceful", "Pacífica"), ("violent", "Violenta"))),
                          Field("seat", "Mirar a Sede do Governo", "bool", help="Só na capital do país: a vitória depõe o Presidente")),
    "join_operation": (C("operation", "Ação", _militia_operations),),
    "mobilize_soldiers": (C("operation", "Ação", _running_operations), Field("quantity", "Militares")),
    "request_reinforcements": (C("operation", "Ação", _running_operations),),
}


class BadInput(ValueError):
    pass


def fields_of(action_id: str) -> Tuple[Field, ...]:
    return (SCALAR[action_id],) if action_id in SCALAR else FIELDS.get(action_id, ())


def dump(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


CHECK_UP_TO = 40                    # opções conferidas uma a uma no registro quando o formulário só tem uma escolha; acima disso a página ficaria cara
PROBES = {"found_militia": {"name": "Milícia Nova"}}                     # alvo de exemplo, para saber antes de digitar se a pessoa pode fazer isto


def refine(player_id: int, action_id: str, form: List[Dict[str, Any]]) -> Optional[str]:
    """Tira do formulário de UMA escolha o que o registro recusaria agora. Se não sobra nada, devolve o motivo (o mesmo que a tentativa daria)."""
    from players import registry
    if action_id in PROBES:
        check = registry.check_action(player_id, action_id, PROBES[action_id])
        return None if check.available or check.code == "NAME_TAKEN" else check.code
    if len(form) != 1 or form[0]["kind"] != "choice" or action_id in SCALAR or not 0 < len(form[0]["options"]) <= CHECK_UP_TO:
        return None
    options = form[0]["options"]
    targets = [_shape(action_id, {form[0]["name"]: json.loads(v)}, player_id) for v, _ in options]
    accepted = {dump(t) for t in registry.accepted_targets(player_id, action_id, targets)}
    form[0]["options"] = [o for o, t in zip(options, targets) if dump(t) in accepted]
    return None if form[0]["options"] else registry.check_action(player_id, action_id, targets[0]).code


def rendered(player_id: int, action_id: str) -> List[Dict[str, Any]]:
    """Os campos prontos para o template, com as opções deste jogador."""
    return [{"name": f.name, "label": f.label, "kind": f.kind, "required": f.required, "help": f.help, "empty": f.empty,
             "options": [(dump(v), label) for v, label in f.options(player_id)] if f.options else []} for f in fields_of(action_id)]


def _read(f: Field, raw: Optional[str]) -> Any:
    if f.kind == "bool":
        return raw is not None
    if raw is None or not raw.strip():
        if f.required:
            raise BadInput(f"Preencha “{f.label}”.")
        return None
    raw = raw.strip()
    try:
        if f.kind == "choice":
            return json.loads(raw)
        if f.kind == "money":
            cents = Decimal(raw.replace("R$", "").strip().replace(".", "").replace(",", ".") if "," in raw else raw) * 100
            if cents != cents.to_integral_value():
                raise BadInput(f"“{f.label}”: use no máximo duas casas decimais.")
            return int(cents)
        if f.kind == "int":
            return int(raw)
        if f.kind == "day":
            return competence_day_of(game_clock.now()) + int(raw)
    except (InvalidOperation, ValueError) as e:
        if isinstance(e, BadInput):
            raise
        raise BadInput(f"“{f.label}” não é um valor válido.") from None
    return raw


def _number(raw: str) -> Any:
    raw = raw.strip().replace(",", ".")
    return int(raw) if raw.lstrip("-").isdigit() else raw


def _shape(form_id: str, out: Dict[str, Any], player_id: int) -> Dict[str, Any]:
    """Junta os campos amigáveis no alvo que a ação espera."""
    if form_id == "propose_contract:supply":
        terms = {k: out.pop(k) for k in ("product", "quantity", "unit_price_cents")}
        return {"type": "supply", "terms": terms, **out}
    if form_id == "propose_contract:government":
        terms = {k: out.pop(k) for k in ("product", "quantity", "unit_price_cents")}
        company, government = {"kind": "company", "id": out.pop("company")}, {"kind": "government", "id": out.pop("government")}
        mine, other = (company, government) if out["role"] == "seller" else (government, company)
        return {"type": "government", "proposer": mine, "counterparty": other, "terms": terms, **out}
    if form_id == "propose_contract:loan":
        terms = {k: out.pop(k) for k in ("principal_cents", "interest_pct", "installments")}
        try:
            terms["interest_rate"] = str(Decimal(str(_number(terms.pop("interest_pct")))) / 100)
        except InvalidOperation:
            raise BadInput("“Juros totais (%)” não é um valor válido.") from None
        return {"type": "loan", "proposer": {"kind": "player", "id": player_id}, "terms": terms, **out}
    if form_id == "set_budget_plan":
        return {"city": out["city"], "lines": {k[5:]: v for k, v in out.items() if k.startswith("area_")}}
    if form_id == "open_position":
        return {**{k: v for k, v in out.items() if not k.startswith("needs_")}, "requirements": {k[6:]: v for k, v in out.items() if k.startswith("needs_")}}
    if form_id == "grant_administrator":
        return {**{k: v for k, v in out.items() if not k.startswith("may_")}, "permissions": [k[4:] for k, v in out.items() if k.startswith("may_") and v == "yes"]}
    if form_id == "issue_bond":
        try:
            out["interest_rate"] = str(Decimal(str(_number(out["interest_rate"]))) / 100)
        except InvalidOperation:
            raise BadInput("“Juros totais (%)” não é um valor válido.") from None
    if "change" in out:
        change, value = out.pop("change"), _number(out.pop("value"))
        if "law" in change:
            base, key = {x.name: laws.value(change["law"], x.name) for x in laws_catalog.get(change["law"]).params}, {"law": change["law"]}
        else:
            row = Proposal.objects.filter(pk=change["proposal"]).first()
            base, key = dict(row.params or {}) if row else {}, {"proposal": change["proposal"]}
        return {**key, "params": {**base, change["param"]: value}, **out}
    return out


def target_from(action_id: str, data, player_id: int) -> Any:
    """Monta o alvo a partir do formulário. Não valida regra de jogo: isso é do Action Registry."""
    if action_id in SCALAR:
        return _read(SCALAR[action_id], data.get(SCALAR[action_id].name))
    out: Dict[str, Any] = {}
    for f in FIELDS.get(action_id, ()):
        value = _read(f, data.get(f.name))
        blank = not (data.get(f.name) or "").strip()
        if value is None and not f.required and blank:
            continue
        out[f.name] = value
    return _shape(action_id, out, player_id)
