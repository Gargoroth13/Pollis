"""
Serviços do estado do jogador: ÚNICO ponto de entrada para mudar este estado.

Jogadores reais e bots chamam as mesmas funções (design/21). Cada serviço:
  1. abre transação e trava a linha do jogador (select_for_update);
  2. faz o catch-up lazy até AGORA (04 §22: "On Access processa o estado lazy antes de novas ações");
  3. valida e aplica a regra (rules.py);
  4. devolve ActionResult estruturado. Recusa de regra NÃO é exceção: é um código
     (INSUFFICIENT_ENERGY, BURNOUT_ACTIVE...), para que bots e UI reajam sem try/except.

O tempo vem SEMPRE de core.clock (injetável), lido uma vez por chamada.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional

from django.db import transaction

from core import clock as game_clock
from core.breakdown import D, Explained
from core.readscope import once, read_scope, steady_scope
from core.ticks import catch_up
from core.prepared import first, prepared, update_row

from . import hooks, rules
from .balance import get_balance
from .hooks import ActionHookContext, ActivityContext
from .models import FOOD, LEISURE, Player, QolEffect
from .qol import qol_base, qol_base_effective, qol_current
from .rules import Action, q
from .tick_handlers import PLAYER, CycleContext


@dataclass(frozen=True)
class ActionResult:
    ok: bool
    code: str  # "OK" ou um código de recusa
    detail: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EffectSpec:
    """Efeito temporário de QoL que acompanha uma ação (ex.: o buff de uma atividade de Lazer)."""
    source: str
    amount: Decimal
    duration_seconds: int


def _refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


@prepared
def _player_for_update(player_id):
    return Player.objects.select_for_update().filter(pk=player_id)


def _locked(player_id: int) -> Player:
    player = first(_player_for_update(player_id))
    if player is None:
        raise Player.DoesNotExist(f"jogador {player_id} não existe")
    player._read = _values(player)
    return player


def _values(player: Player) -> tuple:
    return tuple(getattr(player, f.attname) for f in Player._meta.concrete_fields)


def _save(player: Player) -> None:
    """Grava o jogador só se algo mudou desde a leitura: observar duas vezes no mesmo instante não reescreve a linha."""
    values = _values(player)
    if values != getattr(player, "_read", None):
        update_row(player)
        player._read = values


def _catch_up(player: Player, now: int, *, access_hooks: bool = True) -> None:
    """Processa os ciclos de 10 min pendentes (lazy, 04 §22) e roda os hooks de acesso (On Access)."""
    bal = get_balance()
    ctx = CycleContext(player, bal)
    # Checkpoints (hooks.register_checkpoint): o catch-up é dividido nos instantes pedidos para que o estado exato de cada um
    # possa ser lido antes de qualquer mudança posterior. Dividir é NEUTRO para o jogo: só os CICLOS (que já são divisíveis)
    # são processados até `t`; os hooks de acesso (Auto-consumo, chegada de viagem...) continuam rodando UMA vez, no acesso
    # real (`now`), exatamente como sem checkpoints — quem lê um instante não pode alterar o resultado do jogo (design/14 §14.11).
    for t, callbacks in hooks.checkpoints_between(player, player.processed_until, now):
        with read_scope():                             # dentro dos ciclos a moradia não muda: é lida uma vez, não uma vez por ciclo
            result = catch_up(PLAYER, player.processed_until, ctx, until=t)
        player.processed_until = max(player.processed_until, result.processed_until)
        for callback in callbacks:
            callback(player, t, bal)
    with read_scope():
        result = catch_up(PLAYER, player.processed_until, ctx, until=now)
    player.processed_until = max(player.processed_until, result.processed_until)
    if access_hooks:
        hooks.run_access_hooks(player, now)  # ex.: concluir o que venceu entre o último ciclo e `now`


@contextmanager
def locked_player(player_id: int):
    """
    Sessão de serviço para OUTROS sistemas (ex.: viagem): transação atômica, linha do jogador travada e catch-up até
    AGORA; salva o jogador ao sair. Dá a eles o mesmo caminho de perform_action, sem duplicar a lógica.
    Devolve (player, now, bal).
    """
    with transaction.atomic():
        player = _locked(player_id)
        now = game_clock.now()
        _catch_up(player, now)
        yield player, now, get_balance()
        _save(player)


def _block_reasons(player: Player, action: Action, now: int, bal, activity) -> List[str]:
    """Motivos do próprio players (04) + os acrescentados por outros sistemas via provedores de bloqueio."""
    if activity is None:
        return list(once(("block_reasons", player.pk, action, now), lambda: _compute_block_reasons(player, action, now, bal, None)))
    return _compute_block_reasons(player, action, now, bal, activity)


def _compute_block_reasons(player: Player, action: Action, now: int, bal, activity) -> List[str]:
    reasons = rules.block_reasons(player, action, now, bal)
    return reasons + [r for r in hooks.run_block_providers(player, action, now, activity) if r not in reasons]


def action_refusal(player: Player, action: Action, now: int, bal, activity: Optional[ActivityContext] = None
                   ) -> Optional[ActionResult]:
    """
    Recusa de regra de Trabalhar/Estudar/Lazer para um jogador JÁ travado e processado até `now`, ou None se a ação pode
    ser feita agora: primeiro os bloqueios (do players + provedores de outros sistemas; recusa com o primeiro motivo e a
    lista completa em `reasons`), depois a Energia. FONTE ÚNICA: `perform_action` executa e o Action Registry consulta
    exatamente esta função, sem duplicar a regra. Não escreve nada.
    """
    reasons = _block_reasons(player, action, now, bal, activity)
    if reasons:
        return _refuse(reasons[0], reasons=reasons)
    cost = rules.energy_cost(action, bal)
    if player.energy < cost:
        return _refuse("INSUFFICIENT_ENERGY", energy=str(player.energy), required=str(cost))
    return None


def _apply_effect(player: Player, category: str, spec: EffectSpec, now: int) -> None:
    """Um efeito por categoria; o novo SUBSTITUI o anterior, nunca soma (04 §4.4)."""
    if spec.duration_seconds <= 0:
        raise ValueError("duration_seconds deve ser > 0")
    QolEffect.objects.update_or_create(
        player=player, category=category,
        defaults={"source": spec.source, "amount": D(spec.amount),
                  "starts_at": now, "expires_at": now + spec.duration_seconds},
    )


@transaction.atomic
def create_player(user, *, now: Optional[int] = None) -> Player:
    """Estado inicial do 04 §24. Outros sistemas inicializam o seu estado via hooks de criação."""
    bal = get_balance()
    now = game_clock.now() if now is None else now
    player = Player(
        user=user, energy=bal.energy_max, health=bal.health_initial, nutrition=bal.nutrition_initial,
        burnout=Decimal(0), processed_until=now, created_at_game=now,
    )
    rules.update_health_flags(player, now, bal)
    player.save()
    hooks.run_player_created_hooks(player, now)
    return player


@transaction.atomic
def sync_player_until(player_id: int, until: int) -> Player:
    """
    Processa o jogador só até `until` (<= agora; instante passado/atual), idempotente. Para tarefas do mundo que precisam do
    estado exato de um instante (snapshot de QoL): quem já foi processado além de `until` não é alterado.
    NEUTRO para o jogo: só processa os ciclos até `until`; os hooks de acesso (Auto-consumo, viagem...) NÃO rodam aqui — rodam
    no próximo acesso real do jogador, como se esta chamada não tivesse existido (design/14 §14.11).
    """
    if until > game_clock.now():
        raise ValueError("`until` não pode estar no futuro")
    player = _locked(player_id)
    if player.processed_until <= until:
        _catch_up(player, until, access_hooks=False)
        update_row(player)
    return player


@transaction.atomic
def sync_player(player_id: int) -> Player:
    """Atualiza o jogador até o momento atual (idempotente) e o devolve."""
    player = _locked(player_id)
    _catch_up(player, game_clock.now())
    player.save()
    return player


@dataclass(frozen=True)
class PlayerSnapshot:
    """Leitura completa e EXPLICADA do estado (observável por UI e bots)."""
    at: int
    energy: Decimal
    health: Decimal
    nutrition: Decimal
    burnout: Decimal
    burnout_active: bool
    health_critical: bool
    hospitalized: bool
    work_blocked_by: List[str]
    study_blocked_by: List[str]
    leisure_blocked_by: List[str]
    qol_base: Explained
    qol_base_effective: Explained
    qol_current: Explained
    energy_regen_per_cycle: Explained
    health_change_per_cycle: Explained


def get_snapshot(player_id: int) -> PlayerSnapshot:
    with locked_player(player_id) as (player, now, bal):
        return snapshot_of(player, now, bal)


def snapshot_of(player: Player, now: int, bal) -> PlayerSnapshot:
    """O retrato de um jogador JÁ travado e processado até `now`. Não escreve."""
    structural = qol_base(player, now, bal)
    effective = qol_base_effective(player, now, bal, structural=structural)
    return PlayerSnapshot(
        at=now, energy=player.energy, health=player.health, nutrition=player.nutrition,
        burnout=player.burnout, burnout_active=player.burnout_active,
        health_critical=player.health_critical, hospitalized=player.is_hospitalized(now),
        work_blocked_by=_block_reasons(player, Action.WORK, now, bal, None),
        study_blocked_by=_block_reasons(player, Action.STUDY, now, bal, None),
        leisure_blocked_by=_block_reasons(player, Action.LEISURE, now, bal, None),
        qol_base=structural, qol_base_effective=effective,
        qol_current=qol_current(player, now, bal, effective=effective),
        energy_regen_per_cycle=rules.energy_regen(player, now, bal),
        health_change_per_cycle=rules.health_change(player, now, bal),
    )


def burnout_risk_for(player: Player, action: Action, now: int, explicit=None):
    """(multiplicador, detalhamento) do risco de Burnout desta ação: o informado por quem chamou ou o dos provedores (02 §9.2)."""
    if explicit is not None:
        return D(explicit), None
    if action is Action.LEISURE:
        return Decimal(1), None                          # o risco só modula ganhos (Trabalhar/Estudar)
    resolved = hooks.resolve_burnout_risk(player, action, now)
    return (Decimal(1), None) if resolved is None else (resolved.value, resolved)


@transaction.atomic
def perform_action(player_id: int, action: Action, *, burnout_risk=None,
                   effect: Optional[EffectSpec] = None,
                   activity: Optional[ActivityContext] = None) -> ActionResult:
    """
    Trabalhar, Estudar ou Lazer: custo FIXO de Energia (04 §2.2: o jogador não escolhe quanto gastar),
    alteração de Burnout (+5/+3/-10) e, no Lazer, o efeito temporário da atividade (categoria Lazer).
    `burnout_risk`: multiplicador de risco de Burnout (02 §9.2), 1 = 100%. Se não for informado, os provedores de risco
    (players.hooks; ex.: o Advogado da empresa do jogador) o resolvem; sem provedor, 100%.
    `activity`: o que a atividade oferece a OUTROS sistemas (ex.: skills que desenvolve). Os hooks
    registrados (players.hooks) reagem a ela dentro desta mesma transação, depois do sucesso da ação.
    Se `activity` não for informada, os provedores de atividade (players.hooks; ex.: o emprego do jogador, design/02 §6) a resolvem.
    """
    bal = get_balance()
    player = _locked(player_id)
    now = game_clock.now()
    with steady_scope():                                 # emprego, residência, leis e capital não mudam no meio de um Trabalho, Estudo ou Lazer
        _catch_up(player, now)
        risk, risk_detail = burnout_risk_for(player, action, now, burnout_risk)
        if activity is None:
            activity = hooks.resolve_activity(player, action, now)      # o cargo/curso informa a atividade (design/02 §6)

        if effect is not None and action is not Action.LEISURE:
            raise ValueError("Só a ação de Lazer aplica efeito de QoL próprio (04 §19).")
        refusal = action_refusal(player, action, now, bal, activity)
        if refusal is not None:
            _save(player)
            return refusal
        cost = rules.energy_cost(action, bal)

        _save(player)                                        # o catch-up já feito fica gravado mesmo se um hook recusar adiante
        savepoint = transaction.savepoint()
        player.energy = q(player.energy - cost)
        change = rules.burnout_change(action, risk, bal, risk_detail)
        rules.apply_burnout_change(player, change.value, bal)
        if action is Action.WORK:
            player.last_work_at = now
        if effect is not None:
            _apply_effect(player, LEISURE, effect, now)
        try:
            hook_results = hooks.run_action_hooks(ActionHookContext(player, action, now, bal, activity))
        except hooks.ActionHookRefusal as refused:           # recusa sob lock: nada do que a ação e os hooks fizeram permanece
            transaction.savepoint_rollback(savepoint)
            player.refresh_from_db()
            return _refuse(refused.code, **refused.detail)
        transaction.savepoint_commit(savepoint)
        update_row(player)
        return ActionResult(True, "OK", {
            "energy": player.energy, "energy_spent": cost, "burnout": player.burnout,
            "burnout_active": player.burnout_active, "burnout_change": change, "hooks": hook_results,
        })


def apply_food_locked(player: Player, nutrition_gain, effect: Optional[EffectSpec], now: int) -> None:
    """
    Efeito de um alimento sobre um jogador JÁ travado e processado até `now`: Nutrição + efeito temporário de Comida (04 §15-16).
    NÃO trava, NÃO faz catch-up e NÃO salva: é o núcleo que `consume_food` e o Auto-consumo (hook de acesso, que roda DENTRO do
    catch-up) compartilham, para que o consumo automático use exatamente a regra do manual sem reentrar em `_catch_up`.
    """
    gain = D(nutrition_gain)
    if gain < 0:
        raise ValueError("nutrition_gain deve ser >= 0")
    rules.apply_food(player, gain, get_balance())
    if effect is not None:
        _apply_effect(player, FOOD, effect, now)


@transaction.atomic
def consume_food(player_id: int, nutrition_gain, *, effect: Optional[EffectSpec] = None) -> ActionResult:
    """
    Efeito de um alimento: Nutrição + eventual efeito temporário da categoria Comida (04 §15-16).
    O item, o inventário e o catálogo de ganhos pertencem a seus próprios sistemas.
    """
    if D(nutrition_gain) < 0:
        return _refuse("INVALID_AMOUNT")
    player = _locked(player_id)
    now = game_clock.now()
    _catch_up(player, now)
    apply_food_locked(player, nutrition_gain, effect, now)
    player.save()
    return ActionResult(True, "OK", {"nutrition": player.nutrition})


@transaction.atomic
def change_health(player_id: int, delta, source: str) -> ActionResult:
    """Dano/cura vindos de outros sistemas (tratamento, eventos, condições). `source` identifica a origem."""
    player = _locked(player_id)
    now = game_clock.now()
    _catch_up(player, now)
    rules.apply_health_change(player, D(delta), now, get_balance())
    player.save()
    return ActionResult(True, "OK", {
        "health": player.health, "health_critical": player.health_critical,
        "hospitalized": player.is_hospitalized(now), "source": source,
    })


@transaction.atomic
def apply_temporary_effect(player_id: int, category: str, source: str, amount, duration_seconds: int) -> ActionResult:
    """Buff/debuff temporário de QoL de qualquer sistema (serviços, condições). Substitui o da mesma categoria."""
    if duration_seconds <= 0:
        return _refuse("INVALID_DURATION")
    player = _locked(player_id)
    now = game_clock.now()
    _catch_up(player, now)
    player.save()
    _apply_effect(player, category, EffectSpec(source, D(amount), duration_seconds), now)
    return ActionResult(True, "OK", {"category": category, "expires_at": now + duration_seconds})
