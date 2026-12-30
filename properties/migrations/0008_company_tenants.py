"""R-08 (GD 2026-12-30): prédio comercial e industrial passa a ter UMA unidade alugável, o prédio inteiro. Os que já existem ganham a sua."""
from django.db import migrations


def forward(apps, schema_editor):
    Building, Unit = apps.get_model("properties", "Building"), apps.get_model("properties", "Unit")
    for b in Building.objects.filter(family__in=("commercial", "industrial"), unit_rows__isnull=True):
        Unit.objects.create(building=b, index=1)


def backward(apps, schema_editor):
    Building, Unit = apps.get_model("properties", "Building"), apps.get_model("properties", "Unit")
    rows = Building.objects.filter(family__in=("commercial", "industrial"))
    Unit.objects.filter(building__in=rows).delete()                 # com inquilino, a chave protegida impede: não se apaga contrato


class Migration(migrations.Migration):
    dependencies = [("properties", "0007_governo")]
    operations = [migrations.RunPython(forward, backward)]
