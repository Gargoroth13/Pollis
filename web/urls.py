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
]
