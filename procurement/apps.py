from django.apps import AppConfig


class ProcurementConfig(AppConfig):
    name = "procurement"

    def ready(self):
        from . import registration, services

        services.register()          # o tipo de contrato `government` no motor de Contratos
        registration.register()      # levar material do estoque público a uma escola
