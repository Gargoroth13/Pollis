"""Dashboard técnico básico (21 §21.43-§21.45, §21.52): visão geral da execução, cobertura, ações e desempenho. Só LÊ; é ferramenta de Admin/Dev."""
from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List

from core import charts, clock as game_clock
from ledger.money import competence_day_of

from . import learning, memory as mem, monitor, population, scheduler
from .actions import system_of
from .constants import BotStatus
from .models import Anomaly, Bot, BotActionLog, BotDecisionLog, BotRun, BotTickMetric, EconomyDay, ModelVersion


def overview(run: BotRun) -> Dict[str, Any]:
    run.refresh_from_db()           # contadores mudam por fora (criação/remoção); nunca mostrar um objeto velho
    now = game_clock.now()
    by_status = dict(Counter(Bot.objects.filter(run=run).values_list("status", flat=True)))
    actions = Counter()
    failures = Counter()
    for action, success in BotActionLog.objects.filter(bot__run=run).values_list("action", "success"):
        actions[action] += 1
        if not success:
            failures[action] += 1
    codes = Counter(BotDecisionLog.objects.filter(bot__run=run).exclude(result_code="").values_list("result_code", flat=True))
    metrics = list(BotTickMetric.objects.filter(run=run).order_by("-id")[:20])
    decisions = BotDecisionLog.objects.filter(bot__run=run).count()
    return {
        "run": {"id": run.pk, "name": run.name, "status": run.status, "target_population": run.target_population, "created": run.bots_created,
                "removed": run.bots_removed, "game_version": run.game_version, "model_version": run.model_version, "global_seed": run.global_seed},
        "population": {"by_status": by_status, "active": by_status.get(BotStatus.ACTIVE.value, 0), "coverage": population.coverage(run),
                       "gaps": population.gaps(run)[:10]},
        "wellbeing": _wellbeing(run),
        "systems": monitor.systems(run), "progress": monitor.coverage_extra(run),
        "economy": EconomyDay.objects.filter(run=run).order_by("-game_day").values_list("data", flat=True).first(),
        "anomalies": [{"at": a.at, "code": a.code, "subject": a.subject, "detail": a.detail} for a in Anomaly.objects.filter(run=run).order_by("-at", "-pk")[:20]],
        "models": models_view(),
        "scheduler": {"now": now, "due_now": scheduler.backlog(now, run.pk)},
        "decisions": {"total": decisions, "by_result_code": dict(codes)},
        "actions": {"total": sum(actions.values()), "by_action": dict(actions), "failures_by_action": dict(failures),
                    "success_rate": None if not actions else round(1 - sum(failures.values()) / sum(actions.values()), 4)},
        "performance": {"recent_ticks": [{"game_at": m.game_at, "real_seconds": round(m.real_seconds, 4), "evaluated": m.evaluated, "acted": m.acted,
                                          "errors": m.errors, "backlog_after": m.backlog_after, "db_queries": m.db_queries,
                                          "db_seconds": round(m.db_seconds, 4), "cpu_seconds": round(m.cpu_seconds, 4), "rss_mb": round(m.rss_mb, 1),
                                          "gpu": None, "vram_mb": None,          # o modelo roda na CPU: sem uso de GPU a medir
                                          "decisions_per_second": None if m.real_seconds == 0 else round(m.evaluated / m.real_seconds, 2)} for m in metrics]},
    }


def bot_view(bot_id: int, decisions: int = 10) -> Dict[str, Any]:
    """Painel individual (21 §21.45): perfil, seed, agendamento, última observação e as últimas decisões com o resultado."""
    bot = Bot.objects.select_related("player").get(pk=bot_id)
    last = BotDecisionLog.objects.filter(bot=bot).order_by("-eval_no")[:decisions]
    return {"bot": bot.pk, "player": bot.player_id, "run": bot.run_id, "profile": {"archetype": bot.archetype, "personality": bot.personality, "goal": bot.goal,
                                                                                     "specialization": bot.specialization}, "status": bot.status,
            "seed": bot.seed, "next_eval_at": bot.next_eval_at, "wake_reason": bot.wake_reason, "evaluations": bot.eval_count,
            "last_observation": bot.last_observation, "traits": bot.memory.get("traits"), "knowledge": mem.knowledge(bot.memory) if bot.memory else {},
            "notes": bot.memory.get("notes", []), "plan": _plan(bot),
            "decisions": [{"eval": d.eval_no, "at": d.at, "action": d.chosen_action, "result": d.result_code, "score": d.score, "exploration": d.exploration,
                           "model": d.model_version, "seed": d.decision_seed, "reward": d.reward, "id": d.pk} for d in last]}


