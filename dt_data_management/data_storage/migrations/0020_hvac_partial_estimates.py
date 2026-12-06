from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0019_hvac_energy_estimate"),
    ]

    operations = [
        migrations.AlterField(
            model_name="hvacenergyestimate",
            name="current_status",
            field=models.CharField(
                choices=[
                    ("estimated", "Estimée"),
                    ("partial", "Partielle"),
                    ("unavailable", "Indisponible"),
                ],
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="hvacenergyestimate",
            name="future_h1_status",
            field=models.CharField(
                choices=[
                    ("estimated", "Estimée"),
                    ("partial", "Partielle"),
                    ("unavailable", "Indisponible"),
                ],
                max_length=20,
            ),
        ),
    ]
