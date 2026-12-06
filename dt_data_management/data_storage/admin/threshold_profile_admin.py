from django.contrib import admin

from dt_data_management.data_storage.models import ThresholdProfile

from .zones_changed_admin_mixin import ZonesChangedAdminMixin


@admin.register(ThresholdProfile)
class ThresholdProfileAdmin(ZonesChangedAdminMixin, admin.ModelAdmin):
    list_display = (
        "zone",
        "enabled",
        "max_temperature_delta_per_minute",
        "max_humidity_delta_per_minute",
        "stuck_after_minutes",
    )
    list_filter = ("enabled", "zone")
