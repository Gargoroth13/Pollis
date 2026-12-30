"""
Dashboard do Bot Test (21 §21.43-21.48, §21.52): só para a equipe (`is_staff`) e só leitura, exceto congelar/descongelar Bot. Fica fora do agente e fora da navegação
do jogador: ninguém sem permissão sabe por aqui quem é Bot (21 §21.42).
"""
from __future__ import annotations

from django.contrib.admin.views.decorators import staff_member_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from core.audits import audit_everything

from . import admin_tools, dashboard, learning, panel
from .models import Bot, BotDecisionLog, BotRun


def _run(run_id) -> BotRun:
    run = BotRun.objects.filter(pk=run_id).first()
    if run is None:
        raise Http404("execução inexistente")
    return run


def _page(request, title, sections, **extra):
    """A mesma informação em HTML ou, com `?format=json`, estruturada."""
    if request.GET.get("format") == "json":
        return JsonResponse(sections, json_dumps_params={"ensure_ascii": False, "default": str})
    return render(request, "bots/page.html", {"title": title, "sections": sections, **extra})


@staff_member_required
@require_GET
def index(request):
    return render(request, "bots/index.html", {"runs": BotRun.objects.order_by("-pk")[:50]})


@staff_member_required
@require_GET
def overview(request, run_id):
    run = _run(run_id)
    return _page(request, f"Execução {run.pk} — {run.name}", dashboard.overview(run), run=run)


@staff_member_required
@require_GET
def archetypes(request, run_id):
    run = _run(run_id)
    return _page(request, "Arquétipos", dashboard.archetypes(run), run=run)


@staff_member_required
@require_GET
def bots(request, run_id):
    run = _run(run_id)
    rows = Bot.objects.filter(run=run).order_by("index")
    for field in ("archetype", "goal", "specialization", "status"):
        if request.GET.get(field):
            rows = rows.filter(**{field: request.GET[field]})
    return render(request, "bots/bots.html", {"run": run, "bots": rows[:1500]})


@staff_member_required
@require_GET
def bot(request, bot_id):
    if not Bot.objects.filter(pk=bot_id).exists():
        raise Http404("Bot inexistente")
    row = Bot.objects.select_related("run").get(pk=bot_id)
    view = dashboard.bot_view(bot_id)
    if request.GET.get("format") == "json":
        return JsonResponse(view, json_dumps_params={"ensure_ascii": False, "default": str})
    return render(request, "bots/bot.html", {"bot": row, "run": row.run, "view": view})


@staff_member_required
@require_GET
def decision(request, decision_id):
    if not BotDecisionLog.objects.filter(pk=decision_id).exists():
        raise Http404("decisão inexistente")
    sections = dashboard.decision_view(decision_id)
    if request.GET.get("replay"):
        sections = {"replay": learning.replay(decision_id), **sections}
    return _page(request, f"Decisão {decision_id}", sections, replay_link=True)


@staff_member_required
@require_POST
def freeze(request, bot_id):
    if not Bot.objects.filter(pk=bot_id).exists():
        raise Http404("Bot inexistente")
    if not admin_tools.freeze(bot_id):
        admin_tools.unfreeze(bot_id)
    return redirect("bots:bot", bot_id=bot_id)


@staff_member_required
@require_GET
def economy(request, run_id):
    """Economia e desempenho da execução ao longo dos dias de jogo, em gráficos com a tabela de cada um."""
    run = _run(run_id)
    return render(request, "bots/economy.html", {"title": "Economia e desempenho", "run": run, "charts": dashboard.economy_charts(run)})


@staff_member_required
@require_GET
def integrity(request):
    """Todas as auditorias, agora. Só leitura; pode demorar num mundo grande."""
    rows = audit_everything()
    return _page(request, "Integridade", {"Auditorias": [{"sistema": app, "situação": "íntegro" if r["ok"] else f"{r['total']} problema(s)", "segundos": r["seconds"], "achados": r["findings"] or "—"} for app, r in rows.items()]})


@staff_member_required
@require_GET
def rehearsals(request):
    """Painel econômico técnico: relatórios de ensaio, sozinhos ou lado a lado (`?n=a&n=b`); `format=csv` ou `json` exporta o que está na tela."""
    chosen = {n: r for n in list(dict.fromkeys(request.GET.getlist("n")))[:panel.MOST] if (r := panel.load(n)) is not None}
    if request.GET.get("format") == "csv" and chosen:
        return HttpResponse(panel.to_csv(chosen), content_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="ensaios.csv"'})
    if request.GET.get("format") == "json" and chosen:
        return JsonResponse({n: {"days": panel.rows(r), "diagnosis": r["diagnosis"]} for n, r in chosen.items()}, json_dumps_params={"ensure_ascii": False, "default": str})
    return render(request, "bots/rehearsals.html", {"available": panel.names(), "most": panel.MOST, "chosen": list(chosen), "query": request.GET.urlencode(), "view": panel.view(chosen) if chosen else None, "folder": panel.folder()})
