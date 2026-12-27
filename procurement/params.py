"""Parâmetros das compras públicas. O teto do preço usa a mesma margem limitada das obras (`works.params.MARGIN`, 10 §19 [PROV])."""
from budget.constants import Area, Level
from catalog.definitions import PRODUCTS
from schools.constants import MATERIALS_PRODUCT

# Alimentos que o Município compra para o hospital (mandato de 2026-12-27, 3.3): os do catálogo que nutrem.
HOSPITAL_FOODS = tuple(sorted(p.key for p in PRODUCTS if p.food is not None and p.food.nutrition_amount))

# O que cada nível pode comprar: só o que tem uso definido para ele. O Exército é federal (19 §19.1.1, §19.11 Fluxo B); a escola pública é do Município (09 §4).
BUYS = {
    Level.UNION: {"military_weapons": Area.MILITARY, "military_armor": Area.MILITARY, "military_medical_kits": Area.MILITARY},
    Level.STATE: {},
    Level.MUNICIPALITY: {MATERIALS_PRODUCT: Area.EDUCATION, **{key: Area.HEALTH for key in HOSPITAL_FOODS}},
}
ESSENTIAL_PRODUCTS = frozenset({MATERIALS_PRODUCT, *HOSPITAL_FOODS})          # o que não pode faltar mesmo sem Prefeito (mandato de 2026-12-27, 5.2)
