"""
Cobertura, lacunas, economia diária e anomalias (P1.22; 21 §21.39-21.40, §21.50-21.51). Ferramenta de Admin: só LÊ o jogo e grava em tabelas próprias; nada daqui
chega à política. Uma anomalia é um sinal de investigação, nunca a conclusão de que há um bug (21 §21.50).

Os limiares são técnicos, do instrumento de medição, e não regras de gameplay.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List

from django.db.models import Count, Sum

from companies import finance
from companies.constants import CompanyStatus, PositionKind, PositionStatus
from companies.models import Company, StockItem, Position
from core import clock as game_clock
from insolvency.models import Bankruptcy
from ledger.constants import ObligationStatus
from ledger.models import Account, Obligation
from ledger.money import competence_day_of
from politics.models import Election, Mandate
from properties.models import LotTitle

from . import memory as mem
from .actions import SYSTEM_OF
from .constants import BotStatus
from .models import Anomaly, Bot, BotActionLog, BotDecisionLog, BotRun, EconomyDay

DAY = 86_400
FEW_TRIED, LOW_SUCCESS = 0.10, 0.50             # lacuna de descoberta / de aprendizado
STUCK_DAYS = 7
REPEAT_WINDOW, REPEAT_FAILURES = 20, 16
CONCENTRATION_SHARE, CONCENTRATION_MIN_HOLDERS = 0.80, 3
CHAIN_DAYS, CHAIN_MIN, CHAIN_SHARE = 7, 3, 0.20
MATURE_DAYS, MATURE_BOTS = 14, 50               # antes disso é cedo para falar em carreira ou cargo sem ninguém


def _gini(values: List[int]) -> float:
    vals = sorted(max(0, v) for v in values)
    total = sum(vals)
    if not vals or not total:
        return 0.0
    return round((2 * sum((i + 1) * v for i, v in enumerate(vals)) / (len(vals) * total)) - (len(vals) + 1) / len(vals), 4)


# --- cobertura e lacunas ---------------------------------------------------------------------------------------------------------------

def systems(run: BotRun) -> Dict[str, Dict[str, Any]]:
    """Por sistema: quantos Bots tiveram contato, usaram, usaram com sucesso, compreendem e dominam; e o diagnóstico de 21 §21.51."""
    bots = list(Bot.objects.filter(run=run).values_list("memory", "created_game_at"))
    out = {}
    known = [(mem.knowledge(m), born) for m, born in bots if m]
    for system in sorted(set(SYSTEM_OF.values())):
        rows = [(k[system], born) for k, born in known]
        contact = sum(r["contact_at"] is not None for r, _ in rows)
        used = [(r, born) for r, born in rows if r["uses"]]
        good = sum(r["successes"] > 0 for r, _ in used)
        uses, successes = sum(r["uses"] for r, _ in used), sum(r["successes"] for r, _ in used)
        days = [(r["first_success_at"] - born) / DAY for r, born in used if r["first_success_at"] is not None]
        level = Counter(r["level"] for r, _ in rows)
        out[system] = {"bots": len(rows), "contact": contact, "tried": len(used), "succeeded": good, "uses": uses, "success_rate": round(successes / uses, 4) if uses else None,
                       "understood": level[mem.UNDERSTOOD] + level[mem.MASTERED], "mastered": level[mem.MASTERED],
                       "mean_days_to_first_success": round(sum(days) / len(days), 2) if days else None}
        out[system]["diagnosis"] = _diagnose(out[system])
    return out


def _diagnose(s: Dict[str, Any]) -> str:
    """Distingue "poucos tentaram" de "muitos tentaram e não aprenderam" (21 §21.39, §21.51)."""
    if not s["bots"]:
        return "no_data"
    if s["contact"] < FEW_TRIED * s["bots"]:
        return "lack_of_opportunity"
    if s["tried"] < FEW_TRIED * s["contact"]:
        return "lack_of_discovery"
    if s["success_rate"] is not None and s["success_rate"] < LOW_SUCCESS:
        return "learning_failure"
    if s["understood"] >= FEW_TRIED * s["bots"] and s["mastered"] == 0:
        return "known_but_not_prioritized"
    return "covered"


def coverage_extra(run: BotRun) -> Dict[str, Any]:
    """Quantidades de 21 §21.40 que vêm do estado do jogo."""
    players = Bot.objects.filter(run=run, status=BotStatus.ACTIVE.value).values_list("player_id", flat=True)
    held = Position.objects.filter(holder_id__in=players, status=PositionStatus.FILLED.value)
    careers = dict(held.values_list("kind").annotate(n=Count("holder", distinct=True)))
    return {"careers": {k.value: careers.get(k.value, 0) for k in PositionKind},
            "founders": Company.objects.filter(founder_id__in=players).values("founder").distinct().count(),
            "companies_by_star": {str(k): v for k, v in Company.objects.filter(status=CompanyStatus.OPERATING.value).values_list("stars").annotate(n=Count("pk"))},
            "offices": dict(Mandate.objects.filter(holder_id__in=players, ended_at__isnull=True).values_list("office").annotate(n=Count("pk"))),
            "property_owners": LotTitle.objects.filter(owner_kind="player", owner_id__in=players).values("owner_id").distinct().count()}


# --- economia ----------------------------------------------------------------------------------------------------------------------------

def economy_now() -> Dict[str, Any]:
    supply = {k: int(v or 0) for k, v in Account.objects.values_list("kind").annotate(s=Sum("balance"))}
    fortunes = list(Account.objects.filter(kind="player").values_list("balance", flat=True))
    operating = list(Company.objects.filter(status=CompanyStatus.OPERATING.value).values_list("pk", "type"))
    states = Counter(finance.state_of(pk).value for pk, _ in operating)
    return {"money_by_kind": supply, "money_gini": _gini(fortunes), "money_mean_cents": sum(fortunes) // len(fortunes) if fortunes else 0,
            "companies": dict(Counter(t for _, t in operating)), "company_states": dict(states), "bankruptcies": Bankruptcy.objects.count(),
            "employees": Position.objects.filter(status=PositionStatus.FILLED.value).exclude(kind=PositionKind.OWNER.value).count(),
            "open_debt_cents": sum(d - p for d, p in Obligation.objects.filter(status=ObligationStatus.OPEN.value).values_list("amount_due", "amount_paid")),
            "private_lots": LotTitle.objects.exclude(owner_kind="government").count()}


def snapshot_economy(run: BotRun) -> EconomyDay:
    """Uma foto por dia de jogo (a do mesmo dia é atualizada)."""
    now = game_clock.now()
    row, _ = EconomyDay.objects.update_or_create(run=run, game_day=competence_day_of(now), defaults={"taken_at": now, "data": economy_now()})
    return row


# --- anomalias ---------------------------------------------------------------------------------------------------------------------------

def _progress(obs: Dict[str, Any]) -> tuple:
    return tuple(float(obs.get(k) or 0) for k in ("skill_intelligence", "skill_physical", "skill_charisma", "companies_owned", "properties")) + (int(obs.get("net_worth_cents") or 0),)


def _no_progression(run, now):
    for bot in Bot.objects.filter(run=run, status=BotStatus.ACTIVE.value, created_game_at__lte=now - STUCK_DAYS * DAY):
        old = BotDecisionLog.objects.filter(bot=bot, at__lte=now - STUCK_DAYS * DAY).order_by("-at").values_list("observation", flat=True).first()
        if old and bot.last_observation and _progress(bot.last_observation) <= _progress(old) and all(
                b <= a for a, b in zip(_progress(old), _progress(bot.last_observation))):
            yield f"bot:{bot.pk}", {"days": STUCK_DAYS, "before": _progress(old), "now": _progress(bot.last_observation)}


def _repeated(run, now):
    for bot_id in Bot.objects.filter(run=run, status=BotStatus.ACTIVE.value).values_list("pk", flat=True):
        last = list(BotActionLog.objects.filter(bot_id=bot_id).order_by("-pk").values_list("action", "success", "code")[:REPEAT_WINDOW])
        if len(last) == REPEAT_WINDOW and len({a for a, _, _ in last}) == 1 and sum(not ok for _, ok, _ in last) >= REPEAT_FAILURES:
            yield f"bot:{bot_id}", {"action": last[0][0], "failures": sum(not ok for _, ok, _ in last), "codes": dict(Counter(c for _, _, c in last))}


def _concentration(run, now):
    stock = defaultdict(list)
    for product, company, quantity in StockItem.objects.filter(quantity__gt=0).values_list("product__key", "company_id", "quantity"):
        stock[product].append((quantity, company))
    for product, rows in stock.items():
        total, (top, company) = sum(q for q, _ in rows), max(rows)
        if len(rows) >= CONCENTRATION_MIN_HOLDERS and top / total >= CONCENTRATION_SHARE:
            yield f"product:{product}", {"company": company, "share": round(top / total, 4), "holders": len(rows)}


def _chain(run, now):
    recent = Bankruptcy.objects.filter(decreed_at__gt=now - CHAIN_DAYS * DAY).count()
    alive = Company.objects.filter(status=CompanyStatus.OPERATING.value).count()
    if recent >= CHAIN_MIN and recent >= CHAIN_SHARE * (alive + recent):
        yield "economy", {"bankruptcies": recent, "operating": alive, "days": CHAIN_DAYS}


def _mature(run, now) -> bool:
    return now - run.started_game_at >= MATURE_DAYS * DAY and Bot.objects.filter(run=run, status=BotStatus.ACTIVE.value).count() >= MATURE_BOTS


def _career_gap(run, now):
    if _mature(run, now):
        for kind, n in coverage_extra(run)["careers"].items():
            if n == 0:
                yield f"career:{kind}", {"holders": 0}


def _political_gap(run, now):
    done = Election.objects.filter(voting_ends_at__lte=now, voting_ends_at__gt=now - 30 * DAY)
    total, empty = done.count(), done.filter(status="no_candidates").count()
    if total and empty * 2 >= total and _mature(run, now):
        yield "elections", {"elections": total, "without_candidates": empty}


def _technical(run, now):
    rows = (BotDecisionLog.objects.filter(bot__run=run, at__gt=now - DAY, result_code__in=("EXCEPTION", "POLICY_EXCEPTION", "POLICY_ILLEGAL_ACTION"))
            .values("result_code", "chosen_action").annotate(n=Count("pk")))
    for r in rows:
        yield f"{r['result_code']}:{r['chosen_action']}", {"count": r["n"]}


DETECTORS = {"NO_PROGRESSION": _no_progression, "REPEATED_ACTION": _repeated, "MARKET_CONCENTRATION": _concentration, "BANKRUPTCY_CHAIN": _chain,
             "CAREER_GAP": _career_gap, "POLITICAL_GAP": _political_gap, "TECHNICAL_FAILURE": _technical}


def detect(run: BotRun) -> List[Anomaly]:
    """Roda todos os detectores e grava as NOVAS do dia (idempotente dentro do mesmo dia de jogo). Devolve as gravadas agora."""
    now = game_clock.now()
    day = competence_day_of(now)
    out = []
    for code, detector in DETECTORS.items():
        for subject, detail in detector(run, now):
            row, created = Anomaly.objects.get_or_create(run=run, code=code, subject=subject[:80], game_day=day, defaults={"at": now, "detail": detail})
            if created:
                out.append(row)
    return out


def daily(run: BotRun) -> bool:
    """Uma vez por dia de jogo: foto da economia e detecção. É o que o laço do Bot Test chama."""
    if EconomyDay.objects.filter(run=run, game_day=competence_day_of(game_clock.now())).exists():
        return False
    snapshot_economy(run)
    detect(run)
    return True
