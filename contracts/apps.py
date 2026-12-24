from django.apps import AppConfig


class ContractsConfig(AppConfig):
    name = "contracts"

    def ready(self):
        from . import commitments, registration, services

        services.register()          # handlers dos tipos e execução diária no tick do mundo
        commitments.register()       # o que a empresa ainda tem a pagar, para o lucro distribuível
        registration.register()      # ações no Action Registry
