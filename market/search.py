"""
Pesquisa do Mercado (D-02, decisão do GD de 2026-12-24): nome, categoria, subcategoria, produto, finalidade, preço, quantidade, localização, ordenação e paginação.

Regra central: TODO filtro acontece no banco, antes da ordenação e de qualquer limite. Uma oferta de pão aparece mesmo com milhares de ofertas de outra coisa.
É a MESMA função para o jogador humano e para o Bot. A classificação vem do catálogo (22) e não cria propriedade econômica nova:

  categoria     `Product.category` (alimento, material, equipamento, durável, militar)
  subcategoria  `Product.sector` (agropecuária, mineração, alimentícia, bens de consumo...)
  finalidade    DERIVADA do que o catálogo já declara: ver `PURPOSES`
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, replace
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from django.db.models import F, Q, QuerySet

from catalog import services as catalog
from catalog.constants import Category, Channel, Sector
from catalog.models import Product
from companies import retail
from companies.constants import CompanyStatus, CompanyType

from . import subsidy
from .constants import OfferStatus
from .models import Offer

PAGE_SIZE, MAX_PAGE_SIZE = 20, 100
RAW_SECTORS = frozenset({Sector.AGRO.value, Sector.EXTRACTIVE.value, Sector.MINING.value})
CONSTRUCTION_PRODUCT = "construction_materials"

PURPOSES: Dict[str, str] = {
    "food": "Alimentos", "consumer_goods": "Bens de consumo", "raw_material": "Matérias-primas", "industrial_input": "Insumos industriais",
    "construction": "Materiais de construção", "equipment": "Equipamentos",
}
CATEGORIES: Dict[str, str] = {Category.FOOD.value: "Alimento", Category.MATERIAL.value: "Material", Category.EQUIPMENT.value: "Equipamento", Category.DURABLE.value: "Durável",
                              Category.MILITARY.value: "Militar"}
SUBCATEGORIES: Dict[str, str] = {
    Sector.AGRO.value: "Agropecuária", Sector.EXTRACTIVE.value: "Extrativismo", Sector.MINING.value: "Mineração", Sector.INDUSTRIAL_PRODUCTION.value: "Indústria de produção",
    Sector.INDUSTRIAL_FOOD.value: "Indústria alimentícia", Sector.INDUSTRIAL_CONSUMER.value: "Indústria de bens de consumo", Sector.INDUSTRIAL_TECHNOLOGY.value: "Indústria tecnológica",
    Sector.MILITIA.value: "Milícia", Sector.MILITARY_PROCUREMENT.value: "Fornecimento militar",
}
SORTS: Dict[str, Tuple[str, ...]] = {
    "price": ("unit_price_cents", "pk"), "-price": ("-unit_price_cents", "pk"), "quantity": ("remaining", "pk"), "-quantity": ("-remaining", "pk"),
    "oldest": ("created_at", "pk"), "newest": ("-created_at", "-pk"),
}
AUDIENCES = ("player", "company")                     # Varejo vende a jogadores; os demais tipos, a empresas


class SearchError(ValueError):
    def __init__(self, code: str, **detail):
        super().__init__(code)
        self.code, self.detail = code, detail


@dataclass(frozen=True)
class Query:
    text: str = ""
    category: Optional[str] = None
    subcategory: Optional[str] = None
    product: Optional[str] = None
    products: Optional[FrozenSet[str]] = None          # vários produtos (os insumos de uma receita)
    purpose: Optional[str] = None
    audience: Optional[str] = None
    min_price: Optional[int] = None
    max_price: Optional[int] = None
    min_quantity: Optional[int] = None
    state: Optional[int] = None
    city: Optional[int] = None
    neighborhood: Optional[int] = None
    wallet: Optional[int] = None                       # dinheiro de um JOGADOR: fica o que ele consegue pagar JÁ com o subsídio (`max_price` compara o preço anunciado)
    exclude_companies: Tuple[int, ...] = ()
    sells_now: bool = False                            # só ofertas que alguém consegue comprar agora: a loja sem capacidade de venda hoje (02 §11.2) tem o produto e não vende
    sort: str = "price"
    page: int = 1
    page_size: int = PAGE_SIZE

    def validate(self) -> "Query":
        for name, value, allowed in (("category", self.category, CATEGORIES), ("subcategory", self.subcategory, SUBCATEGORIES), ("purpose", self.purpose, PURPOSES),
                                     ("audience", self.audience, AUDIENCES), ("sort", self.sort, SORTS)):
            if value is not None and value not in allowed:
                raise SearchError("INVALID_FILTER", filter=name, value=str(value)[:40], allowed=sorted(allowed))
        for name in ("min_price", "max_price", "min_quantity", "wallet", "state", "city", "neighborhood"):
            value = getattr(self, name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < 2 ** 63):
                raise SearchError("INVALID_FILTER", filter=name, value=str(value)[:40])
        if self.product is not None and catalog.get_product(self.product) is None:
            raise SearchError("UNKNOWN_PRODUCT", product=str(self.product)[:64])
        if not isinstance(self.page, int) or self.page < 1 or not isinstance(self.page_size, int) or not 1 <= self.page_size <= MAX_PAGE_SIZE:
            raise SearchError("INVALID_PAGE", max_page_size=MAX_PAGE_SIZE)
        if not isinstance(self.sells_now, bool):
            raise SearchError("INVALID_FILTER", filter="sells_now")
        return self


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)).strip()


def _products(q: Query) -> Optional[QuerySet]:
    """Produtos do catálogo que atendem aos filtros de PRODUTO; None = nenhum filtro desse tipo."""
    rows, used = Product.objects.all(), False
    if q.product is not None:
        rows, used = rows.filter(key=q.product), True
    if q.products is not None:
        rows, used = rows.filter(key__in=q.products), True
    if q.category is not None:
        rows, used = rows.filter(category=q.category), True
    if q.subcategory is not None:
        rows, used = rows.filter(sector=q.subcategory), True
    if q.purpose is not None:
        rows, used = _purpose(rows, q.purpose), True
    words = _plain(q.text or "").split()
    if words:                                        # sem acento e sem ordem: "pao", "Pão", "carne sol"; o catálogo tem dezenas de produtos, não milhares
        rows, used = rows.filter(pk__in=[pk for pk, name in Product.objects.values_list("pk", "name") if all(w in _plain(name) for w in words)]), True
    return rows if used else None


def _purpose(rows: QuerySet, purpose: str) -> QuerySet:
    if purpose == "food":
        return rows.filter(is_consumable=True, is_military=False)
    if purpose == "raw_material":
        return rows.filter(sector__in=RAW_SECTORS)
    if purpose == "industrial_input":
        return rows.filter(used_in__isnull=False).distinct()
    if purpose == "equipment":
        return rows.filter(category=Category.EQUIPMENT.value)
    if purpose == "construction":                    # o produto de construção do catálogo e o que entra na receita dele
        recipe = catalog.recipe_of(CONSTRUCTION_PRODUCT)
        return rows.filter(key__in=[CONSTRUCTION_PRODUCT, *(i.key for i in recipe.inputs)])
    sold = [pk for pk, channels in Product.objects.filter(is_consumable=False).values_list("pk", "commercial_channels") if Channel.RETAIL_SALE.value in channels]
    return rows.filter(pk__in=sold)


def matching(q: Query) -> QuerySet:
    """Todas as ofertas abertas que atendem à pesquisa, ordenadas; sem limite."""
    q.validate()
    rows = Offer.objects.filter(status=OfferStatus.OPEN.value, company__status=CompanyStatus.OPERATING.value)
    products = _products(q)
    if products is not None:
        rows = rows.filter(product__in=products)
    if q.audience is not None:
        rows = rows.filter(company__type=CompanyType.RETAIL.value) if q.audience == "player" else rows.exclude(company__type=CompanyType.RETAIL.value)
    if q.min_price is not None:
        rows = rows.filter(unit_price_cents__gte=q.min_price)
    if q.max_price is not None:
        rows = rows.filter(unit_price_cents__lte=q.max_price)
    if q.wallet is not None:
        within = Q(pk__in=[])
        for product in Product.objects.filter(pk__in=rows.order_by().values("product").distinct()):
            within |= Q(product=product, unit_price_cents__lte=subsidy.announced_limit(product, q.wallet))
        rows = rows.filter(within)
    if q.min_quantity is not None:
        rows = rows.filter(remaining__gte=q.min_quantity)
    for name, path in (("neighborhood", "neighborhood"), ("city", "neighborhood__city"), ("state", "neighborhood__city__state")):
        if getattr(q, name) is not None:
            rows = rows.filter(**{f"company__location__lot__{path}": getattr(q, name)})
    if q.exclude_companies:
        rows = rows.exclude(company__in=q.exclude_companies)
    if q.sells_now:
        rows = rows.exclude(Q(company__type=CompanyType.RETAIL.value) & ~Q(company__in=list(retail.selling_now())))
    return rows.order_by(*SORTS[q.sort])


def search(q: Query) -> Dict[str, Any]:
    """Uma página de resultados e o total. Página depois da última vem vazia, com o total certo."""
    rows = matching(q)
    total, start = rows.count(), (q.page - 1) * q.page_size
    page = rows.select_related("company").annotate(product_key=F("product__key"), product_name=F("product__name"), city_name=F("company__location__lot__neighborhood__city__name"),
                                                   neighborhood_name=F("company__location__lot__neighborhood__name"))[start:start + q.page_size]
    able, net = retail.selling_now(), {}
    for o in page:                                       # o preço que o jogador paga já com o subsídio, só onde ele existe: loja, e produto subsidiado
        product = catalog.get_product(o.product_key)
        net[o.pk] = subsidy.net_unit(product, o.unit_price_cents) if o.company.type == CompanyType.RETAIL.value else o.unit_price_cents
    return {"total": total, "page": q.page, "page_size": q.page_size, "pages": -(-total // q.page_size), "sort": q.sort,
            "offers": [{"offer": o.pk, "company": o.company_id, "company_name": o.company.name, "company_type": o.company.type, "product": o.product_key, "product_name": o.product_name,
                        "unit_price_cents": o.unit_price_cents, "net_unit_price_cents": net[o.pk], "remaining": o.remaining, "created_at": o.created_at, "city": o.city_name, "neighborhood": o.neighborhood_name,
                        "sells_now": min(o.remaining, able.get(o.company_id, 0)) if o.company.type == CompanyType.RETAIL.value else o.remaining} for o in page]}


def cheapest_per_product(q: Query, limit: int = 20) -> List[Dict[str, Any]]:
    """A oferta mais barata de cada produto pesquisado: é como se compara o que comer ou qual fornecedor usar. A comparação cobre todas as ofertas, não uma página."""
    rows = matching(replace(q, wallet=None))
    out = []
    for key in rows.order_by("product__key").values_list("product__key", flat=True).distinct():
        top = q.max_price
        if q.wallet is not None:
            reach = subsidy.announced_limit(catalog.get_product(key), q.wallet)
            top = reach if top is None else min(top, reach)
        out += search(replace(q, text="", category=None, subcategory=None, purpose=None, products=None, product=key, max_price=top, wallet=None, sort="price", page=1, page_size=1))["offers"]
    return sorted(out, key=lambda r: (r["net_unit_price_cents"], r["offer"]))[:limit]


def facets(audience: Optional[str] = None) -> Dict[str, Any]:
    """Opções dos filtros, para a interface: rótulos e quantas ofertas abertas há em cada finalidade."""
    base = Query(audience=audience)
    return {"purposes": [{"key": k, "label": v, "offers": matching(replace(base, purpose=k)).count()} for k, v in PURPOSES.items()],
            "categories": [{"key": k, "label": v} for k, v in CATEGORIES.items()], "subcategories": [{"key": k, "label": v} for k, v in SUBCATEGORIES.items()], "sorts": sorted(SORTS)}
