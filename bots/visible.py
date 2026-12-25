"""
O que o jogador VÊ num anúncio e que o alvo da ação não diz: a oferta 731 é de Pão. Sem isto o modelo não teria como aprender a comprar comida, porque o alvo de `buy_offer` só traz o número da
oferta. Só o produto, que é público no Mercado; nunca quem vende.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping

from market.models import Offer, PurchaseOrder

_SOURCES = {"offer": Offer, "order": PurchaseOrder}
_products: Dict[tuple, str] = {}                 # (tipo, id) → produto; o produto de um anúncio nunca muda


def forget() -> None:                            # para testes: outro banco, outros ids
    _products.clear()


def _load(kind: str, ids: Iterable[int]) -> None:
    missing = [i for i in set(ids) if (kind, i) not in _products]
    for pk, key in _SOURCES[kind].objects.filter(pk__in=missing).values_list("pk", "product__key") if missing else ():
        _products[(kind, pk)] = key


def prefetch(targets: Iterable[Any]) -> None:
    rows = [t for t in targets if isinstance(t, Mapping)]
    for kind in _SOURCES:
        _load(kind, [t[kind] for t in rows if isinstance(t.get(kind), int)])


def enrich(target: Any) -> Any:
    """O alvo com o produto do anúncio (só para as características do modelo; a ação recebe o alvo original)."""
    if not isinstance(target, Mapping):
        return target
    for kind in _SOURCES:
        if isinstance(target.get(kind), int):
            _load(kind, [target[kind]])
            return {**target, "good": _products.get((kind, target[kind]), "?")}
    return target
