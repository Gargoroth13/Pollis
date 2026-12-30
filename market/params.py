"""Parâmetros `[PROV]` do Mercado (regra do GD de 2026-10-14, Q3): valores de partida, em tabela auditável."""
from __future__ import annotations

from decimal import Decimal
from typing import Dict, List, Tuple

from companies.params import ProvisionalRow

WINDOW_24H = 86_400
REFERENCE_MIN_SALES = 5        # vendas entre partes não relacionadas nas últimas 24 h para o preço de mercado valer como avaliação (D-12)
REFERENCE_MIN_BUYERS = 3       # compradores distintos nessas vendas


# --- preço dinâmico (P-03) e margens de lei (2.5), GD 2026-12-27 [PROV]; fórmula em `pricing.py` ---
WINDOW_DAYS = 7
MIN_UNITS, FULL_UNITS = 5, 50                    # abaixo do mínimo as vendas não mexem na referência; no cheio, o volume vale 100%
FULL_BUYERS = 3
SINGLE_SELLER_WEIGHT = Decimal("0.5")            # um só vendedor (monopólio) convence pela metade
PAIR_WEIGHT_CAP = Decimal("0.25")
COVER_DAYS = 3                                   # dias de venda que o estoque deveria cobrir
ORDER_MIN_AGE = 86_400                           # ordem de compra precisa ficar um dia aberta, com o dinheiro reservado, para contar
PRESSURE_STRENGTH = Decimal("0.05")
MAX_DAILY_MOVE = Decimal("0.05")
REVERSION_RATE = Decimal("0.02")
REFERENCE_FLOOR, REFERENCE_CEILING = Decimal("0.25"), Decimal(4)      # × preço-base

# Margens padrão (% abaixo, % acima da referência) por categoria. O alimento sobe menos, porque é necessidade; o durável tem mais folga.
PRICE_MARGINS: Dict[str, Tuple[Decimal, Decimal]] = {"food": (Decimal(50), Decimal(80)), "material": (Decimal(50), Decimal(100)), "equipment": (Decimal(50), Decimal(100)),
                                                     "durable": (Decimal(50), Decimal(150)), "military": (Decimal(50), Decimal(100))}
# Limites constitucionais: a lei não passa deles, e por isso não consegue acabar com os limites de preço no primeiro Bot Test (nem apertar a ponto de ninguém negociar).
LOWER_MARGIN_RANGE, UPPER_MARGIN_RANGE = (Decimal(10), Decimal(90)), (Decimal(10), Decimal(300))
CEILING_MIN_SHARE = Decimal("0.25")              # o teto de preço de um produto (11 §11.1.1) não desce abaixo disto do preço-base


# Regras por categoria (mandato do GD de 2026-12-30, seção 9). Vazio = a categoria segue os números gerais acima, que são os que valem hoje para todas. As margens mínima e máxima já são por categoria
# (`PRICE_MARGINS`), e quem as muda é a lei. Nenhum valor aqui pode sair da faixa constitucional da referência.
RULES = {"reference_floor": "REFERENCE_FLOOR", "reference_ceiling": "REFERENCE_CEILING", "max_daily_move": "MAX_DAILY_MOVE", "window_days": "WINDOW_DAYS", "pressure_strength": "PRESSURE_STRENGTH"}
CATEGORY_RULES: Dict[str, Dict[str, object]] = {k: {} for k in ("food", "material", "equipment", "durable", "military")}


def rule(category: str, name: str):
    """O número que vale para uma categoria: o dela, ou o geral."""
    own = CATEGORY_RULES.get(category, {}).get(name)
    return globals()[RULES[name]] if own is None else own


def rule_problem(category: str, name: str, value) -> str:
    """Vazio se o valor serve. Regra única para o jogo e para os ensaios."""
    if category not in CATEGORY_RULES or name not in RULES:
        return f"categoria ou regra desconhecida: {category}.{name}"
    ok = {"reference_floor": lambda v: Decimal("0.25") <= v <= 1, "reference_ceiling": lambda v: 1 <= v <= 4, "max_daily_move": lambda v: 0 < v <= Decimal("0.5"), "window_days": lambda v: 1 <= v <= 60 and v == int(v),
          "pressure_strength": lambda v: 0 <= v <= 1}[name]
    return "" if ok(Decimal(str(value))) else f"fora da faixa: {category}.{name} = {value}"


def provisional_table() -> List[ProvisionalRow]:
    return [ProvisionalRow("market", "reference_min_sales", str(REFERENCE_MIN_SALES), "vendas mínimas para o preço de mercado valer como avaliação", "D-12, GD 2026-12-24 [PROV]"),
            ProvisionalRow("market", "reference_min_buyers", str(REFERENCE_MIN_BUYERS), "compradores distintos mínimos", "D-12, GD 2026-12-24 [PROV]"),
            *(ProvisionalRow("market", f"pricing.{k}", str(v), note, "P-03, GD 2026-12-27 [PROV]") for k, v, note in (
                ("window_days", WINDOW_DAYS, "vendas que formam a referência"), ("min_units", MIN_UNITS, "volume abaixo do qual a referência não se move"), ("full_units", FULL_UNITS, "volume de confiança plena"),
                ("full_buyers", FULL_BUYERS, "compradores distintos para confiança plena"), ("single_seller_weight", SINGLE_SELLER_WEIGHT, "confiança com um só vendedor"),
                ("pair_weight_cap", PAIR_WEIGHT_CAP, "peso máximo de um par comprador-vendedor"), ("cover_days", COVER_DAYS, "dias de venda que o estoque deveria cobrir"),
                ("order_min_age", ORDER_MIN_AGE, "idade mínima da ordem de compra para contar"), ("pressure_strength", PRESSURE_STRENGTH, "efeito diário máximo da pressão"),
                ("max_daily_move", MAX_DAILY_MOVE, "variação diária máxima da referência"), ("reversion_rate", REVERSION_RATE, "volta diária ao preço-base sem mercado"),
                ("reference_corridor", f"{REFERENCE_FLOOR}..{REFERENCE_CEILING}", "faixa da referência, × preço-base"), ("ceiling_min_share", CEILING_MIN_SHARE, "menor teto de preço que uma lei pode fixar, × preço-base"),
                ("margin_ranges", f"{LOWER_MARGIN_RANGE};{UPPER_MARGIN_RANGE}", "faixas constitucionais das margens"))),
            *(ProvisionalRow("market", f"category_rule.{k}.{n}", str(v), "regra própria da categoria", "seção 9, GD 2026-12-30 [PROV]") for k, rules in CATEGORY_RULES.items() for n, v in sorted(rules.items())),
            *(ProvisionalRow("market", f"price_margins.{k}", f"-{a}%/+{b}%", "margem padrão da categoria; alterável por lei", "2.5, GD 2026-12-27 [PROV]") for k, (a, b) in PRICE_MARGINS.items())]
