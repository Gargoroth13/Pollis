"""
O que cada área mostra (só leitura, dos mesmos serviços do jogo). Um painel devolve {título: dado}; número composto vem com o detalhamento de `20`.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable, Dict, List

from django.db.models import Q

from budget import fiscal
from catalog.models import Product
from budget.constants import Level
from companies import delegation, finance, jobs, legal, production, stock
from companies.constants import PositionStatus
from companies.models import Position
from contracts import services as contracts
from contracts.constants import PartyKind
from core import clock as game_clock
from core.breakdown import Calc
from core.timeline import describe
from geography.constants import LABELS, Category
from geography.models import City, State
from history import views as history
from insolvency import services as insolvency
from hospital import policy as hospital_policy, services as hospital
from inventory import basket, services as inventory
from ledger import services as ledger
from legislation import catalog as laws_catalog, laws
from legislation.models import Proposal
from market import stats
from military import formulas, operations, params as military_params, services as military, supply
from military.constants import Facility
from messaging import services as messaging
from military.models import Militia, Operation, Soldier
from players import services as players
from politics import activity, provisional, rules as politics, services as politics_services
from politics.constants import Office
from properties import public_land
from properties.models import Auction
from rankings.live import net_worth_of
from schools.quality import quality_of
from procurement import services as procurement
from players.models import Player
from schools import expansion, learning, private, staff as school_staff, university
from schools.services import current_enrollment
from skills.services import get_levels, get_skill_snapshot, salary_cap_for, specialization_value
from works import services as works

from .details import contract_terms
from .explain import explained, number as _n
from .fields import my_companies, party_name, player_name, reais
from .texts import CARGOS, COMPANY_TYPES, CONTRACT_TYPES, FREQUENCIES, OFFICES, OPERATION_KINDS, OPERATION_STATUS, RANKS, REQUISITION_STATUS, STATUS, law_value


def _pct(x) -> str:
    return f"{float(x):.0f}%"


def state(p: int) -> Dict[str, Any]:
    """Resumo do topo de todas as páginas."""
    snap = players.get_snapshot(p)
    return {"money": reais(ledger.available_of(ledger.player_account(p).pk)), "energy": float(snap.energy), "health": float(snap.health), "nutrition": float(snap.nutrition),
            "qol": _n(snap.qol_current.value), "when": describe(snap.at), "alerts": _alerts(p, snap), "snapshot": snap}


DUTIES = {"budget_plan_not_confirmed": "orçamento do ciclo sem confirmar", "votes_missed": "votação da Câmara sem o seu voto", "bills_not_decided": "lei que você não sancionou nem vetou"}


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
    mandate = politics.mandate_of(p)
    if mandate is not None:
        state = activity.status_of(mandate)
        if state["warning"] is not None:
            left = max(0, state["limit_days"] - state["idle_days"])
            out.append(f"Seu mandato: {state['idle_days']} dias sem ato de governo. " + (f"Em {left} dia{'s' if left != 1 else ''} você pode perder o cargo" if state["neglected"] or state["away_from_game"] else "Continue jogando e cumpra as obrigações para mantê-lo")
                       + (": " + ", ".join(DUTIES[d] for d in state["neglected"]) if state["neglected"] else "") + ".")
        elif state["neglected"]:
            out.append("Seu mandato tem obrigação vencida: " + ", ".join(DUTIES[d] for d in state["neglected"]) + ".")
    out += _calls_to_arms(p)
    unread = messaging.unread(p)
    if unread:
        out.append(f"{unread} mensage{'ns' if unread > 1 else 'm'} não lida{'s' if unread > 1 else ''}.")
    waiting = _waiting(p)
    if waiting:
        out.append(f"{waiting} proposta{'s' if waiting > 1 else ''} de contrato à espera da sua resposta.")
    return out


def _calls_to_arms(p: int) -> List[str]:
    """19.12-19.13: o membro sabe que a milícia declarou uma ação; o oficial, que há uma na área dele."""
    out = []
    for op in operations.active().values() if operations.active() else ():
        m, s = military.membership_of(p), military.soldier_of(p)
        place = operations.place_of(op)
        if operations.participation_of(p) is not None:
            out.append(f"Você está participando da ação em {place}: enquanto durar, não trabalha nem estuda.")
        elif m is not None and m.militia_id == op.militia_id:
            out.append(f"Sua milícia declarou uma ação em {place}. Você decide se participa (página Militar).")
        if s is not None and operations._authority(s, op) is not None:
            out.append(f"Há uma ação de milícia em {place} na sua área de comando.")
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
    return [{"quando": describe(e.at), "o quê": JOB_EVENTS[e.kind], "empresa": e.position.company.name, "cargo": CARGOS[e.position.kind]} for e in rows]


_FINANCE = {"regular": "em dia", "default": "inadimplente", "insolvent": "insolvente", "recovery": "em recuperação", "bankruptcy_due": "à beira da falência"}


def home(p: int) -> Dict[str, Any]:
    job, mandate, enrolled = jobs.current_job(p), politics.mandate_of(p), current_enrollment(p)
    skills = get_skill_snapshot(p)
    member, soldier = military.membership_of(p), military.soldier_of(p)
    from . import journal
    steps = journal.first_steps(p)
    return {**({"Primeiros passos": steps} if steps else {}), "Skills": _skills(skills), "Situação": {
        "Trabalho": f"{CARGOS[job.kind]} em {job.company.name}" if job else "Sem emprego", "Escola": enrolled.school.name if enrolled else "Sem matrícula",
        "Residência": _residence(p), "Contratos em vigor": len([c for c in _contracts(p) if c["situação"] == STATUS["active"]]),
        "Cargo político": OFFICES[mandate.office] if mandate else "Nenhum", "Exército": RANKS[soldier.rank] if soldier else "Não alistado", "Milícia": member.militia.name if member else "Nenhuma"},
        "Notícias": [_news(n)["notícia"] for n in history.feed(limit=5)["items"]]}


def _residence(p: int) -> str:
    from properties.models import ActiveResidence
    row = ActiveResidence.objects.select_related("unit__building__lot__neighborhood__city").filter(player_id=p).first()
    if row is None:
        return "Moradia inicial"
    place = row.unit.building.lot.neighborhood
    return f"Lote {row.unit.building.lot_id}, unidade {row.unit.index} · {place.name}, {place.city.name}"


SKILL_NAMES = {"intelligence": "Inteligência", "physical": "Físico", "charisma": "Carisma"}


def _skills(snapshot) -> Dict[str, str]:
    names = {"intelligence": "Inteligência", "physical": "Físico", "charisma": "Carisma"}
    levels = getattr(snapshot, "levels", None) or {}
    return {names.get(getattr(k, "value", k), str(k)): _n(v) for k, v in levels.items()}


def _skill_effects(p: int) -> Dict[str, Any]:
    """Produção e teto de salário por dia de cada skill, com a conta (01 §1.6-1.7; 20)."""
    reads = lambda v: reais(int(float(v) * 100))                                                                                # noqa: E731 - o teto das skills é calculado em reais
    minimum, ceiling = legal.minimum_wage(), legal.wage_ceiling()

    def cap(s):
        """O que limita o dia: o teto da skill, nunca abaixo do salário mínimo nem acima do teto legal (24 §24.12)."""
        by_skill = salary_cap_for(p, s)
        calc = Calc("skill_wage_cap", by_skill.value, detail=by_skill).floor("minimum_wage_law", Decimal(minimum) / 100)
        return (calc if ceiling is None else calc.cap("wage_ceiling_law", Decimal(ceiling) / 100)).result()
    return {SKILL_NAMES[s.value]: {"produção em um cargo desta skill": explained(production.skill_factor(level)), "salário máximo por dia": explained(cap(s), reads)}
            for s, level in get_levels(p).items()}


FEEDING = {"waiting": "à espera", "fed": "servida pelo hospital", "not_needed": "não precisou", "unserved": "não foi servida"}


def character(p: int) -> Dict[str, Any]:
    snap, worth = players.get_snapshot(p), net_worth_of(p)
    return {"QoL atual": explained(snap.qol_current), "Saúde por ciclo": explained(snap.health_change_per_cycle), "Skills": _skills(get_skill_snapshot(p)), "O que suas skills rendem": _skill_effects(p), "Histórico profissional": _career(p),
            "Patrimônio": None if worth is None else {"Líquido": reais(worth["value"]), "Saldo": reais(worth["balance"]), "A receber": reais(worth["receivables"]), "A pagar": reais(worth["obligations_open"])}}


def day(p: int) -> Dict[str, Any]:
    snap = players.get_snapshot(p)
    return {"Energia por ciclo": explained(snap.energy_regen_per_cycle), "Burnout": _pct(snap.burnout),
            "Internações": [{"entrada": describe(s["admitted_at"]), "alta": describe(s["until"]), "causa": "desnutrição" if s["malnutrition"] else "outra",
                             "alimentação": FEEDING.get(s["feeding"], s["feeding"]), "você pagou": reais(s["patient_paid_cents"])} for s in hospital.view(p)]}


def items(p: int) -> Dict[str, Any]:
    box = basket.view(p)
    return {"Cesta inicial": None if box is None else {"Alimento": box["name"], "Restam": f"{box['remaining']} de {box['granted']}",
                                                       "Uso": "só para você comer: não se vende, não se envia e não vai para empresa"},
            "Meus produtos": [{"produto": getattr(i, "name", None) or i.product, "quantidade": i.quantity} for rows in inventory.inventory_of(p).values() for i in rows]}


def career(p: int) -> Dict[str, Any]:
    job = jobs.current_job(p)
    return {"Emprego atual": {"cargo": CARGOS[job.kind], "empresa": job.company.name, "salário por Trabalhar": reais(job.salary)} if job else "Sem emprego",
            "Mural de vagas": [{"empresa": r["company_name"], "tipo": COMPANY_TYPES[r["company_type"]], "estrelas": r["stars"], "cargo": CARGOS[r["kind"]], "salário": reais(r["salary"]),
                                "requisitos": r["requirements"] or "—", "você atende": "sim" if r["requirements_met"] else "não"} for r in jobs.mural(p)[:100]]}


def education(p: int) -> Dict[str, Any]:
    here = current_enrollment(p)
    uni, job = university.view(p), school_staff.job_of(p)
    study = {"Diplomas": [university.COURSES[c].name for c in uni["diplomas"]] or "Nenhum",
             "Cursos universitários": [{"curso": c["name"], "duração": f"{c['days']} dias", "preço aqui": reais(c["price_cents"]), "exige": ", ".join(f"{SKILL_NAMES[r['key']]} {r['need']} (você tem {_n(r['have'])})" for r in c["requirements"]),
                                        "situação": "concluído" if c["graduated"] else f"em andamento, {c['days_done']} dias" if c["active"] else f"parado em {c['days_done']} dias" if c["days_done"] else "não iniciado"}
                                       for c in uni["courses"]],
             "Trabalho na escola": "Nenhum" if job is None else {"cargo": "Diretor" if job.kind == "director" else "Professor", "escola": job.school.name, "salário por Trabalhar": reais(job.salary)},
             "Vagas de professor": [{"escola": o["school"], "cidade": o["city"], "salário": reais(o["salary"])} for o in school_staff.openings(50)]}
    phase = learning.view(Player.objects.get(pk=p))
    study["Fase escolar"] = {"situação": "em andamento" if phase["in_phase"] else "concluída", "termina" if phase["in_phase"] else "terminou": describe(phase["ends_at"]),
                             "rendimento de Estudar agora": explained(phase["factor"]), "onde": {"course": "na universidade", "school": "na escola", "alone": "por conta própria"}[phase["where"]]}
    study["Escolas particulares"] = [{"escola": s["name"], "bairro": s["neighborhood"], "cidade": s["city"], "estrelas": s["stars"], "mensalidade por dia": "não definida" if s["tuition_cents"] is None else reais(s["tuition_cents"]),
                                      "alunos": s["students"]} for s in private.listing(50)]
    study["Ampliações de escola"] = [{"escola": r["name"], "para": f"{r['to_stars']}★", "preço": reais(r["price_cents"]), "Construtora": f"{r['min_stars']}★ ou mais", "situação": WORK_STATUS[r["status"]]} for r in expansion.listing(30)]
    if here is None:
        return {"Escola": "Sem matrícula", **study}
    q = quality_of(here.school_id)
    return {**study, "Escola": {"nome": here.school.name, "bairro": here.school.neighborhood.name, "qualidade hoje": None if q is None else q.get("quality")}}


def _administration(company: int) -> Dict[str, Any]:
    """Quem administra a empresa em nome do Dono, com que poderes, e o que já fez."""
    v = delegation.view(company, 20)
    if not v["administrators"] and not v["acts"]:
        return {}
    return {"administradores": [{"nome": player_name(a["player"]), "poderes": ", ".join(POWERS[x] for x in a["permissions"]), "limite por dia": reais(a["daily_limit_cents"]), "usado hoje": reais(a["used_today_cents"]),
                                 "situação": "ativo" if a["active"] else "sem o cargo"} for a in v["administrators"]],
            "decisões deles": [{"quando": describe(a["at"]), "quem": player_name(a["player"]), "poder": POWERS[a["permission"]], "valor": reais(a["cents"])} for a in v["acts"]]}


POWERS = {"hire": "contratar", "dismiss": "demitir", "salaries": "salários", "production": "produção", "stock": "estoque", "purchases": "compras", "sales": "vendas", "offers": "anúncios"}


def firms(p: int) -> Dict[str, Any]:
    out = {}
    for c in my_companies(p):
        staff = Position.objects.filter(company=c, status=PositionStatus.FILLED.value).select_related("holder__user")
        account = ledger.get_or_create_account(ledger.AccountKind.COMPANY, c.pk)
        out[c.name] = {"tipo": COMPANY_TYPES[c.type], "estrelas": c.stars, "situação": _FINANCE[finance.state_of(c.pk).value], "caixa": reais(ledger.available_of(account.pk)),
                       "dívidas vencidas": reais(ledger.pending_total(account.pk)), "equipe": [{"nome": s.holder.user.username, "cargo": CARGOS[s.kind], "salário": reais(s.salary)} for s in staff],
                       "estoque": [{"produto": r["name"], "quantidade": r["quantity"]} for r in stock.stock_of(c.pk)], **_administration(c.pk)}
    out["Leilões de empresas falidas"] = [{"ativo": r.get("product") or "terreno", "lance mínimo": reais(r["min_bid_cents"])} for r in insolvency.open_lots(20)]
    return out


def market(p: int) -> Dict[str, Any]:
    view = stats.market_overview(game_clock.now())
    names = dict(Product.objects.values_list("key", "name"))
    moved = lambda rows: [{"produto": names[r["product"]], "variação": f"{float(r['trend_pct']):+.1f}%".replace(".", ",")} for r in rows] or "Ainda não há dados suficientes"      # noqa: E731
    return {"Maiores altas": moved(view["risers"]), "Maiores quedas": moved(view["fallers"]),
            "Mais vendidos em 24 horas": [{"produto": names[r["product"]], "unidades": r["volume"], "valor": reais(r["value_cents"])} for r in view["top_volume"]] or "Nenhuma venda"}


def _open_auctions() -> List[Dict[str, Any]]:
    rows = Auction.objects.filter(status="open", ends_at__gt=game_clock.now()).select_related("lot__neighborhood__city").order_by("ends_at", "pk")[:100]
    return [{"lote": a.lot_id, "onde": f"{a.lot.neighborhood.name}, {a.lot.neighborhood.city.name}", "uso": LABELS[Category(a.lot.category)], "lance mínimo": reais(a.min_bid_cents),
             "maior lance": reais(a.top_bid_cents) if a.top_bid_cents else "nenhum", "encerra": describe(a.ends_at)} for a in rows]


def estate(p: int) -> Dict[str, Any]:
    from .fields import _listings, _my_lots, _rentals
    return {"Minha residência": _residence(p), "Meus lotes": [t for _, t in _my_lots(p)], "Leilões abertos": _open_auctions(),
            "À venda": [t for _, t in _listings(False)(p)], "Para alugar": [t for _, t in _rentals(False)(p)]}


def geography(p: int) -> Dict[str, Any]:
    return {s.name: {"capital": s.capital.name if s.capital_id else None, "cidades": [c.name for c in City.objects.filter(state=s).order_by("name")]} for s in State.objects.select_related("capital").order_by("name")}


def politics_panel(p: int) -> Dict[str, Any]:
    office = lambda o, t=0: (lambda h: player_name(h) if h else "vago")(politics.holder(o, t))                                  # noqa: E731
    acting = provisional.view()
    interim = {} if not (acting["open"] or acting["president"]) else {"Presidência provisória": {"situação": "a Câmara está escolhendo" if acting["open"] else f"{player_name(acting['president'])} responde pelo essencial",
                                                                                                    "decide até": describe(acting["decides_by"]), "votos": [f"{player_name(k)}: {n}" for k, n in acting["votes"].items()] or "nenhum"}}
    return {**interim, "Presidente": office(Office.PRESIDENT), "Governadores": {s.name: office(Office.GOVERNOR, s.pk) for s in State.objects.order_by("name")},
            "Prefeitos": {c.name: office(Office.MAYOR, c.pk) for c in City.objects.order_by("name")}, "Eleições abertas": [{"nº": e["election"], "cargo": OFFICES[e["office"]], "situação": STATUS[e["status"]], "vagas": e["seats"], "inscrições até": describe(e["registration_ends_at"]),
                                  "votação até": describe(e["voting_ends_at"])} for e in politics_services.open_elections()],
            "Leis em vigor": [{"lei": s.name, "valor": [law_value(x.name, laws.value(s.key, x.name)) for x in s.params]} for s in laws_catalog.all_laws()]
            + [{"lei": laws_catalog.get(k).name, "valor": [law_value(n, x, k) for n, x in values.items()]} for k, values in sorted(laws.all_in_force().items()) if ":" in k and k.split(":")[0] in laws_catalog.families() and laws_catalog.get(k)],
            "Propostas em andamento": [{"nº": x.pk, "lei": laws_catalog.get(x.law_key).name, "novo valor": [law_value(k, v) for k, v in x.params.items()], "autor": player_name(x.author_id), "situação": STATUS.get(x.status, x.status)}
                                       for x in Proposal.objects.exclude(status__in=("enacted", "rejected", "withdrawn", "veto_sustained")).order_by("-pk")[:50]]}


GOVERNMENT_NAMES = {"union": "União", "state": "Estado", "municipality": "Município"}
WORK_STATUS = {"open": "aberta a Construtoras", "building": "em obra", "completed": "concluída", "cancelled": "cancelada", "failed": "interrompida (a Construtora faliu)"}


def _finances(level: Level, ident: int) -> Dict[str, Any]:
    view = fiscal.fiscal_view(level, ident)
    pos, debt = view["position"], view["public_debt"]
    return {"em caixa": reais(pos["balance"]), "já comprometido": reais(pos["committed"]), "disponível": reais(pos["available"]), "contas vencidas": reais(pos["pending_obligations"]),
            "arrecadou em 30 dias": reais(view["rolling_30_days"]["revenue"]), "gastou em 30 dias": reais(view["rolling_30_days"]["expense"]), "dívida em títulos": reais(debt["principal_cents"] + debt["interest_cents"]),
            "ainda pode tomar emprestado": explained(debt["room"], reais), "situação": "em dia" if debt["default_since"] is None else f"inadimplente desde {describe(debt['default_since'])}",
            "inadimplências registradas": [{"desde": describe(d["since"]), "até": describe(d["until"]) if d["until"] else "hoje", "valor": reais(d["owed_cents"]),
                                           "governava": player_name(d["manager"]) if d["manager"] else "cargo vago", "quem contratou": [f"{player_name(p)} ({reais(c)})" for p, c in d["contractors"].items()] or "não era título"}
                                          for d in debt["defaults"]]}


RISK = {"covered": "reserva coberta", "low_reserve": "abaixo da reserva desejada", "critical": "risco de faltar comida", "no_consumption": "sem internados na semana"}


def _hospital(city: int) -> Dict[str, Any]:
    v = hospital_policy.indicators(city)
    flow, bonus = v["flow"], v["qol"]
    return {"situação": RISK[v["risk"]], "estoque": [{"alimento": r["product"], "unidades": r["quantity"], "custou": reais(r["value_cents"])} for r in v["stock"]] or "vazio",
            "cobertura": "sem consumo" if v["coverage_days"] is None else f"{_n(v['coverage_days'])} dias", "consumo por dia": _n(v["consumption_per_day"]), "procura por dia (com quem ficou sem comer)": _n(v["demand_per_day"]), "reserva desejada": f"{v['policy']['reserve_days']} dias",
            "faltam para a reserva": v["missing_units"], "capacidade": explained(v["capacity"]), "parte do paciente": f"{v['policy']['copay_percent']}%", "à espera de comida": v["waiting"],
            "atendidos em 7 dias": flow["served"], "não atendidos": flow["missed"], "custo em 7 dias": reais(flow["cost_cents"]), "pago pelos pacientes": reais(flow["patient_cents"]),
            "pago pelo Município": reais(flow["municipality_cents"]), "adiantado por outros governos": reais(flow["others_cents"]), "a devolver a outros governos": reais(v["advances_owed_cents"]),
            "bônus de QoL dos moradores": "nenhum ainda" if bonus is None else explained(bonus.explained)}


def government(p: int) -> Dict[str, Any]:
    """Contas públicas, obras e leilões de terreno: tudo aqui é público (09 §33)."""
    return {"União": _finances(Level.UNION, 0), "Estados": {s.name: _finances(Level.STATE, s.pk) for s in State.objects.order_by("name")},
            "Municípios": {c.name: _finances(Level.MUNICIPALITY, c.pk) for c in City.objects.order_by("name")[:50]},
            "Hospitais": {c.name: _hospital(c.pk) for c in City.objects.order_by("name")[:50]},
            "Obras públicas": [{"obra": w["name"], "objetivo": w["goal"], "governo": GOVERNMENT_NAMES[w["level"]], "cidade": w["city"], "preço": reais(w["price_cents"]), "estrelas exigidas": w["min_stars"],
                                "situação": WORK_STATUS[w["status"]], "Construtora": w["company"] or "—", "ligada ao governante": {None: "—", True: "sim", False: "não"}[w["related_to_ruler"]]}
                               for w in works.listing(limit=50)],
            "Estoque público": [{"governo": GOVERNMENT_NAMES[h["level"]], "produto": h["product"], "quantidade": h["quantity"]} for h in procurement.holdings()],
            "Leilões de terreno público": [{"cidade": a["city"], "lote": a["lot"], "aberto por": a["opened_by"], "avaliação": reais(a["valuation_cents"]), "maior lance": reais(a["top_bid_cents"]) if a["top_bid_cents"] else "—",
                                             "vencedor ligado ao governante": {None: "—", True: "sim", False: "não"}[a["winner_linked"]]} for a in public_land.listing(50)]}


def _militia(pk: int, p: int) -> Dict[str, Any]:
    v = military.public_view(pk, p)
    return {"nome": v["name"], "membros": v["members"], "dormente": "sim" if v["dormant"] else "não", "composição secreta": "sim" if v["anonymous"] else "não",
            "líder": "secreto" if v["composition_hidden"] else player_name(v["leader"]) if v["leader"] else "nenhum"}


CHECKS = {"service": "30 dias de serviço", "health": "Saúde de pelo menos 60", "not_hospitalized": "não estar internado", "not_in_operation": "não estar em outra ação"}


def _operation_row(op) -> Dict[str, Any]:
    v = operations.view(op)
    goal = f"Controle {_n(v['control'])} de {_n(v['target'])}" if v["kind"] == "violent" else f"Supressão {_n(v['suppression'])} (0: a milícia vence; 100: reprimida)"
    return {"ação": f"#{op.pk}", "milícia": v["militia"], "onde": v["city"] + (", na Sede do Governo" if v["seat"] else ""), "tipo": OPERATION_KINDS[v["kind"]], "situação": OPERATION_STATUS[v["status"]], "andamento": goal,
            "presentes agora": f"{v['present']['militia']} da milícia, {v['present']['army']} do Exército", "declarada em": describe(v["declared_at"]), "prazo": f"{v['days']} dias"}


def _organization(m, p: int) -> Dict[str, Any]:
    row = Militia.objects.get(pk=m.militia_id)
    goods = supply.inventory(row.pk)
    names = dict(Product.objects.filter(key__in=goods).values_list("key", "name"))
    return {**_militia(row.pk, p), "banco": reais(ledger.available_of(military.bank_of(row.pk).pk)), "membros": f"{military.member_count(row.pk)} de {military.member_cap(row)}",
            "Arsenal": f"{sum(goods.values())} de {supply.capacity_of(row, Facility.ARSENAL)} unidades", "Logística": f"viagem até a ação {supply.capacity_of(row, Facility.LOGISTICS)}% mais curta",
            "inventário": [{"produto": names[k], "quantidade": n} for k, n in sorted(goods.items())] or "vazio",
            "requisições": [{"pedido": f"{r['quantity']} × {r['name']}", "preço": reais(r["unit_price_cents"]), "situação": REQUISITION_STATUS[r["status"]], "chega em": describe(r["delivers_at"]) if r["status"] == "closed" else "-"}
                            for r in supply.own_requisitions(row.pk)] or "nenhuma",
            "descanso": f"até {describe(row.resting_until)}" if row.resting_until and row.resting_until > game_clock.now() else "pode declarar uma ação"}


def army(p: int) -> Dict[str, Any]:
    from military.models import Barracks
    s, m = military.soldier_of(p), military.membership_of(p)
    ready = military.operationally_eligible(s) if s else None
    running = list(operations.active().values())
    past = Operation.objects.select_related("militia", "city", "retention").exclude(status="active").order_by("-pk")[:10]
    wanted = [{"pedido": f"{r['quantity']} × {r['name']}", "preço": reais(r["unit_price_cents"]), "até": describe(r["expires_at"])} for r in supply.listing(20)]
    return {"Ações em curso": [_operation_row(o) for o in running] or "Nenhuma", "Ações encerradas": [_operation_row(o) for o in past] or "Nenhuma",
            "Meu serviço": {"patente": RANKS[s.rank], "quartel": s.barracks.city.name, "pode ser mobilizado": "sim" if ready["eligible"] else "não: falta " + ", ".join(CHECKS[k] for k, ok in ready["checks"].items() if not ok),
                            "rendimento do treino": explained(formulas.training_efficiency(supply.investment_per_soldier())), "Especialização Militar": _n(specialization_value(p, military_params.SPECIALIZATION_KEY))} if s else "Não alistado",
            "Exército": {"prontidão": explained_share(operations.army_state().readiness), "militares": Soldier.objects.filter(ended_at__isnull=True).count(),
                         "equipamento": [{"produto": h["product"], "quantidade": h["quantity"]} for h in procurement.holdings() if h["level"] == "union"] or "nenhum"},
            "Quartéis": [{"cidade": b.city.name, "vagas": b.vacancies} for b in Barracks.objects.select_related("city")],
            "Minha milícia": _organization(m, p) if m else "Nenhuma", "Requisições Especiais (comprador anônimo)": wanted or "Nenhuma aberta",
            "Milícias": [{"nome": v["name"], "membros": v["members"], "dormente": "sim" if v["dormant"] else "não"} for v in (military.public_view(x) for x in Militia.objects.values_list("pk", flat=True)[:100])]}


def explained_share(value) -> str:
    return f"{float(value) * 100:.0f}%"


def _contracts(p: int) -> List[Dict[str, Any]]:
    ids = set(contracts.contracts_of(PartyKind.PLAYER, p))
    for c in my_companies(p):
        ids |= set(contracts.contracts_of(PartyKind.COMPANY, c.pk))
    from contracts.models import Contract
    return [{"nº": c.pk, "tipo": CONTRACT_TYPES.get(c.type, c.type), "entre": f"{party_name(c.party_a_kind, c.party_a_id)} e {party_name(c.party_b_kind, c.party_b_id)}", "termos": contract_terms(c), "frequência": FREQUENCIES[c.frequency],
             "situação": STATUS.get(c.status, c.status)} for c in Contract.objects.filter(pk__in=ids).order_by("-pk")[:100]]


def contracts_panel(p: int) -> Dict[str, Any]:
    return {"Meus contratos": _contracts(p)}


def _news(n: Dict[str, Any]) -> Dict[str, str]:
    return {"quando": describe(n["at"]), "assunto": n["category_label"], "notícia": n["headline"], "detalhe": n["body"]}


def news(p: int) -> Dict[str, Any]:
    return {"Últimas notícias": [_news(n) for n in history.feed(limit=50)["items"]], "Marcos do mundo": [_news(n) for n in history.milestones()]}


def help_panel(p: int) -> Dict[str, Any]:
    return {"Como jogar": ["Trabalhar, Estudar e Lazer gastam Energia, que se recupera com o tempo.", "Coma: sem comida, a Nutrição e a Saúde caem.",
                           "Procure uma vaga em Trabalho, ou funde uma empresa quando tiver dinheiro.", "Cada área mostra o que você pode fazer agora e, se não puder, por quê."]}


def messages_panel(p: int) -> Dict[str, Any]:
    """Com quem o jogador conversa. A conversa inteira fica na página dela (`details.conversation`), que marca como lida."""
    rows = messaging.conversations(p)
    return {"Conversas": [{"com": player_name(r["player"]) + (" (bloqueado)" if r["blocked"] else ""), "não lidas": r["unread"], "última": describe(r["last"].at), "texto": r["last"].text[:120]} for r in rows]
            or "Nenhuma conversa ainda. Use “Enviar mensagem” para começar uma.",
            "Requisições Especiais (os dois lados são anônimos)": [{"requisição": f"#{t['requisition']}, {'interessado nº ' + str(t['number']) if t['leader'] else 'você é o interessado nº ' + str(t['number'])}", "situação": "aberta" if t["open"] else "encerrada",
                                                                 "conversa": [f"{'Você' if m['mine'] else m['from']}: {m['text']}" for m in t["messages"]]} for t in messaging.talks(p)] or "Nenhuma."}


PANELS: Dict[str, Callable[[int], Dict[str, Any]]] = {
    "inicio": home, "personagem": character, "dia-a-dia": day, "inventario": items, "trabalho": career, "educacao": education, "empresas": firms, "mercado": market, "imoveis": estate,
    "geografia": geography, "politica": politics_panel, "governo": government, "militar": army, "contratos": contracts_panel, "mensagens": messages_panel, "noticias": news, "ajuda": help_panel}
