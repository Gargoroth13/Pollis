"""
O que cada área mostra (só leitura, dos mesmos serviços do jogo). Um painel devolve {título: dado}; número composto vem com o detalhamento de `20`.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List

from django.db.models import Q

from budget import fiscal
from budget.constants import Level
from companies import finance, jobs, stock
from companies.constants import PositionStatus
from companies.models import Position
from contracts import services as contracts
from contracts.constants import PartyKind
from core import clock as game_clock
from core.timeline import describe
from geography.models import City, State
from history import views as history
from insolvency import services as insolvency
from hospital import services as hospital
from inventory import basket, services as inventory
from ledger import services as ledger
from legislation import catalog as laws_catalog, laws
from legislation.models import Proposal
from market import stats
from military import services as military
from military.models import Militia
from players import services as players
from politics import rules as politics, services as politics_services
from politics.constants import Office
from properties import public_land
from rankings.live import net_worth_of
from schools.quality import quality_of
from procurement import services as procurement
from schools import staff as school_staff, university
from schools.services import current_enrollment
from skills.services import get_skill_snapshot
from works import services as works

from .fields import my_companies, party_name, player_name, reais


def _pct(x) -> str:
    return f"{float(x):.0f}%"


def _explained(ex) -> Dict[str, Any]:
    """`20`: o valor e a conta que o formou."""
    return {"valor": _n(ex.value), "como se chega a ele": [{"fator": s.key.replace("_", " "), "conta": CALC[s.kind.value], "quanto": _n(s.amount), "resultado": _n(s.result)} for s in ex.steps]}


def state(p: int) -> Dict[str, Any]:
    """Resumo do topo de todas as páginas."""
    snap = players.get_snapshot(p)
    return {"money": reais(ledger.available_of(ledger.player_account(p).pk)), "energy": float(snap.energy), "health": float(snap.health), "nutrition": float(snap.nutrition),
            "qol": _n(snap.qol_current.value), "when": describe(snap.at), "alerts": _alerts(p, snap), "snapshot": snap}


def _alerts(p: int, snap) -> List[str]:
    out = []
    if snap.hospitalized:
        out.append("Você está hospitalizado.")
    if snap.health_critical:
        out.append("Saúde crítica: alimente-se e descanse.")
    if snap.burnout_active:
        out.append("Burnout: faça uma pausa com Lazer.")
    if snap.nutrition < 40 and not snap.hospitalized:
        out.append("Você está com fome.")
    for c in my_companies(p):
        s = finance.state_of(c.pk)
        if s is not finance.FinancialState.REGULAR:
            out.append(f"{c.name}: {_FINANCE[s.value]}.")
    waiting = _waiting(p)
    if waiting:
        out.append(f"{waiting} proposta{'s' if waiting > 1 else ''} de contrato à espera da sua resposta.")
    return out


def _waiting(p: int) -> int:
    """Propostas em que falta só o aceite do jogador ou de uma empresa dele (SITEMAP: notificações)."""
    from contracts.models import Contract
    mine = Q(party_a_kind="player", party_a_id=p) | Q(party_a_kind="company", party_a_id__in=[c.pk for c in my_companies(p)])
    other = Q(party_b_kind="player", party_b_id=p) | Q(party_b_kind="company", party_b_id__in=[c.pk for c in my_companies(p)])
    return Contract.objects.filter(status="proposed").filter((mine & Q(accepted_a_at__isnull=True)) | (other & Q(accepted_b_at__isnull=True))).count()


JOB_EVENTS = {"hired": "Contratado", "resigned": "Pediu demissão", "dismissed": "Dispensado"}


def _career(p: int) -> List[Dict[str, Any]]:
    from companies.models import PositionEvent
    rows = PositionEvent.objects.select_related("position__company").filter(subject=p, kind__in=JOB_EVENTS).order_by("-id")[:30]
    return [{"quando": describe(e.at), "o quê": JOB_EVENTS[e.kind], "empresa": e.position.company.name, "cargo": e.position.kind} for e in rows]


_FINANCE = {"regular": "em dia", "default": "inadimplente", "insolvent": "insolvente", "recovery": "em recuperação", "bankruptcy_due": "à beira da falência"}


def home(p: int) -> Dict[str, Any]:
    job, mandate, enrolled = jobs.current_job(p), politics.mandate_of(p), current_enrollment(p)
    skills = get_skill_snapshot(p)
    member, soldier = military.membership_of(p), military.soldier_of(p)
    return {"Skills": _skills(skills), "Situação": {
        "Trabalho": f"{job.kind} em {job.company.name}" if job else "Sem emprego", "Escola": enrolled.school.name if enrolled else "Sem matrícula",
        "Residência": _residence(p), "Contratos em vigor": len([c for c in _contracts(p) if c["situação"] == "active"]),
        "Cargo político": mandate.office if mandate else "Nenhum", "Exército": soldier.rank if soldier else "Não alistado", "Milícia": member.militia.name if member else "Nenhuma"},
        "Notícias": [n["text"] if "text" in n else n.get("title") for n in history.feed(limit=5).get("items", [])]}


def _residence(p: int) -> str:
    from properties.models import ActiveResidence
    row = ActiveResidence.objects.select_related("unit__building__lot__neighborhood__city").filter(player_id=p).first()
    if row is None:
        return "Moradia inicial"
    place = row.unit.building.lot.neighborhood
    return f"Lote {row.unit.building.lot_id}, unidade {row.unit.index} · {place.name}, {place.city.name}"


def _n(x) -> str:
    return f"{float(x):.2f}".replace(".", ",")


CALC = {"base": "parte de", "add": "soma", "multiply": "multiplica por", "floor": "mínimo de", "cap": "máximo de"}


SKILL_NAMES = {"intelligence": "Inteligência", "physical": "Físico", "charisma": "Carisma"}


def _skills(snapshot) -> Dict[str, str]:
    names = {"intelligence": "Inteligência", "physical": "Físico", "charisma": "Carisma"}
    levels = getattr(snapshot, "levels", None) or {}
    return {names.get(getattr(k, "value", k), str(k)): _n(v) for k, v in levels.items()}


FEEDING = {"waiting": "à espera", "fed": "servida pelo hospital", "not_needed": "não precisou", "unserved": "não foi servida"}


def character(p: int) -> Dict[str, Any]:
    snap, worth = players.get_snapshot(p), net_worth_of(p)
    return {"QoL atual": _explained(snap.qol_current), "Saúde por ciclo": _explained(snap.health_change_per_cycle), "Skills": _skills(get_skill_snapshot(p)), "Histórico profissional": _career(p),
            "Patrimônio": None if worth is None else {"Líquido": reais(worth["value"]), "Saldo": reais(worth["balance"]), "A receber": reais(worth["receivables"]), "A pagar": reais(worth["obligations_open"])}}


def day(p: int) -> Dict[str, Any]:
    snap = players.get_snapshot(p)
    return {"Energia por ciclo": _explained(snap.energy_regen_per_cycle), "Burnout": _pct(snap.burnout),
            "Internações": [{"entrada": describe(s["admitted_at"]), "alta": describe(s["until"]), "causa": "desnutrição" if s["malnutrition"] else "outra",
                             "alimentação": FEEDING.get(s["feeding"], s["feeding"]), "você pagou": reais(s["patient_paid_cents"])} for s in hospital.view(p)]}


def items(p: int) -> Dict[str, Any]:
    box = basket.view(p)
    return {"Cesta inicial": None if box is None else {"Alimento": box["name"], "Restam": f"{box['remaining']} de {box['granted']}",
                                                       "Uso": "só para você comer: não se vende, não se envia e não vai para empresa"},
            "Meus produtos": [{"produto": getattr(i, "name", None) or i.product, "quantidade": i.quantity} for rows in inventory.inventory_of(p).values() for i in rows]}


def career(p: int) -> Dict[str, Any]:
    job = jobs.current_job(p)
    return {"Emprego atual": {"cargo": job.kind, "empresa": job.company.name, "salário por Trabalhar": reais(job.salary)} if job else "Sem emprego",
            "Mural de vagas": [{"empresa": r["company_name"], "tipo": r["company_type"], "estrelas": r["stars"], "cargo": r["kind"], "salário": reais(r["salary"]),
                                "requisitos": r["requirements"] or "—", "você atende": "sim" if r["requirements_met"] else "não"} for r in jobs.mural(p)[:100]]}


def education(p: int) -> Dict[str, Any]:
    here = current_enrollment(p)
    uni, job = university.view(p), school_staff.job_of(p)
    study = {"Diplomas": [university.COURSES[c].name for c in uni["diplomas"]] or "Nenhum",
             "Cursos universitários": [{"curso": c["name"], "duração": f"{c['days']} dias", "exige": ", ".join(f"{SKILL_NAMES[r['key']]} {r['need']} (você tem {_n(r['have'])})" for r in c["requirements"]),
                                        "situação": "concluído" if c["graduated"] else f"em andamento, {c['days_done']} dias" if c["active"] else f"parado em {c['days_done']} dias" if c["days_done"] else "não iniciado"}
                                       for c in uni["courses"]],
             "Trabalho na escola": "Nenhum" if job is None else {"cargo": "Diretor" if job.kind == "director" else "Professor", "escola": job.school.name, "salário por Trabalhar": reais(job.salary)},
             "Vagas de professor": [{"escola": o["school"], "cidade": o["city"], "salário": reais(o["salary"])} for o in school_staff.openings(50)]}
    if here is None:
        return {"Escola": "Sem matrícula", **study}
    q = quality_of(here.school_id)
    return {**study, "Escola": {"nome": here.school.name, "bairro": here.school.neighborhood.name, "qualidade hoje": None if q is None else q.get("quality")}}


def firms(p: int) -> Dict[str, Any]:
    out = {}
    for c in my_companies(p):
        staff = Position.objects.filter(company=c, status=PositionStatus.FILLED.value).select_related("holder__user")
        account = ledger.get_or_create_account(ledger.AccountKind.COMPANY, c.pk)
        out[c.name] = {"tipo": c.type, "estrelas": c.stars, "situação": _FINANCE[finance.state_of(c.pk).value], "caixa": reais(ledger.available_of(account.pk)),
                       "dívidas vencidas": reais(ledger.pending_total(account.pk)), "equipe": [{"nome": s.holder.user.username, "cargo": s.kind, "salário": reais(s.salary)} for s in staff],
                       "estoque": [{"produto": r["name"], "quantidade": r["quantity"]} for r in stock.stock_of(c.pk)]}
    out["Leilões de empresas falidas"] = [{"ativo": r.get("product") or "terreno", "lance mínimo": reais(r["min_bid_cents"])} for r in insolvency.open_lots(20)]
    return out


def market(p: int) -> Dict[str, Any]:
    return {"Visão geral": stats.market_overview(game_clock.now())}


def estate(p: int) -> Dict[str, Any]:
    from .fields import _auctions, _listings, _my_lots, _rentals
    return {"Minha residência": _residence(p), "Meus lotes": [t for _, t in _my_lots(p)], "Leilões abertos": [t for _, t in _auctions(p)],
            "À venda": [t for _, t in _listings(False)(p)], "Para alugar": [t for _, t in _rentals(False)(p)]}


def geography(p: int) -> Dict[str, Any]:
    return {s.name: {"capital": s.capital.name if s.capital_id else None, "cidades": [c.name for c in City.objects.filter(state=s).order_by("name")]} for s in State.objects.select_related("capital").order_by("name")}


def politics_panel(p: int) -> Dict[str, Any]:
    office = lambda o, t=0: (lambda h: player_name(h) if h else "vago")(politics.holder(o, t))                                  # noqa: E731
    return {"Presidente": office(Office.PRESIDENT), "Governadores": {s.name: office(Office.GOVERNOR, s.pk) for s in State.objects.order_by("name")},
            "Prefeitos": {c.name: office(Office.MAYOR, c.pk) for c in City.objects.order_by("name")}, "Eleições abertas": politics_services.open_elections(),
            "Leis em vigor": [{"lei": s.name, "valores": {x.name: laws.value(s.key, x.name) for x in s.params}} for s in laws_catalog.all_laws()],
            "Propostas em andamento": [{"nº": x.pk, "lei": x.law_key, "novos valores": x.params, "autor": player_name(x.author_id), "situação": x.status}
                                       for x in Proposal.objects.exclude(status__in=("enacted", "rejected", "withdrawn", "veto_sustained")).order_by("-pk")[:50]]}


GOVERNMENT_NAMES = {"union": "União", "state": "Estado", "municipality": "Município"}
WORK_STATUS = {"open": "aberta a Construtoras", "building": "em obra", "completed": "concluída", "cancelled": "cancelada", "failed": "interrompida (a Construtora faliu)"}


def _finances(level: Level, ident: int) -> Dict[str, Any]:
    view = fiscal.fiscal_view(level, ident)
    pos, debt = view["position"], view["public_debt"]
    return {"em caixa": reais(pos["balance"]), "já comprometido": reais(pos["committed"]), "disponível": reais(pos["available"]), "contas vencidas": reais(pos["pending_obligations"]),
            "arrecadou em 30 dias": reais(view["rolling_30_days"]["revenue"]), "gastou em 30 dias": reais(view["rolling_30_days"]["expense"]), "dívida em títulos": reais(debt["principal_cents"] + debt["interest_cents"])}


def government(p: int) -> Dict[str, Any]:
    """Contas públicas, obras e leilões de terreno: tudo aqui é público (09 §33)."""
    return {"União": _finances(Level.UNION, 0), "Estados": {s.name: _finances(Level.STATE, s.pk) for s in State.objects.order_by("name")},
            "Municípios": {c.name: _finances(Level.MUNICIPALITY, c.pk) for c in City.objects.order_by("name")[:50]},
            "Obras públicas": [{"obra": w["name"], "objetivo": w["goal"], "governo": GOVERNMENT_NAMES[w["level"]], "cidade": w["city"], "preço": reais(w["price_cents"]), "estrelas exigidas": w["min_stars"],
                                "situação": WORK_STATUS[w["status"]], "Construtora": w["company"] or "—", "ligada ao governante": {None: "—", True: "sim", False: "não"}[w["related_to_ruler"]]}
                               for w in works.listing(limit=50)],
            "Estoque público": [{"governo": GOVERNMENT_NAMES[h["level"]], "produto": h["product"], "quantidade": h["quantity"]} for h in procurement.holdings()],
            "Leilões de terreno público": [{"cidade": a["city"], "lote": a["lot"], "aberto por": a["opened_by"], "avaliação": reais(a["valuation_cents"]), "maior lance": reais(a["top_bid_cents"]) if a["top_bid_cents"] else "—",
                                             "vencedor ligado ao governante": {None: "—", True: "sim", False: "não"}[a["winner_linked"]]} for a in public_land.listing(50)]}


def army(p: int) -> Dict[str, Any]:
    from military.models import Barracks
    s, m = military.soldier_of(p), military.membership_of(p)
    return {"Meu serviço": {"patente": s.rank, "quartel": s.barracks.city.name, "mobilização": military.operationally_eligible(s)["checks"]} if s else "Não alistado",
            "Quartéis": [{"cidade": b.city.name, "vagas": b.vacancies} for b in Barracks.objects.select_related("city")],
            "Minha milícia": {**military.public_view(m.militia_id, p), "banco": reais(ledger.available_of(military.bank_of(m.militia_id).pk))} if m else "Nenhuma",
            "Milícias": [{"nome": v["name"], "membros": v["members"], "dormente": "sim" if v["dormant"] else "não"} for v in (military.public_view(x) for x in Militia.objects.values_list("pk", flat=True)[:100])]}


def _contracts(p: int) -> List[Dict[str, Any]]:
    ids = set(contracts.contracts_of(PartyKind.PLAYER, p))
    for c in my_companies(p):
        ids |= set(contracts.contracts_of(PartyKind.COMPANY, c.pk))
    from contracts.models import Contract
    return [{"nº": c.pk, "tipo": c.type, "entre": f"{party_name(c.party_a_kind, c.party_a_id)} e {party_name(c.party_b_kind, c.party_b_id)}", "termos": c.terms, "frequência": c.frequency,
             "situação": c.status} for c in Contract.objects.filter(pk__in=ids).order_by("-pk")[:100]]


def contracts_panel(p: int) -> Dict[str, Any]:
    return {"Meus contratos": _contracts(p)}


def news(p: int) -> Dict[str, Any]:
    return {"Últimas notícias": history.feed(limit=50).get("items", []), "Marcos do mundo": history.milestones()}


def help_panel(p: int) -> Dict[str, Any]:
    return {"Como jogar": ["Trabalhar, Estudar e Lazer gastam Energia, que se recupera com o tempo.", "Coma: sem comida, a Nutrição e a Saúde caem.",
                           "Procure uma vaga em Trabalho, ou funde uma empresa quando tiver dinheiro.", "Cada área mostra o que você pode fazer agora e, se não puder, por quê."]}


PANELS: Dict[str, Callable[[int], Dict[str, Any]]] = {
    "inicio": home, "personagem": character, "dia-a-dia": day, "inventario": items, "trabalho": career, "educacao": education, "empresas": firms, "mercado": market, "imoveis": estate,
    "geografia": geography, "politica": politics_panel, "governo": government, "militar": army, "contratos": contracts_panel, "noticias": news, "ajuda": help_panel}
