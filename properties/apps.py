from django.apps import AppConfig


class PropertiesConfig(AppConfig):
    name = "properties"

    def ready(self):
        from . import registration, services, tax

        services.register()          # obra com lote (validação, vínculo, conclusão) e encerramento dos leilões no tick do mundo
        tax.register()               # IPTU, uma vez por período (desligado no jogo até os ensaios)
        registration.register()      # ações no Action Registry
