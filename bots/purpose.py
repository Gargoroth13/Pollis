"""
Para que serve a ação (GD 2026-12-30, seção 7): utilidade, contexto, custo de oportunidade e objetivos que duram.

O ensaio de 90 dias com 40 Bots teve 13.872 envios de item, 10.077 trocas de substituto político e 5.984 sugestões de lei: a ação estava disponível, não custava Energia e rendia um pouco de reward
a cada vez, para sempre. Um jogador só faz essas coisas quando servem para algo. Aqui ficam as perguntas que ele se faria; os enumeradores de alvo (`bots.targets`) só oferecem o que tem resposta.
Nenhuma trava de jogo nasce daqui: a máscara e as regras são as mesmas de todos, e um humano pode trocar de substituto cem vezes se quiser.

  convicção     cada pessoa tem um valor ideal para cada lei, que NÃO muda de um dia para o outro: vem da semente dela e, nas leis que mexem no bolso, de ser patrão ou empregado. Ela propõe um passo
                na direção do ideal, apoia quem vai para lá, e se cala quando a lei já está perto
  viagem        só há motivo onde a presença é exigida (inscrever-se na sede do governo) ou para quem gosta de conhecer lugares, uma vez cada, com troco
  presente      a poucos amigos, do que sobra, de vez em quando
  repasse       o governo de cima cobre o que falta ao de baixo, sem ficar sem o próprio; as contas públicas são públicas (09)

Só entra informação que o próprio jogador teria. Desligado com `--agent '{"purpose": 0}'`: é o grupo de comparação.
"""
from __future__ import annotations

import random
from decimal import Decimal
from typing import Any, Dict, List, Optional

from django.db.models import Min, Sum

from budget.constants import Level
from budget.fiscal import account_of
from catalog import services as catalog
from companies.constants import PositionKind, PositionStatus
from companies.models import Position
from core import clock as game_clock
from core.readscope import memo, per_pass
from hospital.models import HospitalStay
from inventory.basket import daily_nutrition_need
from inventory.models import InventoryItem, Shipment
from ledger import services as ledger
from ledger.constants import AccountKind, Nature, ObligationStatus
from ledger.models import Entry, Obligation
from ledger.money import competence_day_of
from legislation import campaigns, catalog as laws_catalog, laws
from legislation.constants import ACTIVE as OPEN_PROPOSALS
from legislation.models import Proposal, Suggestion, VoteRecord, VoteRound
from market import subsidy
from market.models import Offer
from players.models import Player
from properties import valuation
from properties.models import Auction, LotTitle

from . import tuning
from .constants import Goal, Personality
from .seeds import derive_seed, rng_for

DAY = 86_400
AGAIN_DAYS = 30                          # a mesma sugestão não se repete antes disto
GIFT_DAYS, KEEP_FOOD = 7, 4              # um presente por amigo por semana; e só do que passa de um dia e pouco de comida
BETTER = Decimal("1.25")                 # quanto a mais uma vaga precisa pagar para alguém trocar de emprego
RICH_ENOUGH = 30                         # com menos dias de comida do que isto guardados, ninguém contribui para a milícia
NEIGHBOUR_DAYS, OWN_DAYS = 30, 60        # quantos dias de gasto o governo de baixo deveria ter, e quantos o de cima guarda para si
CURIOUS = {Personality.EXPLORER.value, Personality.CHAOTIC.value, Personality.ADVERSARIAL.value}
FRIENDS = {Personality.SOCIAL.value: 5, Personality.CASUAL.value: 2, Personality.CHAOTIC.value: 2}


def on() -> bool:
    return tuning.get("purpose") > 0


# --- convicções políticas -------------------------------------------------------------------------------------------------------------------------

# (patrão, os demais): +1 quer mais alto, −1 mais baixo. Só onde o interesse próprio é claro; nas outras cada um tem a sua opinião.
INTEREST = {("minimum_wage", "cents"): (-1, 1), ("price_margin_category:food", "upper_percent"): (1, -1), ("sales_tax", "percent"): (-1, -1), ("sector_subsidy:food", "percent"): (1, 1), ("income_tax", "percent"): (-1, 0)}


