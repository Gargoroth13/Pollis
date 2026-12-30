"""
Choques de um ensaio de estresse (GD 2026-12-24, §6): situações ruins impostas num dia marcado, para ver se o mundo se recupera. Só existem em ensaio (banco descartável).

Cada choque usa os serviços do jogo ou some com ESTOQUE por uma saída registrada; nenhum cria dinheiro nem mexe em regra. O resultado diz exatamente o que foi feito.

  closure      as `count` primeiras empresas que produzem `product` param de operar: o Dono retira as ofertas e dispensa todos (o que resta segue as regras de todos)
  shortage     os Donos retiram as ofertas de alimento do Varejo (a comida existe, mas sai da prateleira)
  late_entry   a população-alvo aumenta em `count` pessoas naquele dia (elas nascem no ritmo normal, com a dotação de todo jogador)
  city_drain   cada Município perde `percent`% do caixa para a União, por transferência registrada (retrato de uma administração que gastou mal)
  resignation  `count` titulares do cargo `office` renunciam, cada um pela própria ação de renúncia (abre eleição sem esperar meses de mandato)
  veterans     as contas existentes passam a ter `days` dias a mais de idade e Carisma `level`: sem isto, a idade mínima da candidatura (90 dias) impede ver Bots em eleição num ensaio curto
  ruin         `count` empresas (as primeiras que produzem `product`; `product` nulo = quaisquer) passam a dever à União mais do que têm, com a dívida já vencida há `age` dias: a falência e a
               liquidação que vêm depois são as do jogo (25), inclusive a chance de alguém salvar a empresa no mesmo dia

Nos ensaios sem choque nenhuma empresa faliu em 40 dias: o Dono põe dinheiro antes dos 30 dias do 25 §25.2.
"""
from __future__ import annotations

from typing import Any, Dict, List

from django.db.models import F

from budget.constants import Level
from budget.govs import account_of
from companies.constants import CompanyStatus, PositionKind, PositionStatus
from companies.models import Company, Position
from companies.services import company_account, owner_of
from core import clock as game_clock
from geography.models import City
from ledger import obligations, services as ledger
from ledger.constants import Nature
from ledger.models import Obligation
from market.models import Offer
from players.models import Player
from politics.models import Election, Mandate
from skills.constants import Skill
from skills.models import PlayerSkill
from players import registry

KINDS = ("closure", "shortage", "late_entry", "city_drain", "resignation", "veterans", "ruin")


def parse(value: Any) -> List[Dict[str, Any]]:
    rows = []
    for s in value:
        if not isinstance(s, dict) or s.get("kind") not in KINDS or not isinstance(s.get("day"), (int, float)):
            raise ValueError(f"choque inválido: {s!r} (tipos: {KINDS})")
        rows.append({"count": 1, "product": "bread", "percent": 100, "office": "mayor", "days": 100, "level": 20, "age": 31, **s})
    return sorted(rows, key=lambda s: s["day"])


def due(run, planned, applied, day: float) -> List[Dict[str, Any]]:
    """Os que venceram e ainda não foram aplicados. `applied` guarda a POSIÇÃO de cada um na lista planejada: sobrevive a uma retomada."""
    done = {a["index"] for a in applied}
    return [{"index": i, "result": {**s, "applied_at": game_clock.now(), **apply(run, s)}} for i, s in enumerate(planned) if s["day"] <= day and i not in done]


def apply(run, shock: Dict[str, Any]) -> Dict[str, Any]:
    return {"closure": _closure, "shortage": _shortage, "late_entry": _late_entry, "city_drain": _city_drain, "resignation": _resignation, "veterans": _veterans, "ruin": _ruin}[shock["kind"]](run, shock)


def _withdraw(offers) -> int:
    return sum(registry.execute_action(owner_of(o.company_id), "cancel_offer", {"offer": o.pk}).ok for o in offers)


def _closure(run, shock) -> Dict[str, Any]:
    out = []
    for c in Company.objects.filter(status=CompanyStatus.OPERATING.value, line__product__key=shock["product"]).order_by("pk")[:shock["count"]]:
        withdrawn = _withdraw(list(Offer.objects.filter(status="open", company=c)))
        staff = list(Position.objects.filter(company=c, status=PositionStatus.FILLED.value).exclude(kind=PositionKind.OWNER.value).values_list("pk", flat=True))
        dismissed = sum(registry.execute_action(owner_of(c.pk), "dismiss_employee", {"position": p}).ok for p in staff)
        out.append({"company": c.pk, "offers_withdrawn": withdrawn, "dismissed": dismissed})
    return {"companies": out}


def _shortage(run, shock) -> Dict[str, Any]:
    return {"offers_withdrawn": _withdraw(list(Offer.objects.filter(status="open", company__type="retail", product__food__isnull=False).order_by("pk")))}


def _late_entry(run, shock) -> Dict[str, Any]:
    run.target_population += shock["count"]
    run.save(update_fields=["target_population"])
    return {"target_population": run.target_population}


def _city_drain(run, shock) -> Dict[str, Any]:
    moved = {}
    for city in City.objects.order_by("pk").values_list("pk", flat=True):
        account = account_of(Level.MUNICIPALITY, city)
        amount = ledger.available_of(account.pk) * int(shock["percent"]) // 100
        if amount:
            res = ledger.transfer(account.pk, ledger.union_account().pk, amount, Nature.GOV_TRANSFER, key=f"shock:{run.pk}:{shock['day']}:{city}", reference_kind="rehearsal_shock", reference_id=run.pk)
            moved[city] = amount if res.ok else res.code
    return {"moved_cents": moved}


def _resignation(run, shock) -> Dict[str, Any]:
    holders = list(Mandate.objects.filter(office=shock["office"], ended_at__isnull=True).order_by("pk").values_list("holder_id", flat=True)[:shock["count"]])
    left = [p for p in holders if registry.execute_action(p, "resign_office", None).ok]
    return {"resigned": left, "open_elections": Election.objects.filter(status__in=("registration", "voting")).count()}


def _veterans(run, shock) -> Dict[str, Any]:
    """Mexe direto no banco descartável, e só nele: nenhuma ação do jogo faz isto."""
    ids = list(Player.objects.values_list("pk", flat=True))
    Player.objects.filter(pk__in=ids).update(created_at_game=F("created_at_game") - int(shock["days"]) * 86_400)
    PlayerSkill.objects.filter(player_id__in=ids, skill=Skill.CHARISMA.value, level__lt=shock["level"]).update(level=shock["level"])
    return {"players": len(ids)}


def _ruin(run, shock) -> Dict[str, Any]:
    companies = Company.objects.filter(status=CompanyStatus.OPERATING.value).order_by("pk")
    if shock["product"] is not None:
        companies = companies.filter(line__product__key=shock["product"])
    now, out = game_clock.now(), {}
    for c in companies[:shock["count"]]:
        account = company_account(c.pk)
        amount = 2 * ledger.available_of(account.pk) + 10_000_000
        key = f"shock:{run.pk}:{shock['day']}:{c.pk}"
        res = obligations.open_obligation(account.pk, ledger.union_account().pk, amount, Nature.PENALTY, key=key, reference_kind="rehearsal_shock", reference_id=key)
        if res.ok:
            Obligation.objects.filter(debtor_id=account.pk, reference_id=key).update(overdue_since=now - int(shock["age"]) * 86_400)        # só no banco descartável
        out[c.pk] = amount if res.ok else res.code
    return {"owed_cents": out}
