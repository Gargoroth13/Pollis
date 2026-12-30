from django.contrib import admin

from . import services
from .models import Report


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    """A administração vê a denúncia e a cópia que ela leva. As conversas não têm tela aqui de propósito."""

    list_display = ("id", "status", "reporter", "reason", "at", "decided_by")
    list_filter = ("status",)
    readonly_fields = ("message_id", "reporter", "reason", "evidence", "status", "at", "decided_at", "decided_by")
    fields = (*readonly_fields, "note")
    actions = ("uphold", "dismiss")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Procedente")
    def uphold(self, request, queryset):
        for r in queryset:
            services.decide(request.user, r.pk, True, r.note)

    @admin.action(description="Improcedente")
    def dismiss(self, request, queryset):
        for r in queryset:
            services.decide(request.user, r.pk, False, r.note)