def ideal(player_id: int, owner: bool, law_key: str, param) -> Decimal:
    """O valor que esta pessoa acha certo: até 40% da faixa além do padrão da lei, para o lado dela. Sempre o mesmo enquanto ela não muda de lado (virar patrão muda)."""
    rng = rng_for(derive_seed("conviction", player_id, law_key, param.name))
    draw, strength = rng.choice((-1, 0, 1)), Decimal(rng.randint(1, 4)) / 10
    side = INTEREST.get((law_key, param.name), (0, 0))[0 if owner else 1] or draw
    low, high = Decimal(str(param.minimum)), Decimal(str(param.maximum))
    start = low if param.default is None else Decimal(str(param.default))
    room = min(high - low, max(start - low, Decimal(1)) * 3) if side > 0 else start - low           # numa faixa enorme (preço, salário), o que se acha razoável é da ordem do que já existe
    return min(high, max(low, start + side * strength * room))


def step_to_ideal(player_id: int, owner: bool, spec, param, value) -> Optional[Any]:
    """O próximo valor a propor, no máximo 1/10 da faixa por vez; None quando a lei já está perto do que a pessoa quer."""
    goal, now = ideal(player_id, owner, spec.key, param), Decimal(str(value))
    step = (Decimal(str(param.maximum)) - Decimal(str(param.minimum))) / 10
    if param.kind == "int":
        step = max(Decimal(1), step.to_integral_value())
    if abs(goal - now) < min(step / 2, max(abs(now) / 10, Decimal("0.5"))):
        return None
    new = goal if abs(goal - now) <= step else now + (step if goal > now else -step)
    new = new.to_integral_value() if param.kind == "int" else new.quantize(Decimal("0.01"))
    return None if new == now else int(new) if param.kind == "int" else format(new.normalize(), "f")


def support(player_id: int, owner: bool, law_key: Optional[str], params: Optional[Dict[str, Any]]) -> int:
    """+1 se a mudança aproxima a lei do que a pessoa quer, −1 se afasta, 0 se não faz diferença (ou se é um texto sem parâmetros)."""
    spec = laws_catalog.get(law_key) if law_key else None
    if spec is None or not params:
        return 0
    if spec.temporary:                                   # campanha de saúde: ninguém é contra menos dias de hospital
        return 1
    total = Decimal(0)
    for p in spec.params:
        new, now = params.get(p.name), laws.value(spec.key, p.name)
        if new is None or now is None or Decimal(str(new)) == Decimal(str(now)):
            continue
        goal, span = ideal(player_id, owner, spec.key, p), max(Decimal(1), Decimal(str(p.maximum)) - Decimal(str(p.minimum)))
        total += (abs(Decimal(str(now)) - goal) - abs(Decimal(str(new)) - goal)) / span
    return 1 if total > 0 else -1 if total < 0 else 0


def agenda(player_id: int, owner: bool, rng: random.Random, now: int, most: int = 4) -> List[Dict[str, Any]]:
    """As mudanças que esta pessoa defende e que ninguém já pôs na mesa: nem proposta em andamento, nem sugestão esperando resposta, nem a que ela mesma sugeriu há menos de `AGAIN_DAYS` dias."""
    busy = set(Proposal.objects.filter(status__in=[x.value for x in OPEN_PROPOSALS]).values_list("law_key", flat=True))
    busy |= set(Suggestion.objects.filter(status="pending").values_list("law_key", flat=True))
    busy |= set(Suggestion.objects.filter(author_id=player_id, created_at__gt=now - AGAIN_DAYS * DAY).values_list("law_key", flat=True))
    out = []
    for spec in laws_catalog.all_laws():
        if spec.key in busy:
            continue
        current = {p.name: laws.value(spec.key, p.name) for p in spec.params}
        wanted = [(p.name, new) for p in spec.params if current[p.name] is not None and (new := step_to_ideal(player_id, owner, spec, p, current[p.name])) is not None]
        if wanted:
            name, new = rng.choice(wanted)
            out.append({"law": spec.key, "params": {**current, name: new}})
    out = out if len(out) <= most else rng.sample(out, most)
    return out + _health_campaign(now)


SICK_SHARE = 20                          # uma pessoa internada em cada tantas já é problema público


def _health_campaign(now: int) -> List[Dict[str, Any]]:
    """Muita gente internada e a União com folga: vale propor a campanha de saúde (só existe quando as campanhas estão ligadas). Quantos estão internados é público, na página dos hospitais."""
    keys = laws_catalog.family_keys(campaigns.PREFIX)
    if not keys or HospitalStay.objects.filter(until__gt=now).count() * SICK_SHARE < Player.objects.count():
        return []
    dear = int(campaigns.cost(len(keys) - 1, 30, Decimal(50)).value)
    return [{"law": k, "params": {"percent": "50", "days": 30}} for k in keys] if ledger.available_of(ledger.union_account().pk) > 20 * dear else []


