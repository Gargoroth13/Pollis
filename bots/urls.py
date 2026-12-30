from django.urls import path

from . import views

app_name = "bots"
urlpatterns = [
    path("", views.index, name="index"),
    path("run/<int:run_id>/", views.overview, name="overview"),
    path("run/<int:run_id>/archetypes/", views.archetypes, name="archetypes"),
    path("run/<int:run_id>/economia/", views.economy, name="economy"),
    path("ensaios/", views.rehearsals, name="rehearsals"),
    path("integridade/", views.integrity, name="integrity"),
    path("run/<int:run_id>/bots/", views.bots, name="bots"),
    path("bot/<int:bot_id>/", views.bot, name="bot"),
    path("bot/<int:bot_id>/freeze/", views.freeze, name="freeze"),
    path("decision/<int:decision_id>/", views.decision, name="decision"),
]
