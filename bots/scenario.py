"""
Cenário inicial do Bot Test (21, "Cenário inicial e governos de partida"; risco R-BT-01; 24 §24.11).

O cenário é uma CONFIGURAÇÃO: todo valor econômico (dotações, leilões) vem dela, e o que faltar é recusado com a lista do que falta, nunca preenchido. O que este módulo
garante é a forma: governos ocupados por contas reais de Bots, com residência na própria cidade, sem território politicamente inoperante e sem NPC.

    {"name": "...", "grants": {"player": c, "union": c, "state": c, "municipality": c},        # centavos; 0 explícito vale
     "governments": true, "service_credit": {"governor": n, "mayor": n} | {},                     # crédito excepcional de serviço (registrado e auditável)
     "auctions": [{"category": "...", "per_city": n, "min_bid_cents": c}],                         # quem abre leilões no jogo ainda é decisão aberta (D-06)
     "army": {"soldiers_per_state_capital": n, "vacancies": n, "equipment": {"produto": n}},         # quartéis nas capitais estaduais com contas reais (19 §19.46); o primeiro de cada um é o Capitão
     "militias": [{"name": "...", "members": n, "stock": {"produto": n}}],                          # com `grants.militia_bank` explícito; `equipment` e `stock` são opcionais
     "food_economy": {...},                                                                         # fazendas, indústrias e lojas já operando (D-20): ver `economy.py`
     "citizens": {"established_percent": n, "max_account_days": n},                                 # quem já vivia no país antes do dia zero (P-16): ver `citizens.py`
     "city_stock": {"produto": n},                                                                  # estoque público de CADA Município no dia zero: comida do hospital, Materiais escolares (dotação explícita e registrada)
     "world": {"seed": n, "states": n, "cities_per_state": n}}                                    # só se o mundo ainda não existe
"""
from __future__ import annotations

from typing import Any, Dict, List

from django.db import transaction

from budget.constants import Level
from budget.fiscal import account_of
from catalog.loader import sync_catalog
from catalog.models import Product
from core import clock as game_clock
from geography.balance import get_scenario
from geography.constants import CATEGORY_NAMES
from geography.generator import generate_world
from geography.models import City, Lot, State
from ledger import services as ledger
from military import services as military
from military.models import Soldier
from military.params import ARMY_KIT, MILITIA_KIT
from politics import rules, seats as government_seats, services as politics
from politics.constants import Office
from politics.models import Mandate
from procurement import services as procurement
from procurement.constants import PublicStockOperation
from procurement.params import BUYS
from properties import services as properties
from properties.scenario import grant_residence

from . import citizens, economy, population
from .models import BotRun

GRANT_ROLES = ("player", "union", "state", "municipality")
REQUIRED = ("name", "grants", "governments", "service_credit", "auctions")
OPTIONAL = ("world", "note", "army", "militias", "food_economy", "citizens", "city_stock")
COMPANY_ROLES = frozenset(f"{t}_company" for t in economy.TYPES)
AUCTION_KEYS = frozenset({"category", "per_city", "min_bid_cents"})


