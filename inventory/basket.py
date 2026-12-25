"""
Cesta alimentar inicial (D-20, decisão do GD de 2026-12-24; `design/04`, complemento): todo novo jogador recebe, UMA vez, três dias de alimentação básica.

A cesta é um saldo pessoal SEPARADO do inventário. É isso que a torna intransferível e incomercializável sem uma trava em cada sistema: Correio, Mercado, aporte e
produção só enxergam `InventoryItem` e `StockItem`, e a cesta não está em nenhum dos dois. O consumo é o mesmo do inventário (manual e automático); quando o produto é
o da cesta, ela é gasta primeiro.

Quantidade: calculada das regras nutricionais em vigor, nunca digitada: `teto(3 dias × queda diária de Nutrição ÷ Nutrição do alimento)`.
"""
from __future__ import annotations

from decimal import ROUND_CEILING, Decimal
from typing import List, Optional

from catalog import services as catalog
from core.prepared import first, prepared
from core import clock as game_clock
from core.breakdown import Calc, Explained
from core.timeline import SECONDS_PER_TEN_MINUTES
from players.balance import get_balance
from players.models import Player

from . import params
from .models import BasketMovement, FoodBasket, InventoryItem


def daily_nutrition_need() -> Explained:
    """Nutrição que um jogador perde por dia de jogo: é o que um dia de alimentação básica precisa repor."""
    return Calc("decay_per_cycle", get_balance().nutrition_decay_per_cycle).mul("cycles_per_day", 86_400 // SECONDS_PER_TEN_MINUTES).result()


def units_for(product_key: str, days: int) -> Optional[Explained]:
    """Unidades do alimento que cobrem `days` dias; None se o catálogo não dá a Nutrição dele."""
    food = catalog.food_of(product_key)
    if food is None or not food.nutrition_amount:
        return None
    need = daily_nutrition_need()
    calc = Calc("daily_need", need.value, detail=need).mul("days", days).mul("units_per_nutrition_point", 1 / food.nutrition_amount)
    whole = calc.value.quantize(Decimal("0.000001")).to_integral_value(rounding=ROUND_CEILING)
    return calc.add("round_up_to_whole_unit", whole - calc.value).result()


def grant(player: Player, now: int) -> Optional[FoodBasket]:
    """Hook de criação do jogador. A unicidade é do banco (um para um com o jogador): repetir não concede de novo."""
    if FoodBasket.objects.filter(player=player).exists():
        return None
    product = catalog.get_product(params.BASKET_PRODUCT)
    size = units_for(params.BASKET_PRODUCT, params.BASKET_DAYS) if product is not None else None
    if size is None:
        return None                                               # catálogo não carregado: nada a conceder (a auditoria do cenário cobra)
    units = int(size.value)
    basket = FoodBasket.objects.create(player=player, product=product, granted=units, remaining=units, granted_at=now)
    BasketMovement.objects.create(basket=basket, delta=units, remaining_after=units, key=f"basket:{player.pk}:grant", at=now, explained=size.to_dict())
    return basket


def remaining(player_id: int, product_key: Optional[str] = None) -> int:
    row = first(_basket(player_id))
    return row[0] if row is not None and product_key in (None, row[1]) else 0


@prepared
def _basket(player_id):
    return FoodBasket.objects.filter(player_id=player_id).order_by("pk").values_list("remaining", "product__key")[:1]


def food_in(player_id: int) -> Optional[str]:
    return FoodBasket.objects.filter(player_id=player_id, remaining__gt=0).values_list("product__key", flat=True).first()


def edible_keys(player_id: int) -> List[str]:
    """Alimentos que o jogador pode comer agora: do inventário e da cesta."""
    keys = list(InventoryItem.objects.filter(player_id=player_id, quantity__gt=0, product__is_consumable=True).values_list("product__key", flat=True))
    extra = food_in(player_id)
    return keys if extra is None or extra in keys else keys + [extra]


def take_one(player_id: int, product_key: str, now: int, *, automatic: bool, explained: dict) -> bool:
    """Gasta uma unidade, com o jogador já travado. False se a cesta não tem este alimento."""
    basket = FoodBasket.objects.select_for_update().filter(player_id=player_id, product__key=product_key, remaining__gt=0).first()
    if basket is None:
        return False
    basket.remaining -= 1
    basket.save(update_fields=["remaining"])
    BasketMovement.objects.create(basket=basket, delta=-1, remaining_after=basket.remaining, key=f"basket:{player_id}:{basket.granted - basket.remaining}", at=now, automatic=automatic,
                                  explained=explained)
    return True


def view(player_id: int) -> Optional[dict]:
    b = FoodBasket.objects.select_related("product").filter(player_id=player_id).first()
    return None if b is None else {"product": b.product.key, "name": b.product.name, "granted": b.granted, "remaining": b.remaining, "granted_at": b.granted_at}


def register() -> None:
    from players import hooks
    hooks.register_player_created_hook("inventory.food_basket", lambda player, now: grant(player, game_clock.now() if now is None else now))
