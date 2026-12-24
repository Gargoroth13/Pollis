from django.apps import AppConfig


class MarketConfig(AppConfig):
    name = "market"

    def ready(self):
        from . import rollup

        rollup.register()               # fecha o dia no tick diário do mundo (17 §17.10, §17.19)
        from . import offers, registration

        offers.register()               # reserva de estoque, oferta disponível (17 §17.5) e liberação na falência
        registration.register()         # anunciar, retirar e comprar
