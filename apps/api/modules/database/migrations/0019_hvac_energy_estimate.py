import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0018_sensor_per_zone_and_metric"),
    ]

    operations = [
        migrations.CreateModel(
            name="HVACEnergyEstimate",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("event_id", models.UUIDField(editable=False, unique=True)),
                ("generated_at", models.DateTimeField()),
                (
                    "calculation_mode",
                    models.CharField(
                        choices=[("experimental", "Expérimental")],
                        max_length=20,
                    ),
                ),
                (
                    "current_status",
                    models.CharField(
                        choices=[("estimated", "Estimée"), ("unavailable", "Indisponible")],
                        max_length=20,
                    ),
                ),
                ("current_missing_inputs", models.JSONField(default=list)),
                ("current", models.JSONField(blank=True, null=True)),
                (
                    "future_h1_status",
                    models.CharField(
                        choices=[("estimated", "Estimée"), ("unavailable", "Indisponible")],
                        max_length=20,
                    ),
                ),
                ("future_h1_missing_inputs", models.JSONField(default=list)),
                ("future_h1", models.JSONField(blank=True, null=True)),
                ("validation_warnings", models.JSONField(default=list)),
                (
                    "zone",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="hvac_energy_estimates",
                        to="core.zone",
                    ),
                ),
            ],
            options={
                "ordering": ["-generated_at", "-pk"],
                "indexes": [
                    models.Index(fields=["zone", "-generated_at"], name="core_hvacen_zone_id_ee6b5a_idx"),
                ],
            },
        ),
    ]
