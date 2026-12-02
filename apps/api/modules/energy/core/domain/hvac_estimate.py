from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class HVACEstimate:
    wet_bulb_temperature_c: float
    wet_bulb_temperature_f: float
    outdoor_temperature_f: float
    fan_power_kw: float
    compressor_power_kw: float
    auxiliary_power_kw: float
    condensate_pan_power_kw: float
    total_power_kw: float
    energy_kwh: float
    duration_hours: float
    status: Literal["experimental"] = "experimental"