class ScenarioError(ValueError):
    """Configuração incompleta ou inválida. `problems` lista tudo de uma vez."""

    def __init__(self, problems: List[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def _whole(value: Any, minimum: int = 0) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def _goods(value: Any, kit: Dict[str, str]) -> bool:
    return isinstance(value, dict) and set(value) <= set(kit.values()) and all(_whole(n, 1) for n in value.values())


def validate(config: Any) -> Dict[str, Any]:
    if not isinstance(config, dict):
        raise ScenarioError(["a configuração deve ser um objeto"])
    problems = [f"falta `{k}`" for k in REQUIRED if k not in config] + [f"chave desconhecida `{k}`" for k in sorted(set(config) - set(REQUIRED) - set(OPTIONAL))]
    if not isinstance(config.get("name", "x"), str) or not config.get("name", "x").strip():
        problems.append("`name` vazio")
    grants = config.get("grants", {})
    if not isinstance(grants, dict):
        problems.append("`grants` deve ser um objeto")
        grants = {}
    for role in GRANT_ROLES:
        if "grants" in config and not _whole(grants.get(role)):
            problems.append(f"dotação de `{role}` não especificada (inteiro em centavos; 0 explícito vale)")
    problems += [f"papel de dotação desconhecido `{r}`" for r in sorted(set(grants) - set(GRANT_ROLES) - {"militia_bank"} - COMPANY_ROLES)]
    if "governments" in config and config["governments"] is not True:
        problems.append("`governments` deve ser true: o cenário não pode deixar territórios politicamente inoperantes (R-BT-01)")
    credit = config.get("service_credit", {})
    if not isinstance(credit, dict) or set(credit) - {o.value for o in Office} or not all(_whole(v, 1) for v in credit.values()):
        problems.append("`service_credit` deve ser {cargo: mandatos}")
    for i, a in enumerate(config.get("auctions", []) if isinstance(config.get("auctions", []), list) else [None]):
        if not isinstance(a, dict) or set(a) != AUCTION_KEYS or a["category"] not in CATEGORY_NAMES or not _whole(a["per_city"], 1) or not _whole(a["min_bid_cents"], 1):
            problems.append(f"leilão {i} inválido (precisa de {sorted(AUCTION_KEYS)})")
    army, militias = config.get("army"), config.get("militias", [])
    if army is not None and (not isinstance(army, dict) or set(army) - {"equipment"} != {"soldiers_per_state_capital", "vacancies"} or not all(_whole(v) for k, v in army.items() if k != "equipment") or not _goods(army.get("equipment", {}), ARMY_KIT)):
        problems.append("`army` deve ter `soldiers_per_state_capital` e `vacancies` (e `equipment` com produtos do Exército)")
    if not isinstance(militias, list) or not all(isinstance(m, dict) and set(m) - {"stock"} == {"name", "members"} and _whole(m["members"], 1) and _goods(m.get("stock", {}), MILITIA_KIT) for m in militias):
        problems.append("`militias` deve ser uma lista de {name, members}")
    elif militias and not _whole(grants.get("militia_bank")):
        problems.append("dotação de `militia_bank` não especificada (há milícias iniciais)")
    if config.get("food_economy") is not None:
        problems += economy.problems(config["food_economy"], grants)
    goods = config.get("city_stock", {})
    if not isinstance(goods, dict) or not all(k in BUYS[Level.MUNICIPALITY] and _whole(n, 1) for k, n in goods.items()):
        problems.append(f"`city_stock` deve ter unidades de produtos que um Município guarda: {sorted(BUYS[Level.MUNICIPALITY])}")
    if config.get("citizens") is not None:
        problems += citizens.problems(config["citizens"])
    if problems:
        raise ScenarioError(problems)
    return config


def _must(result, what: str):
    if not result.ok:
        raise ScenarioError([f"{what}: {result.code} {result.detail}"])
    return result


def seats() -> List[tuple]:
    """(cargo, território, cadeira, cidade de residência): todos os cargos do país."""
    states = list(State.objects.order_by("pk"))
    out = [(Office.PRESIDENT, 0, 0, states[0].capital_id)]
    out += [(Office.GOVERNOR, s.pk, 0, s.capital_id) for s in states]
    out += [(Office.MAYOR, c.pk, 0, c.pk) for c in City.objects.order_by("pk")]
    cities = list(City.objects.order_by("pk").values_list("pk", flat=True))
    out += [(Office.DEPUTY, 0, i + 1, cities[i % len(cities)]) for i in range(rules.deputies_seats())]              # cadeiras de 1 a N, como nas eleições
    return out


def apply(run: BotRun, config: Any) -> Dict[str, Any]:
    """Monta o mundo de partida de uma execução ainda sem Bots, de uma vez (ou tudo, ou nada)."""
    config = validate(config)
    name = config["name"].strip()
    with transaction.atomic():
        run = BotRun.objects.select_for_update().get(pk=run.pk)
        if run.bots_created:
            raise ScenarioError(["a execução já tem Bots: o cenário é o ponto de partida"])
        if not Product.objects.exists():
            sync_catalog()                             # sem catálogo não há comida, produção nem comércio: o mundo de partida precisa dele
        if not State.objects.exists():
            generate_world(get_scenario(**config.get("world", {})))
        ledger.create_scenario(name, dict(config["grants"]))
        _must(ledger.activate_scenario(name, tuple(config["grants"])), "ativar cenário")
        treasuries = [(Level.UNION, 0, "union")] + [(Level.STATE, s, "state") for s in State.objects.order_by("pk").values_list("pk", flat=True)]
        treasuries += [(Level.MUNICIPALITY, c, "municipality") for c in City.objects.order_by("pk").values_list("pk", flat=True)]
        for level, territory, role in treasuries:
            _must(ledger.grant_for_role(account_of(level, territory).pk, role), f"dotação {role} {territory}")
        for city in City.objects.order_by("pk").values_list("pk", flat=True):
            for product, units in sorted(config.get("city_stock", {}).items()):
                _must(procurement.grant_stock(Level.MUNICIPALITY, city, product, units, scenario=name), f"estoque público de {product}")
        places = seats()
        if len(places) > run.target_population:
            raise ScenarioError([f"a população-alvo ({run.target_population}) não cobre os {len(places)} cargos do país"])
        for office, territory, seat, city in places:
            bot = population.create_bot(run, {"archetype": "politician"})
            _must(grant_residence(bot.player_id, city, scenario=name), "residência")
            for previous, terms in sorted(config["service_credit"].items()):
                if (office, previous) in ((Office.PRESIDENT, "governor"), (Office.GOVERNOR, "mayor")):
                    _must(politics.grant_service_credit(bot.player_id, Office(previous), terms, scenario=name), "crédito de serviço")
            _must(politics.seed_mandate(bot.player_id, office, territory, scenario=name, seat=seat), f"posse {office.value}")
        forces = _forces(run, name, config)
        government_seats.ensure_all()                                        # Sede do Governo, sedes dos Estados e Prefeituras (10; D-15)
        food = config.get("food_economy")
        run.refresh_from_db()
        if food is not None and run.bots_created + economy.people(food) > run.target_population:
            raise ScenarioError([f"a população-alvo ({run.target_population}) não cobre a economia alimentar (cargos e forças: {run.bots_created}; empresas: {economy.people(food)})"])
        forces.update({} if food is None else economy.establish(run, name, food, _must))
        if config.get("citizens") is not None:
            forces.update(citizens.populate(run, config["citizens"], name, game_clock.now(), set(Mandate.objects.filter(ended_at__isnull=True).values_list("holder_id", flat=True)) | set(Soldier.objects.filter(ended_at__isnull=True).values_list("player_id", flat=True))))
        auctions = _open_auctions(config["auctions"])
        run.refresh_from_db()
        run.config = {**run.config, "scenario": config}
        run.save(update_fields=["config"])
        empty = inoperative()
        if empty:
            raise ScenarioError([f"cargos vagos depois do cenário: {empty}"])
        return {"scenario": name, "officeholders": len(places), "auctions": auctions, "treasuries": len(treasuries), **forces}


def _forces(run: BotRun, name: str, config: Dict[str, Any]) -> Dict[str, int]:
    """Exército e milícias iniciais (19 §19.46): só contas reais, dentro da população-alvo."""
    army, militias = config.get("army"), config.get("militias", [])
    people = (army["soldiers_per_state_capital"] * State.objects.count() if army else 0) + sum(m["members"] for m in militias)
    run.refresh_from_db()
    if run.bots_created + people > run.target_population:
        raise ScenarioError([f"a população-alvo ({run.target_population}) não cobre cargos, Exército e milícias ({run.bots_created + people})"])
    if army:
        for state in State.objects.order_by("pk"):
            soldiers = [population.create_bot(run, {"archetype": "specialist", "goal": "military"}).player_id for _ in range(army["soldiers_per_state_capital"])]
            _must(military.seed_barracks(state.capital_id, scenario=name, soldiers=soldiers, vacancies=army["vacancies"]), "quartel")
        for product, n in army.get("equipment", {}).items():
            _must(procurement.grant_stock(Level.UNION, 0, product, n, scenario=name), "equipamento do Exército")
    for m in militias:
        members = [population.create_bot(run, {"archetype": "social"}).player_id for _ in range(m["members"])]
        row = _must(military.seed_militia(members[0], m["name"], scenario=name, members=members[1:]), "milícia")
        bank = military.bank_of(row.detail["militia"]).pk
        _must(ledger.grant_for_role(bank, "militia_bank"), "dotação da milícia")
        for product, n in m.get("stock", {}).items():
            _must(procurement.move_stock(bank, product, n, PublicStockOperation.SCENARIO, key=f"scenario:{name}:{bank}:{product}", reference_kind="scenario", reference_id=name), "inventário da milícia")
    return {"soldiers": army["soldiers_per_state_capital"] * State.objects.count() if army else 0, "militias": len(militias)}


def _open_auctions(specs) -> int:
    n = 0
    for spec in specs:
        for city in City.objects.order_by("pk"):
            lots = Lot.objects.filter(neighborhood__city=city, category=spec["category"], occupation="empty").order_by("pk").values_list("pk", flat=True)
            opened = 0
            for lot in lots.iterator():
                if opened == spec["per_city"]:
                    break
                opened += properties.open_auction(lot, spec["min_bid_cents"]).ok
            n += opened
    return n


def inoperative() -> List[Dict[str, Any]]:
    """Cargos sem titular agora (R-BT-01). Serve ao cenário e ao Dashboard."""
    held = set(Mandate.objects.filter(ended_at__isnull=True).values_list("office", "territory", "seat"))
    return [{"office": o.value, "territory": t, "seat": s} for o, t, s, _ in seats() if (o.value, t, s) not in held]
