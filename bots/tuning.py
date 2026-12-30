"""
Botões TÉCNICOS do agente de teste (21 §21.31, §21.59): horizonte do aprendizado, ritmo e as heurísticas auxiliares. Não são regras do jogo e não dão informação nem ação nova ao Bot.
Um ensaio troca valores com `override({...})` (comando: `--agent`), e o relatório registra os que valeram.

  discount        quanto pesa o futuro. Um Bot decide a cada ~20-30 min de jogo e a fome leva cerca de um dia para hospitalizar: com 0,90 essa consequência (50+ decisões adiante) valia 0,5%
                  do reward e era invisível; com 0,98 vale mais de um terço
  learning_rate   passo do treino
  realised        quanto do alvo do treino é o retorno que de fato veio (1) e quanto é a previsão de um passo (0). Medido com as decisões de 12 dias de um ensaio: com 0 e passo 0,4, nenhum
                  modelo novo passou na avaliação; com 1 e passo 0,1, todos passaram e o erro ao prever o dia seguinte caiu de 0,97 para 0,20
  doubt           com quantas experiências de uma ação o modelo confia metade no que aprendeu sobre ela; 0 = confia inteiro desde a primeira
  hunger          heurística auxiliar: com Nutrição baixa, comer (ou comprar comida, se não tem) parte de uma nota maior. É só o ponto de partida: o aprendizado soma por cima
  survival        peso da sobrevivência somado ao de TODA personalidade. Com 0, o reward ensinava o especialista a estudar até ser hospitalizado: cada Estudar valia mais do que a fome custava
  business        heurística auxiliar: o Dono que vê mercadoria parada pensa em anunciar; o que vê a equipe sem insumo (ou a loja vazia) pensa em comprar; o que não tem quem produza ou
                  venda pensa em abrir a vaga e aprovar quem se candidatou. Sem ela, os primeiros dias de tentativa e
                  erro de cada Dono deixavam a cadeia de alimentos parada, com insumo, dinheiro e funcionários disponíveis
  provision       heurística auxiliar: despensa vazia, comprar comida antes de a fome apertar; e dinheiro guardado para alguns dias de comida antes de gastar com o que pode esperar (`RESERVE_DAYS`)
  rescue          heurística auxiliar: empresa própria devendo e dinheiro no bolso, pensar em aportar
  answer          heurística auxiliar: proposta de contrato esperando resposta, pensar em responder; equipe sem insumo e nenhum contrato, pensar em propor um
                  O Prefeito com o hospital sem reserva pensa em comprar comida no Varejo ou em propor um contrato a quem produz (peso de `business`)
  waste           heurística auxiliar: bem alimentado, comer só desperdiça comida
  margin          heurística auxiliar: com 1, o Dono não anuncia abaixo do que a unidade custou a ele (material, salários e imposto). Com 0, só o sorteio e o aprendizado decidem o preço
  purpose         com 1, o Bot só age quando a ação serve para algo (`bots.purpose`): não troca o substituto que já tem, não repete sugestão, não viaja sem motivo, repassa a quem precisa.
                  Com 0, o comportamento até 2026-12-29 (grupo de comparação)
  management      com 1, o Dono administra (`bots.firm`): contrata quando falta gente, oferece o salário que atrai, dispensa quem sobra e acerta o preço pelo estoque. Com 0, vagas e preços
                  sorteados, como até 2026-12-29
  job             heurística auxiliar: quem tem emprego pensa em Trabalhar. O salário de um Trabalhar (R$ 5) é pequeno perto do que o Bot já tem, e o reward mal o distinguia de zero
"""
from __future__ import annotations

import contextlib
from typing import Any, Dict, Iterator, Mapping

DEFAULTS: Dict[str, float] = {"discount": 0.98, "learning_rate": 0.1, "realised": 1.0, "doubt": 200.0, "hunger": 1.0, "survival": 1.5, "business": 0.6, "job": 0.3, "provision": 0.4, "rescue": 0.5, "answer": 0.5, "waste": 0.3, "margin": 1.0, "purpose": 1.0, "management": 1.0}
_values: Dict[str, float] = dict(DEFAULTS)
HUNGRY_BELOW = 60.0
FULL_ABOVE = 80.0                          # comer daqui para cima joga fora parte da refeição (a Nutrição para em 100)
PROVISION_BELOW = 90.0
RESERVE_DAYS = 5
RICH_DAYS = 30
ANSWERS = ("accept_contract", "decline_contract")
OWNER_CUES = {"cancel_order": "orders_to_drop", "take_public_work": "works_to_take", "dismiss_employee": "companies_to_trim", "cancel_offer": "offers_to_drop", "create_offer": "companies_to_sell", "open_position": "companies_to_hire", "approve_application": "companies_to_choose"}      # e buy_offer, junto com a fome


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
    """Heurísticas auxiliares, pela observação do próprio Bot. Fome: 0 bem alimentado; cresce até `hunger` com a Nutrição em zero. Negócio: `business` enquanto a empresa pedir. Emprego: `job` para quem tem um."""
    if action == "work":
        poor = max(0.0, 1.0 - float(observation.get("food_days", RICH_DAYS)) / RICH_DAYS) if get("purpose") else 0.0         # quanto menos comida o dinheiro compra, mais o salário vale
        return get("job") * (1.0 + 2.0 * poor) * bool(observation.get("employed"))
    if action in OWNER_CUES:
        return get("business") * bool(observation.get(OWNER_CUES[action]))
    if action == "fund_company":
        return get("rescue") * bool(observation.get("companies_in_default") and int(observation.get("money_cents") or 0) > 0)
    if action == "cast_vote":
        return get("answer") * bool(get("purpose") and observation.get("laws_to_vote"))
    if action in ANSWERS:
        return get("answer") * bool(observation.get("contracts_waiting")) * (1.0 if action == "accept_contract" else 0.5)
    if action in ("buy_hospital_food", "propose_contract") and observation.get("hospital_short"):
        return get("business")
    if action == "propose_contract":
        return get("answer") * 0.5 * bool(observation.get("companies_to_supply") and not observation.get("contracts_active"))
    if action not in ("consume", "buy_offer"):
        return 0.0
    if action == "consume":
        return _hunger(observation, action) - get("waste") * (float(observation.get("nutrition") or 0) >= FULL_ABOVE)
    empty = not int(observation.get("food_units") or 0) and float(observation.get("nutrition") or 0) < PROVISION_BELOW
    return max(_hunger(observation, action), get("provision") * empty, get("business") * bool(observation.get("companies_to_supply")))


def _hunger(observation: Mapping[str, Any], action: str) -> float:
    lack = 1.0 - float(observation.get("nutrition") or 0) / HUNGRY_BELOW
    has_food = int(observation.get("food_units") or 0) > 0
    return get("hunger") * lack if lack > 0 and has_food == (action == "consume") else 0.0
