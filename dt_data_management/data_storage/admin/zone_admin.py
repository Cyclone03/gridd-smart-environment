from django.contrib import admin

from dt_data_management.data_storage.models import Zone

from .threshold_profile_inline import ThresholdProfileInline
from .zones_changed_admin_mixin import ZonesChangedAdminMixin


@admin.register(Zone)
class ZoneAdmin(ZonesChangedAdminMixin, admin.ModelAdmin):
    list_display = ("name", "code", "zone_type", "active")
    list_filter = ("zone_type", "active")
    search_fields = ("name", "code")
    inlines = [ThresholdProfileInline]
