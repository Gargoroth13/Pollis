from django.apps import AppConfig


class LegislationConfig(AppConfig):
    name = "legislation"

    def ready(self):
        from . import campaigns, parametric, process, registration

        registration.register()      # ações no Action Registry
        parametric.register()        # catálogo de leis do Bot Test (design/11)
        campaigns.register()         # pautas temporárias (11 §11.6; desligadas no jogo até os ensaios)
        process.register_tick()      # avanço do calendário legislativo (design/07 §07.6, §07.16)
