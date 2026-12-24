from django.apps import AppConfig


class MilitaryConfig(AppConfig):
    name = "military"

    def ready(self):
        from . import registration, services

        services.register()          # soldo diário, incompatibilidades com emprego, empresa e cargo político
        registration.register()
