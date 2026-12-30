from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from . import views

app_name = "web"
urlpatterns = [
    path("", views.index, name="index"),
    path("entrar/", LoginView.as_view(template_name="web/login.html", redirect_authenticated_user=True), name="login"),
    path("criar-conta/", views.signup, name="signup"),
    path("sair/", LogoutView.as_view(), name="logout"),
    path("jogo/<slug:slug>/", views.section, name="section"),
    path("jogo/<slug:slug>/agir/<str:form_id>/", views.act, name="act"),
    path("empresa/<int:pk>/", views.company, name="company"), path("produto/<slug:key>/", views.product, name="product"), path("jogador/<int:pk>/", views.player, name="player"),
    path("governo/<slug:level>/<int:territory>/", views.government, name="government"), path("contrato/<int:pk>/", views.contract, name="contract"),
    path("mensagens/<int:pk>/", views.conversation, name="conversation"),
    path("avisos/", views.notices, name="notices"),
    path("acao/<int:pk>/", views.operation, name="operation"),
    path("falencias/", views.bankruptcies, name="bankruptcies"), path("extrato/", views.statement, name="statement"), path("busca/", views.search, name="search"),
]
