"""Interface do jogador (SITEMAP): entrar, ver o estado e agir. As ações passam pelo Action Registry, o mesmo caminho dos Bots (CLAUDE.md §5.4)."""
from __future__ import annotations

from functools import wraps
from typing import Dict, List, Tuple

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.models import Usuario
from messaging import services as messaging
from players import registry
from players.models import Player
from ledger import services as ledger
from players.services import create_player, get_snapshot

from core import clock as game_clock

from . import details, fields, journal, market, nav, panels
from .texts import reason


class SignupForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = Usuario
        fields = ("username",)


def with_player(view):
    @wraps(view)
    @login_required
    def inner(request, *args, **kwargs):
        player_id = Player.objects.filter(user=request.user).values_list("pk", flat=True).first()
        if player_id is None:                                   # conta criada fora do cadastro (admin): o personagem nasce no primeiro acesso
            player_id = create_player(request.user).pk
        return view(request, player_id, *args, **kwargs)
    return inner


@require_http_methods(["GET", "POST"])
def signup(request):
    if request.user.is_authenticated:
        return redirect("web:section", slug="inicio")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            create_player(user)
        login(request, user)
        return redirect("web:section", slug="inicio")
    return render(request, "web/signup.html", {"form": form})


def _state(request, player_id):
    """O topo de todas as páginas; os avisos novos contam desde a última visita à página deles, guardada na sessão."""
    return {**panels.state(player_id), "unseen": journal.unseen(player_id, request.session.get("notices_seen_at", 0))}


def index(request):
    return redirect("web:section", slug="inicio")


def _card(player_id: int, form_id: str, available):
    action_id = nav.action_of(form_id)
    a = available[action_id]
    form = fields.rendered(player_id, form_id) if a.available else []
    why = [reason(f["empty"]) if f["empty"] else f"Nada disponível em “{f['label']}” agora." for f in form if f["kind"] == "choice" and f["required"] and not f["options"]]
    if a.available and not why:
        code = fields.refine(player_id, action_id, form)
        why = [reason(code)] if code else []
    return {"id": form_id, "name": nav.FORM_TITLES.get(form_id, a.name), "available": a.available and not why, "fields": form,
            "blocked": [reason(code) for code in (a.blocked_by or (a.code,))] if not a.available else list(dict.fromkeys(why))}


def _by_reason(cards) -> List[Tuple[str, List[str]]]:
    """O mesmo motivo aparece uma vez, com as ações que ele impede: quem não governa não precisa ler a mesma frase dez vezes."""
    out: Dict[str, List[str]] = {}
    for c in cards:
        if not c["available"]:
            out.setdefault(" ".join(c["blocked"]), []).append(c["name"])
    return list(out.items())


@require_GET
@with_player
def section(request, player_id, slug):
    current = nav.BY_SLUG.get(slug)
    if current is None:
        raise Http404("área inexistente")
    status = _state(request, player_id)
    available = {a.action_id: a for a in registry.available_actions(player_id)} if current.actions else {}
    cards = [_card(player_id, f, available) for f in current.actions]
    page = render(request, "web/section.html", {"sections": nav.SECTIONS, "current": current, "state": status, "panel": panels.PANELS[slug](player_id),
                                                "cards": [c for c in cards if c["available"]], "blocked": _by_reason(cards),
                                                "market": market.view(player_id, request.GET) if slug == "mercado" else None, "links": details.section_links(player_id, slug)})
    if slug == "mensagens":
        messaging.read_talks(player_id)                                   # as conversas de requisição aparecem inteiras nesta página: ver é ler
    return page


def _measure(player_id):
    """O que o jogador acompanha no topo da página, para dizer o que a ação mudou (20: feedback depois da ação)."""
    snap = get_snapshot(player_id)
    return {"Energia": snap.energy, "Saúde": snap.health, "Nutrição": snap.nutrition, "Burnout": snap.burnout, "Dinheiro": ledger.available_of(ledger.player_account(player_id).pk)}


def _changes(before, after) -> str:
    out = []
    for name, now in after.items():
        change = now - before[name]
        if name == "Dinheiro" and change:
            out.append(f"{name} {'+' if change > 0 else '−'} {fields.reais(abs(change))}")
        elif name != "Dinheiro" and round(change, 1):
            out.append(f"{name} {'+' if change > 0 else '−'}{f'{abs(change):.1f}'.rstrip('0').rstrip('.').replace('.', ',')}")
    return f" {'; '.join(out)}." if out else ""


@require_POST
@with_player
def act(request, player_id, slug, form_id):
    current = nav.BY_SLUG.get(slug)
    if current is None or form_id not in current.actions:
        raise Http404("ação inexistente nesta área")
    try:
        needs_target = bool(fields.fields_of(form_id))
        target = fields.target_from(form_id, request.POST, player_id) if needs_target else None
    except fields.BadInput as e:
        messages.error(request, str(e))
        return redirect("web:section", slug=slug)
    action_id = nav.action_of(form_id)
    before = _measure(player_id)
    result = registry.execute_action(player_id, action_id, target)
    if result.ok:
        messages.success(request, f"{nav.FORM_TITLES.get(form_id, registry.get_descriptor(action_id).name)}: feito.{_changes(before, _measure(player_id))}")
    else:
        messages.error(request, reason(result.code, result.detail))
    return redirect("web:section", slug=slug)


def _page_number(request) -> int:
    raw = request.GET.get("pagina", "1")
    return max(1, int(raw)) if raw.isdigit() and len(raw) < 6 else 1


def _detail(request, player_id, page):
    """Página de detalhe. Conteúdo ausente e conteúdo que o jogador não pode ver dão a MESMA resposta."""
    if page is None:
        raise Http404("não encontrado")
    return render(request, "web/detail.html", {"sections": nav.SECTIONS, "state": _state(request, player_id), "page": page})


@require_GET
@with_player
def notices(request, player_id):
    response = _detail(request, player_id, journal.page(player_id))
    request.session["notices_seen_at"] = game_clock.now()
    return response


@require_GET
@with_player
def conversation(request, player_id, pk):
    raw = request.GET.get("antes", "")
    return _detail(request, player_id, details.conversation(player_id, pk, int(raw) if raw.isdigit() and len(raw) < 19 else None))


@require_GET
@with_player
def company(request, player_id, pk):
    return _detail(request, player_id, details.company(player_id, pk, _page_number(request)))


@require_GET
@with_player
def product(request, player_id, key):
    return _detail(request, player_id, details.product(key))


@require_GET
@with_player
def player(request, player_id, pk):
    return _detail(request, player_id, details.player(pk))


@require_GET
@with_player
def government(request, player_id, level, territory):
    return _detail(request, player_id, details.government(level, territory))


@require_GET
@with_player
def contract(request, player_id, pk):
    return _detail(request, player_id, details.contract(player_id, pk))


@require_GET
@with_player
def bankruptcies(request, player_id):
    return _detail(request, player_id, details.bankruptcies())


@require_GET
@with_player
def operation(request, player_id, pk):
    return _detail(request, player_id, details.operation(player_id, pk))


@require_GET
@with_player
def statement(request, player_id):
    return _detail(request, player_id, details.my_statement(player_id, _page_number(request)))


@require_GET
@with_player
def search(request, player_id):
    return _detail(request, player_id, details.search(request.GET.get("q", "")))
