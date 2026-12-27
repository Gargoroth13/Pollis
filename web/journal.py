"""
O caminho de quem começa e os avisos do que aconteceu enquanto o jogador estava fora (SITEMAP; mandato do GD de 2026-12-27, seção 7: experiência introdutória e notificações).

Tudo sai dos registros que os sistemas já guardam: nada é gravado aqui e nada é informação que o jogador não pudesse ver nas páginas.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Tuple

from django.db.models import Q
from django.urls import reverse
from django.utils.html import format_html

from companies import jobs
from companies.models import Application, Company, PositionEvent
from contracts.models import ContractEvent
from core import clock as game_clock
from core.timeline import describe
from hospital.models import HospitalStay
from inventory import basket
from inventory.models import InventoryItem
from market.models import MarketTransaction
from military.models import Participant, RankChange
from players.models import Player
from politics import rules as politics
from politics.models import Mandate, MandateWarning, Vote
from properties.models import ActiveResidence, TitleEvent
from schools.models import Diploma, Enrollment
from skills.services import get_levels

from .texts import CARGOS, OFFICES, OPERATION_STATUS, RANKS

DAY = 86_400
WINDOW_DAYS, LIMIT, GUIDE_DAYS = 7, 60, 14


def _section(slug: str, text: str):
    return format_html('<a href="{}">{}</a>', reverse("web:section", args=[slug]), text)


def _companies(p: int) -> List[int]:
    return list(Company.objects.filter(positions__holder_id=p, positions__kind="owner").values_list("pk", flat=True))


# --- primeiros passos ------------------------------------------------------------------------------------------------------------------------

def first_steps(p: int) -> List[Dict[str, Any]]:
    """O que falta experimentar, com o porquê e onde. Some quando tudo foi feito ou depois de duas semanas de conta. Não é missão: não dá prêmio nem trava nada."""
    player = Player.objects.get(pk=p)
    if game_clock.now() - player.created_at_game > GUIDE_DAYS * DAY:
        return []
    fed = InventoryItem.objects.filter(player_id=p, product__is_consumable=True).exists()
    steps: Tuple[Tuple[bool, str, str, str], ...] = (
        (sum(get_levels(p).values()) > 0, "educacao", "Estude", "Estudar custa 10 de Energia e aumenta suas skills. Elas valem salário melhor, cursos e cargos."),
        (jobs.current_job(p) is not None or bool(_companies(p)) or politics.mandate_of(p) is not None or _soldier(p), "trabalho", "Arranje um trabalho", "O mural mostra as vagas e o que cada uma exige. Sem emprego, a sua reserva de dinheiro acaba."),
        (fed, "mercado", "Compre comida", f"Sua cesta inicial tem {basket.remaining(p)} unidades. Sem Nutrição a Saúde cai, e quem chega a zero é internado. Compre no Varejo antes de acabar."),
        (ActiveResidence.objects.filter(player_id=p).exists(), "imoveis", "Escolha onde morar", "Uma moradia melhor aumenta a QoL, e a QoL acelera a Energia e o aprendizado. Também é ela que diz onde você vota."),
        (Vote.objects.filter(voter_id=p).exists(), "politica", "Vote", "Prefeito, Governador, Presidente e Deputados são jogadores: decidem impostos, escolas, hospitais e preços."),
        (bool(_companies(p)), "empresas", "Abra uma empresa quando puder", "O jogo não tem comércio pronto: tudo o que existe à venda foi feito por alguém. Veja no Mercado o que falta."))
    if all(done for done, *_ in steps):
        return []
    return [{"passo": _section(slug, title), "por quê": why, "feito": "sim" if done else "ainda não"} for done, slug, title, why in steps]


def _soldier(p: int) -> bool:
    from military.services import soldier_of
    return soldier_of(p) is not None


# --- avisos ------------------------------------------------------------------------------------------------------------------------------------------

CONTRACTS = {"created": "recebeu uma proposta", "accepted": "foi aceito", "declined": "foi recusado", "activated": "entrou em vigor", "failed": "teve uma entrega não cumprida", "default_entered": "ficou inadimplente", "default_cured": "foi regularizado",
             "penalty_applied": "teve multa aplicada", "break_requested": "teve pedido de quebra", "closed": "foi concluído", "broken": "foi quebrado"}


def _work(p: int, since: int):
    for e in PositionEvent.objects.select_related("position__company").filter(subject=p, kind__in=("hired", "dismissed"), at__gt=since):
        yield e.at, "Trabalho", f"{'Você foi contratado como' if e.kind == 'hired' else 'Você foi dispensado do cargo de'} {CARGOS[e.position.kind]} em {e.position.company.name}."
    for a in Application.objects.select_related("position__company").filter(applicant_id=p, status="rejected", decided_at__gt=since):
        yield a.decided_at, "Trabalho", f"Sua candidatura em {a.position.company.name} foi recusada."


def _business(p: int, since: int):
    mine = _companies(p)
    for a in Application.objects.select_related("position__company", "applicant__user").filter(position__company__in=mine, created_at__gt=since, status="pending"):
        yield a.created_at, "Empresas", f"{a.applicant.user.username} se candidatou a {CARGOS[a.position.kind]} em {a.position.company.name}."
    for t in MarketTransaction.objects.select_related("product").filter(Q(seller_kind="company", seller_id__in=mine), at__gt=since).order_by("-at")[:LIMIT]:
        yield t.at, "Mercado", f"Venda de {t.quantity} × {t.product.name}."


def _agreements(p: int, since: int):
    mine = _companies(p)
    party = Q(contract__party_a_kind="player", contract__party_a_id=p) | Q(contract__party_b_kind="player", contract__party_b_id=p) | Q(contract__party_a_kind="company", contract__party_a_id__in=mine) | Q(contract__party_b_kind="company", contract__party_b_id__in=mine)
    for e in ContractEvent.objects.filter(party, at__gt=since, kind__in=CONTRACTS).exclude(actor_kind="player", actor_id=p).order_by("-at")[:LIMIT]:
        yield e.at, "Contratos", f"O contrato #{e.contract_id} {CONTRACTS[e.kind]}."


def _life(p: int, since: int):
    for s in HospitalStay.objects.filter(player_id=p, admitted_at__gt=since):
        yield s.admitted_at, "Saúde", f"Você foi internado{' por desnutrição' if s.malnutrition else ''}, com alta em {describe(s.until)}."
    for d in Diploma.objects.filter(player_id=p, at__gt=since):
        from schools.university import COURSES
        yield d.at, "Educação", f"Você se formou em {COURSES[d.course].name}."
    for e in Enrollment.objects.select_related("school").filter(player_id=p, ended_at__gt=since, end_reason="completed"):
        yield e.ended_at, "Educação", f"Sua fase escolar em {e.school.name} terminou. A universidade é o próximo passo."
    for t in TitleEvent.objects.filter(to_kind="player", to_id=p, at__gt=since):
        yield t.at, "Imóveis", f"O lote {t.lot_id} agora é seu."
    for t in TitleEvent.objects.filter(from_kind="player", from_id=p, at__gt=since):
        yield t.at, "Imóveis", f"O lote {t.lot_id} foi vendido."


def _public_life(p: int, since: int):
    for m in Mandate.objects.filter(holder_id=p, started_at__gt=since):
        yield m.started_at, "Política", f"Você tomou posse como {OFFICES[m.office]}."
    for m in Mandate.objects.filter(holder_id=p, ended_at__gt=since):
        yield m.ended_at, "Política", f"Seu mandato de {OFFICES[m.office]} terminou" + (" por inatividade." if m.end_reason == "inactive" else " por deposição." if m.end_reason == "deposed" else ".")
    for w in MandateWarning.objects.filter(mandate__holder_id=p, at__gt=since):
        yield w.at, "Política", f"Aviso: {w.days} dias sem ato de governo."
    for r in RankChange.objects.filter(soldier__player_id=p, at__gt=since):
        yield r.at, "Militar", f"Você foi nomeado {RANKS[r.new]}."
    for x in Participant.objects.select_related("operation__city").filter(player_id=p, ended_at__gt=since):
        what = "Você foi ferido e internado" if x.status == "wounded" else f"Terminou ({OPERATION_STATUS[x.operation.status]})" if x.status == "finished" else "Você saiu"
        yield x.ended_at, "Militar", f"{what}: ação #{x.operation_id} em {x.operation.city.name}."


SOURCES: Tuple[Callable, ...] = (_work, _business, _agreements, _life, _public_life)


def notices(p: int) -> List[Tuple[int, str, str]]:
    """(quando, assunto, texto) dos últimos 7 dias, do mais novo para o mais antigo."""
    since = game_clock.now() - WINDOW_DAYS * DAY
    return sorted((row for source in SOURCES for row in source(p, since)), key=lambda r: -r[0])[:LIMIT]


def unseen(p: int, seen_at: int) -> int:
    return sum(at > seen_at for at, _, _ in notices(p))


def page(p: int) -> Dict[str, Any]:
    rows = notices(p)
    return {"title": "Avisos", "subtitle": f"O que aconteceu com você nos últimos {WINDOW_DAYS} dias", "blocks": {"Avisos": [{"quando": describe(at), "assunto": subject, "o quê": text} for at, subject, text in rows] or "Nada de novo"}, "charts": [], "links": []}


