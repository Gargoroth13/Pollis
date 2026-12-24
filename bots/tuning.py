"""
Botões TÉCNICOS do agente de teste (21 §21.31, §21.59): horizonte do aprendizado, ritmo e as heurísticas auxiliares. Não são regras do jogo e não dão informação nem ação nova ao Bot.
Um ensaio troca valores com `override({...})` (comando: `--agent`), e o relatório registra os que valeram.

  discount        quanto pesa o futuro. Um Bot decide a cada ~20-30 min de jogo e a fome leva cerca de um dia para hospitalizar: com 0,90 essa consequência (50+ decisões adiante) valia 0,5%
                  do reward e era invisível; com 0,98 vale mais de um terço
  learning_rate   passo do treino
  hunger          heurística auxiliar: com Nutrição baixa, comer (ou comprar comida, se não tem) parte de uma nota maior. É só o ponto de partida: o aprendizado soma por cima
  survival        peso da sobrevivência somado ao de TODA personalidade. Com 0, o reward ensinava o especialista a estudar até ser hospitalizado: cada Estudar valia mais do que a fome custava
  business        heurística auxiliar: o Dono que vê mercadoria parada pensa em anunciar; o que vê a equipe sem insumo (ou a loja vazia) pensa em comprar. Sem ela, os primeiros dias de tentativa e
                  erro de cada Dono deixavam a cadeia de alimentos parada, com insumo, dinheiro e funcionários disponíveis
"""
from __future__ import annotations

import contextlib
from typing import Any, Dict, Iterator, Mapping

DEFAULTS: Dict[str, float] = {"discount": 0.98, "learning_rate": 0.4, "hunger": 1.0, "survival": 1.5, "business": 0.6}
_values: Dict[str, float] = dict(DEFAULTS)
HUNGRY_BELOW = 40.0


def get(name: str) -> float:
    return _values[name]


def active() -> Dict[str, float]:
    return dict(_values)


@contextlib.contextmanager
def override(values: Mapping[str, Any]) -> Iterator[None]:
    unknown = sorted(set(values) - set(DEFAULTS))
    if unknown:
        raise ValueError(f"botões desconhecidos: {unknown}")
    before = dict(_values)
    _values.update({k: float(v) for k, v in values.items()})
    try:
        yield
    finally:
        _values.clear()
        _values.update(before)


def instinct(observation: Mapping[str, Any], action: str) -> float:
    """Heurísticas auxiliares, pela observação do próprio Bot. Fome: 0 bem alimentado; cresce até `hunger` com a Nutrição em zero. Negócio: `business` enquanto houver o que anunciar ou repor."""
    if action == "create_offer":
        return get("business") * bool(observation.get("companies_to_sell"))
    if action not in ("consume", "buy_offer"):
        return 0.0
    return max(_hunger(observation, action), get("business") * (action == "buy_offer" and bool(observation.get("companies_to_supply"))))


def _hunger(observation: Mapping[str, Any], action: str) -> float:
    lack = 1.0 - float(observation.get("nutrition") or 0) / HUNGRY_BELOW
    has_food = int(observation.get("food_units") or 0) > 0
    return get("hunger") * lack if lack > 0 and has_food == (action == "consume") else 0.0
