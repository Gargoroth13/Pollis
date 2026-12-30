"""Página do Mercado: lê os filtros do endereço (GET) e devolve o que o template mostra. A pesquisa em si é `market.search`, a mesma dos Bots."""
from __future__ import annotations

from typing import Any, Dict
from urllib.parse import urlencode

from catalog.models import Product
from geography.models import City, Neighborhood, State
from market import orders, search

from .fields import BadInput, Field, _me_or_companies, _read, dump, my_companies, reais

SORT_LABELS = {"price": "Menor preço", "-price": "Maior preço", "-quantity": "Maior quantidade", "quantity": "Menor quantidade", "newest": "Mais recentes", "oldest": "Mais antigas"}
_MONEY = {"min_price": "Preço mínimo", "max_price": "Preço máximo"}
_WHOLE = {"min_quantity": "Quantidade mínima", "state": "Estado", "city": "Cidade", "neighborhood": "Bairro", "page": "Página"}


def view(player_id: int, params) -> Dict[str, Any]:
    has_company = bool(my_companies(player_id))
    raw = {k: params.get(k, "").strip() for k in ("text", "category", "subcategory", "purpose", "product", "audience", "min_price", "max_price", "min_quantity", "state", "city", "neighborhood",
                                                  "sort", "page", "status")}
    if not raw["audience"]:
        raw["audience"] = "player"
    kwargs: Dict[str, Any] = {k: raw[k] for k in ("category", "subcategory", "purpose", "product", "audience", "sort") if raw[k]}
    kwargs["text"] = raw["text"][:100]
    raw["status"] = raw["status"] if raw["status"] in ("now", "all") else "now"
    kwargs["sells_now"] = raw["status"] == "now"
    error, result = "", {"total": 0, "pages": 0, "page": 1, "offers": []}
    try:
        kwargs.update({k: _read(Field(k, label, "money"), raw[k]) for k, label in _MONEY.items() if raw[k]})
        kwargs.update({k: _read(Field(k, label), raw[k]) for k, label in _WHOLE.items() if raw[k]})
        result = search.search(search.Query(**kwargs))
    except BadInput as e:
        error = str(e)
    except search.SearchError as e:
        error = f"Filtro inválido: {e.detail.get('filter') or e.code.replace('_', ' ').lower()}."
    keep = {k: v for k, v in raw.items() if v and k != "page"}
    page = result["page"]

    def link(n: int) -> str:
        return "?" + urlencode({**keep, "page": n})

    choices = [("audience", "Quem compra", [("player", "Eu (Varejo)"), ("company", "Minha empresa (atacado)")], False),
               ("purpose", "Finalidade", list(search.PURPOSES.items()), True), ("category", "Categoria", list(search.CATEGORIES.items()), True),
               ("subcategory", "Subcategoria", list(search.SUBCATEGORIES.items()), True),
               ("product", "Produto", list(Product.objects.order_by("name").values_list("key", "name")), True),
               ("state", "Estado", [(str(pk), n) for pk, n in State.objects.order_by("name").values_list("pk", "name")], True),
               ("city", "Cidade", [(str(pk), n) for pk, n in City.objects.order_by("name").values_list("pk", "name")], True),
               ("neighborhood", "Bairro", [(str(pk), f"{c} · {n}") for pk, n, c in Neighborhood.objects.order_by("city__name", "name").values_list("pk", "name", "city__name")], True),
               ("status", "Situação", [("now", "Vendem agora"), ("all", "Todas")], False),
               ("sort", "Ordem", list(SORT_LABELS.items()), False)]
    return {"error": error, "raw": raw, "total": result["total"], "page": page, "pages": result["pages"],
            "previous": link(page - 1) if page > 1 else "", "next": link(page + 1) if page < result["pages"] else "",
            "selects": [{"name": n, "label": label, "any": optional, "options": [(v, t, v == (raw[n] or ("price" if n == "sort" else ""))) for v, t in opts]} for n, label, opts, optional in choices],
            "offers": [{**o, "price": reais(o["unit_price_cents"]), "net_price": reais(o["net_unit_price_cents"]) if o["net_unit_price_cents"] != o["unit_price_cents"] else ""} for o in result["offers"]], "has_company": has_company,
            "orders": [{**o, "price": reais(o["unit_price_cents"]), "who": "Empresa" if o["buyer_kind"] == "company" else "Jogador"} for o in orders.listing(limit=50)],
            "buyers": [(dump(v), label) for v, label in _me_or_companies(player_id)
                       if (v["kind"] == "company") == (raw["audience"] == "company")]}
