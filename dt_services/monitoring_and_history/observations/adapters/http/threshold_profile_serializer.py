from rest_framework import serializers

from dt_data_management.data_storage.models import ThresholdProfile


class ThresholdProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = ThresholdProfile
        exclude = ["id", "zone"]