def laws_to_vote(player_id: int) -> List[int]:
    """As propostas em votação em que este Deputado tem cadeira e ainda não votou. Em 70 dias de ensaio a Câmara deu 33 votos para 107 propostas: tudo caía por falta de voto, não por rejeição."""
    return [r.proposal_id for r in VoteRound.objects.filter(status="open") if player_id in r.seats and not VoteRecord.objects.filter(round=r, deputy_id=player_id).exists()]


# --- presentes -----------------------------------------------------------------------------------------------------------------------------------------

def friends(player_id: int, personality: Optional[str]) -> List[int]:
    """Os mesmos de sempre: escolhidos pela semente da pessoa, entre quem existia quando ela chegou ou chegou pouco depois."""
    k = FRIENDS.get(personality or "", 1)
    others = list(Player.objects.exclude(pk=player_id).order_by("pk").values_list("pk", flat=True)[:200])
    rng = rng_for(derive_seed("friends", player_id))
    return sorted(others, key=lambda p: (derive_seed("friend", player_id, p), p))[:k] if others and rng.random() < 0.9 else []


def gifts(player_id: int, personality: Optional[str], now: int) -> List[Dict[str, Any]]:
    """Do que sobra: comida além de `KEEP_FOOD` unidades, ou um bem que a pessoa tem repetido; no máximo um presente por amigo por semana."""
    have = list(InventoryItem.objects.filter(player_id=player_id, quantity__gt=0).values_list("product__key", "product__is_consumable", "quantity"))
    food = sum(q for _, eat, q in have if eat)
    extra = [key for key, eat, q in have if (eat and food > KEEP_FOOD) or (not eat and q > 1)]
    if not extra:
        return []
    lately = set(Shipment.objects.filter(sender_id=player_id, at__gt=now - GIFT_DAYS * DAY).values_list("recipient_id", flat=True))
    return [{"recipient": f, "product": key, "quantity": 1} for f in friends(player_id, personality) if f not in lately for key in extra[:2]]