def _wellbeing(run: BotRun) -> Dict[str, Any]:
    """Pela última observação de cada Bot ativo (21 §21.43): sem reconsultar o jogo mil vezes."""
    rows = [o for o in Bot.objects.filter(run=run, status=BotStatus.ACTIVE.value).values_list("last_observation", flat=True) if o]
    if not rows:
        return {"observed": 0}
    return {"observed": len(rows), "hospitalized": sum(bool(o.get("hospitalized")) for o in rows), "in_elections": sum(bool(o.get("candidate")) for o in rows),
            "in_office": sum(bool(o.get("office")) for o in rows), "employed": sum(bool(o.get("employed")) for o in rows),
            "owners": sum(int(o.get("companies_owned") or 0) > 0 for o in rows), "qol_mean": round(sum(float(o["qol_current"]) for o in rows) / len(rows), 4),
            "net_worth_mean_cents": sum(int(o.get("net_worth_cents") or 0) for o in rows) // len(rows)}


def archetypes(run: BotRun) -> Dict[str, Dict[str, Any]]:
    """Comportamento agregado de cada perfil (21 §21.44)."""
    groups: Dict[str, Dict[str, Any]] = {}
    for bot in Bot.objects.filter(run=run):
        g = groups.setdefault(bot.archetype, {"bots": 0, "net_worth": [], "qol": [], "owners": 0, "exploration": [], "actions": Counter(), "rewards": Counter()})
        obs = bot.last_observation or {}
        g["bots"] += 1
        g["owners"] += int(obs.get("companies_owned") or 0) > 0
        if obs:
            g["net_worth"].append(int(obs.get("net_worth_cents") or 0))
            g["qol"].append(float(obs["qol_current"]))
        if bot.memory:
            g["exploration"].append(bot.memory["traits"]["exploration"])
            g["actions"].update({a: e["n"] for a, e in bot.memory["actions"].items()})
    sums: Dict[str, list] = {}
    for archetype, reward in BotDecisionLog.objects.filter(bot__run=run, reward__isnull=False).values_list("bot__archetype", "reward"):
        sums.setdefault(archetype, []).append(reward)

    def mean(xs, digits=4):
        return round(sum(xs) / len(xs), digits) if xs else None

    return {a: {"bots": g["bots"], "net_worth_mean_cents": mean(g["net_worth"], 0), "qol_mean": mean(g["qol"]), "owner_share": round(g["owners"] / g["bots"], 4),
                "exploration_mean": mean(g["exploration"]), "reward_mean": mean(sums.get(a, [])), "top_actions": g["actions"].most_common(5),
                "systems": dict(sum((Counter({system_of(k): n}) for k, n in g["actions"].items()), Counter()))} for a, g in sorted(groups.items())}


def _plan(bot: Bot) -> Dict[str, Any]:
    """
    21 §21.46, só com dados: objetivo de vida (perfil), o que o Bot vem perseguindo (sistema mais usado nas últimas decisões) e os fatores objetivos da última
    decisão. Não inventa narrativa de pensamento (21 §21.47).
    """
    recent = [a for a in BotDecisionLog.objects.filter(bot=bot).order_by("-eval_no").values_list("chosen_action", flat=True)[:20] if a]
    last = BotDecisionLog.objects.filter(bot=bot).order_by("-eval_no").first()
    focus = Counter(system_of(a) for a in recent).most_common(1)
    return {"life_goal": bot.goal, "specialization": bot.specialization, "current_focus": focus[0][0] if focus else None,
            "last_action": last.chosen_action if last else None, "factors": (last.exploration or {}).get("factors", []) if last else []}


def decision_view(decision_id: int) -> Dict[str, Any]:
    """Uma decisão inspecionável (21 §21.47, §21.56)."""
    d = BotDecisionLog.objects.select_related("bot").get(pk=decision_id)
    x = d.exploration or {}
    return {"decision": d.pk, "bot": d.bot_id, "at": d.at, "goal": d.goal, "model": d.model_version, "game_version": d.game_version, "seed": d.decision_seed,
            "observation": d.observation, "considered": x.get("considered", []), "chosen": d.chosen_action, "target": d.chosen_target, "score": d.score,
            "mode": x.get("kind"), "epsilon": x.get("epsilon"), "margin": x.get("margin"), "factors": x.get("factors", []), "result": d.result_code, "reward": d.reward,
            "reward_parts": d.reward_parts, "available": sorted(a for a, ok in d.available_actions.items() if ok)}


def models_view() -> Dict[str, Any]:
    """Versões do modelo com treino e avaliação, para comparar (21 §21.32-21.33, §21.62 item 14)."""
    active = learning.active()
    return {"active": active.key if active else None,
            "versions": [{"model": m.key, "parent": m.parent.key if m.parent else None, "status": m.status, "training": m.training,
                          "improved": (m.evaluation or {}).get("improved"), "regressed": (m.evaluation or {}).get("regressed"),
                          "checks": (m.evaluation or {}).get("checks")} for m in ModelVersion.objects.select_related("parent").order_by("-number")[:20]]}


def economy_charts(run: BotRun) -> List[Dict[str, Any]]:
    """Uma série por gráfico, dos retratos diários (`EconomyDay`) e das medidas de cada passada (`BotTickMetric`)."""
    days = list(EconomyDay.objects.filter(run=run).order_by("game_day"))[-60:]
    first = days[0].game_day if days else 0
    label = lambda d: f"dia {d - first}"
    plain = lambda v: f"{v:,.0f}".replace(",", ".")
    two = lambda v: f"{v:.2f}".replace(".", ",")
    money = lambda v: "R$ " + plain(v)
    get = lambda read: [(label(d.game_day), read(d.data)) for d in days]
    out = [charts.chart("Dinheiro com os jogadores", charts.line, get(lambda x: x["money_by_kind"].get("player", 0) / 100), money),
           charts.chart("Dinheiro com as empresas", charts.line, get(lambda x: x["money_by_kind"].get("company", 0) / 100), money),
           charts.chart("Dívida vencida em aberto", charts.line, get(lambda x: x["open_debt_cents"] / 100), money),
           charts.chart("Desigualdade do dinheiro (Gini)", charts.line, get(lambda x: x["money_gini"]), two, "0 = todos iguais; 1 = um só com tudo."),
           charts.chart("Pessoas empregadas", charts.bars, get(lambda x: float(x["employees"])), plain),
           charts.chart("Empresas em operação", charts.bars, get(lambda x: float(sum(x["companies"].values()))), plain),
           charts.chart("Falências acumuladas", charts.bars, get(lambda x: float(x["bankruptcies"])), plain)]
    speed: Dict[int, List[float]] = {}
    for at, n, seconds, backlog in BotTickMetric.objects.filter(run=run).order_by("game_at").values_list("game_at", "evaluated", "real_seconds", "backlog_after"):
        row = speed.setdefault(competence_day_of(at), [0.0, 0.0, 0.0])
        row[0], row[1], row[2] = row[0] + n, row[1] + seconds, max(row[2], backlog)
    recent = sorted(speed.items())[-60:]
    out += [charts.chart("Decisões por segundo", charts.line, [(label(d), r[0] / r[1] if r[1] else None) for d, r in recent], two),
            charts.chart("Maior fila de Bots atrasados", charts.bars, [(label(d), r[2]) for d, r in recent], plain)]
    return out
