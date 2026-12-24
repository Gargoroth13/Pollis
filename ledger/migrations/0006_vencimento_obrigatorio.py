from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("ledger", "0005_vencimento_e_cancelamento")]

    operations = [migrations.AlterField(model_name="obligation", name="overdue_since", field=models.BigIntegerField())]
