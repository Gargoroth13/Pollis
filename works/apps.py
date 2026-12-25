from django.apps import AppConfig


class WorksConfig(AppConfig):
    name = "works"

    def ready(self):
        from . import registration, services

        services.register()          # quem pode construir em lote público e o que acontece quando a obra termina
        registration.register()      # abrir, cancelar e assumir obra pública
