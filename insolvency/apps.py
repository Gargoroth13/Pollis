from django.apps import AppConfig


class InsolvencyConfig(AppConfig):
    name = "insolvency"

    def ready(self):
        from . import registration, services

        services.register()          # tick diário (decretar, encerrar leilões, concluir) e verificação de fundador
        registration.register()      # lance no leilão da liquidação, pelo Action Registry
