from django.db.models import Q

from dt_data_management.data_storage.models import ClimatePrediction, Observation, WeatherSnapshot, Zone


class EnergyStateLoader:
    """Loads the latest persisted inputs needed to rebuild Energy's in-memory state."""

    OBSERVATION_TYPES = ("temperature", "humidity", "occupancy")

    def load(
        self,
    ) -> tuple[
        list[dict[str, object]],
        dict[str, object] | None,
        list[dict[str, object]],
    ]:
        observations = []
        zones = list(Zone.objects.filter(active=True).order_by("code"))
        for zone in zones:
            for metric in self.OBSERVATION_TYPES:
                observation = self._latest_observation(zone.pk, metric)
                if observation is not None:
                    observations.append(
                        {
                            "id": observation.pk,
                            "zone_code": zone.code,
                            "type": observation.type,
                            "value": observation.value,
                            "unit": observation.unit,
                            "observed_at": observation.observed_at.isoformat()
                            if observation.observed_at
                            else None,
                            "received_at": observation.received_at.isoformat(),
                            "quality_status": observation.quality_status,
                            "quality_reason": observation.quality_reason,
                        }
                    )

        snapshot = WeatherSnapshot.objects.order_by("-generated_at", "-pk").first()
        weather = None
        if snapshot is not None:
            weather = {
                "weather_snapshot_event_id": str(snapshot.event_id),
                "generated_at": snapshot.generated_at.isoformat(),
                "provider": snapshot.provider,
                "current_at": snapshot.current_at.isoformat(),
                "current_temperature_c": snapshot.current_temperature_c,
                "current_relative_humidity_percent": snapshot.current_relative_humidity_percent,
                "forecast_h1_at": snapshot.forecast_h1_at.isoformat(),
                "forecast_h1_temperature_c": snapshot.forecast_h1_temperature_c,
                "forecast_h1_relative_humidity_percent": snapshot.forecast_h1_relative_humidity_percent,
            }

        predictions = []
        for zone in zones:
            prediction = (
                ClimatePrediction.objects.filter(zone=zone)
                .order_by("-target_at", "-generated_at", "-pk")
                .first()
            )
            if prediction is not None:
                predictions.append(
                    {
                        "prediction_event_id": str(prediction.event_id),
                        "zone_code": zone.code,
                        "generated_at": prediction.generated_at.isoformat(),
                        "target_at": prediction.target_at.isoformat(),
                        "predicted_temperature_c": prediction.predicted_temperature_c,
                        "predicted_humidity_percent": prediction.predicted_humidity_percent,
                        "model_version": prediction.model_version,
                        "prediction_mode": prediction.prediction_mode,
                    }
                )

        return observations, weather, predictions

    @staticmethod
    def _latest_observation(zone_id: int, metric: str) -> Observation | None:
        readings = Observation.objects.filter(zone_id=zone_id, type=metric)
        latest_undated = readings.filter(observed_at__isnull=True).order_by("-received_at", "-pk").first()
        if latest_undated is None:
            return readings.order_by("-observed_at", "-received_at", "-pk").first()

        later_dated = (
            readings.filter(observed_at__isnull=False)
            .filter(
                Q(received_at__gt=latest_undated.received_at)
                | Q(received_at=latest_undated.received_at, pk__gt=latest_undated.pk)
            )
            .order_by("-observed_at", "-received_at", "-pk")
            .first()
        )
        return later_dated or latest_undated
