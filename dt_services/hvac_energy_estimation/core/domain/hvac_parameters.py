from dataclasses import dataclass
from typing import Literal

OperationMode = Literal["heating", "cooling"]


@dataclass(frozen=True)
class HVACParameters:
    airflow_cfm: float
    mode: OperationMode
    reference_airflow_cfm: float | None = None
