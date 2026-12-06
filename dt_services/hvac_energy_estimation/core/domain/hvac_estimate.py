from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class HVACEstimate:
    wet_bulb_temperature_c: float
    wet_bulb_temperature_f: float
    outdoor_temperature_f: float
    fan_power_w: float | None
    compressor_power_w: float | None
    auxiliary_power_w: float | None
    condensate_pan_power_w: float | None
    partial_power_w: float
    partial_energy_wh: float
    duration_hours: float
    component_unavailable: dict[str, str]
    status: Literal["partial"] = "partial"
