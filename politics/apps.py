from django.apps import AppConfig


class PoliticsConfig(AppConfig):
    name = "politics"

    def ready(self):
        from . import registration, services

        services.register()          # calendário eleitoral, salários e quem ocupa cada cargo (orçamento e legislativo)
        registration.register()      # candidatar-se, votar, indicar substituto, renunciar