def dues(player_id: int, militia_id: int, spare: int, now: int) -> List[Dict[str, Any]]:
    """
    A contribuição para a milícia: uma por semana, de quem tem folga. Doar não custa Energia, e no ensaio de 60 dias houve 5.263 doações, de 1% a 5% do que restava a cada vez: R$ 154 mil saíram do
    bolso de trabalhadores, e a mediana do dinheiro caiu de R$ 4.100 para R$ 1.200.
    """
    if food_days(spare) < RICH_ENOUGH or Entry.objects.filter(from_account=ledger.player_account(player_id), nature=Nature.DONATION.value, to_account__kind=AccountKind.MILITIA_BANK.value, competence_day__gt=competence_day_of(now) - GIFT_DAYS).exists():
        return []
    return [{"militia": militia_id, "amount_cents": spare * share // 100} for share in (1, 3) if spare * share >= 100]


# --- largar o que se tem ----------------------------------------------------------------------------------------------------------------------------------------

def wants(player_id: int, action: str) -> bool:
    """Há motivo para desfazer isto? Pedir demissão: salário atrasado, ou uma vaga aberta que pague ao menos um quarto a mais. As outras ações ficam com a cautela de `policy`."""
    if action != "resign" or not on():
        return True
    job = Position.objects.filter(holder_id=player_id, status=PositionStatus.FILLED.value).exclude(kind=PositionKind.OWNER.value).values_list("salary", flat=True).first()
    if job is None:
        return True
    return (Position.objects.filter(status=PositionStatus.OPEN.value, salary__gte=job * BETTER).exists()
            or Obligation.objects.filter(creditor=ledger.player_account(player_id), nature=Nature.WAGE.value, status=ObligationStatus.OPEN.value).exists())


# --- repasses entre governos ------------------------------------------------------------------------------------------------------------------------------

LEVEL_KIND = {Level.UNION: AccountKind.UNION.value, Level.STATE: AccountKind.STATE.value, Level.MUNICIPALITY: AccountKind.MUNICIPALITY.value}


def daily_spending(level: Level, territory: int, days: int = 14) -> int:
    """Gasto médio por dia, sem os repasses, nas contas públicas do governo."""
    account, today = account_of(level, territory), competence_day_of(game_clock.now())
    spent = Entry.objects.filter(from_account=account, competence_day__gte=today - days, competence_day__lt=today).exclude(nature=Nature.GOV_TRANSFER.value).aggregate(v=Sum("amount"))["v"] or 0
    return int(spent) // days


def transfers(level: Level, territory: int, below: Level, recipients: List[int]) -> List[Dict[str, Any]]:
    """Quem está com menos de `NEIGHBOUR_DAYS` dias de gasto em caixa recebe o que falta para isso, do que passa de `OWN_DAYS` dias de gasto de quem manda. Ninguém precisando, ninguém recebe."""
    spare = ledger.available_of(account_of(level, territory).pk) - daily_spending(level, territory) * OWN_DAYS
    out = []
    for t in recipients:
        missing = daily_spending(below, t) * NEIGHBOUR_DAYS - ledger.available_of(account_of(below, t).pk)
        amount = min(missing, spare)
        if amount > 0:
            out.append({"from": {"level": level.value, "id": territory}, "to": {"level": below.value, "id": t}, "amount": amount})
    return out


# --- gastar com o que demora a voltar -------------------------------------------------------------------------------------------------------------------------

STUDIOUS = {Goal.EDUCATION.value: 50, Goal.CAREER.value: 40, Goal.PRESIDENCY.value: 25}         # % do que sobra que a pessoa aceita pôr num curso; quem tem outro objetivo, 10%
LANDED = {Goal.PROPERTIES.value: 60, Goal.COMPANIES.value: 25, Goal.WEALTH.value: 25}             # o mesmo para um terreno


def afford_course(goal: Optional[str], spare: int, price: int) -> bool:
    return price * 100 <= spare * STUDIOUS.get(goal or "", 10)


def favourite_course(player_id: int, courses: List[str]) -> Optional[str]:
    """O curso que esta pessoa quer fazer, sempre o mesmo: ninguém se matricula em Direito porque a porta estava aberta."""
    return min(courses, key=lambda c: derive_seed("course", player_id, c), default=None)


def lots_of(player_id: int) -> int:
    """Os lotes da pessoa e os leilões que ela está ganhando agora. Sem contar os lances, um Bot arrematou nove terrenos no primeiro dia, gastou R$ 4.701 dos R$ 5.000 e passou fome dono de tudo aquilo."""
    return (LotTitle.objects.filter(owner_kind="player", owner_id=player_id).count()
            + Auction.objects.filter(status="open", top_bidder_kind="player", top_bidder_id=player_id).count())


def land_budget(goal: Optional[str], spare: int, owned: int) -> int:
    """Até quanto vai o lance da pessoa por um terreno para si. Quem já tem dois e não vive de imóveis não procura outro."""
    return 0 if owned >= 2 and goal != Goal.PROPERTIES.value else spare * LANDED.get(goal or "", 10) // 100


WEALTHY_DAYS = 30                        # com tantos dias de comida guardados, trabalhar deixa de ser urgência
TRIP_DAYS = 3                            # um passeio de curiosidade a cada tantos dias


@per_pass
@memo
def day_of_food() -> int:
    """
    O que custa um dia da comida mais barata à venda, já com o subsídio; 0 quando não há comida à venda. O mesmo número de `search.cheapest_per_product`, numa consulta só: cada Bot pergunta isto a cada
    avaliação, e a pesquisa completa levava um quarto do tempo de decidir.
    """
    rows = Offer.objects.filter(status="open", company__status="operating", company__type="retail", product__food__nutrition_amount__gt=0).order_by().values_list("product__key").annotate(price=Min("unit_price_cents"))
    costs = [subsidy.net_unit(catalog.get_product(key), price) / float(catalog.food_of(key).nutrition_amount) for key, price in rows]
    return int(min(costs, default=0) * float(daily_nutrition_need().value))


def food_days(money_cents: int) -> int:
    """Quantos dias de comida o dinheiro livre compra (até 99). É a conta de quem decide entre trabalhar e estudar."""
    day = day_of_food()
    return min(99, max(0, money_cents) // day) if day else 99


def fair_price(lot_id: int, now: int) -> int:
    """Quanto o lote vale pela avaliação pública dele, a mesma que a página do imóvel mostra."""
    return int(valuation.value_of(lot_id, now)[0])


def curious(personality: Optional[str], goal: Optional[str]) -> bool:
    return personality in CURIOUS or goal == Goal.DISCOVERY.value
