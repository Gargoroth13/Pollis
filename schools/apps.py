from django.apps import AppConfig


class SchoolsConfig(AppConfig):
    name = "schools"

    def ready(self):
        from . import quality, registration, services, staff, university

        services.register()          # matrícula inicial no bairro (hook de criação do jogador)
        quality.register()           # ciclo diário de qualidade: retrato dos materiais, decaimento, qualidade do dia
        staff.register()             # salário e bônus do Trabalhar na escola; guardas de contratação
        university.register()        # diplomas, skills do curso e entrega diária
        registration.register()      # trocar de escola no Action Registry
