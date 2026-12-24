from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("rankings/", include("rankings.urls")),
    path("", include("web.urls")),
    path("dev/bots/", include("bots.urls")),
]
