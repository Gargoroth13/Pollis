"""
Ações do Mercado no Action Registry (P1.05b; 21 §20).

  create_offer  Anunciar estoque da empresa  alvo = {"company": id, "product": chave, "quantity": n, "unit_price_cents": n}
  cancel_offer  Retirar o anúncio             alvo = {"offer": id}
  create_order  Publicar ordem de compra      alvo = {"buyer": {"kind", "id"}, "product": chave, "quantity": n, "unit_price_cents": n}   (reserva o dinheiro)
  cancel_order  Cancelar a ordem              alvo = {"order": id}
  fill_order    Atender a ordem               alvo = {"order": id, "company": id, "quantity": n}
  buy_offer     Comprar                       alvo = {"offer": id, "quantity": n, "buyer": {"kind", "id"}}   (Varejo → jogador; demais → empresa do comprador)
"""
from __future__ import annotations

from players.registry import TARGET_PARAMS, ActionDescriptor, TargetSpec, register_action

from . import offers, orders


def register() -> None:
    for action_id, name, refusal, execute, codes, cost, effect in (
            ("create_offer", "Anunciar produto da empresa", offers.create_refusal, offers.create_offer,
             ("INVALID_PARAMS", "INVALID_QUANTITY", "INVALID_PRICE", "PRICE_OUTSIDE_LIMITS", "NOT_OWNER", "UNKNOWN_PRODUCT", "PRODUCT_NOT_SOLD_HERE", "INSUFFICIENT_STOCK"), (), "offer_opened"),
            ("cancel_offer", "Retirar anúncio", offers.cancel_refusal, offers.cancel_offer, ("INVALID_PARAMS", "OFFER_NOT_OPEN", "NOT_OWNER"), (), "offer_cancelled"),
            ("buy_offer", "Comprar no mercado", offers.buy_refusal, offers.buy_offer,
             ("INVALID_PARAMS", "INVALID_PARTY", "OFFER_NOT_OPEN", "QUANTITY_NOT_AVAILABLE", "RETAIL_SELLS_TO_PLAYERS", "BUYER_MUST_BE_OWN_COMPANY", "SAME_PARTY",
              "SALES_CAPACITY_EXCEEDED", "STOCK_FULL", "INSUFFICIENT_FUNDS"), ("money",), "goods_bought"),
            ("create_order", "Publicar ordem de compra", orders.create_refusal, orders.create_order,
             ("INVALID_PARAMS", "INVALID_PARTY", "INVALID_QUANTITY", "INVALID_PRICE", "PRICE_OUTSIDE_LIMITS", "UNKNOWN_PRODUCT", "PRODUCT_NOT_SOLD_HERE", "BUYER_MUST_BE_OWN_COMPANY", "COMPANY_IN_DEFAULT", "INSUFFICIENT_FUNDS"),
             ("reserved_money",), "order_opened"),
            ("cancel_order", "Cancelar ordem de compra", orders.cancel_refusal, orders.cancel_order, ("INVALID_PARAMS", "ORDER_NOT_OPEN", "NOT_OWNER"), (), "order_cancelled"),
            ("fill_order", "Atender ordem de compra", orders.fill_refusal, orders.fill_order,
             ("INVALID_PARAMS", "ORDER_NOT_OPEN", "NOT_OWNER", "QUANTITY_NOT_AVAILABLE", "SAME_PARTY", "SELLER_NOT_ELIGIBLE", "SALES_CAPACITY_EXCEEDED", "STOCK_FULL", "INSUFFICIENT_STOCK"),
             (), "goods_sold")):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=codes, cost=cost, target=TargetSpec(TARGET_PARAMS, required=True), effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: None if target is None else fn(player.pk, target, now),
                        execute=execute, preview=lambda player, now, bal, target: {})
