from shared.module_config import ModuleConfig


class ExternalDataAcquisitionConfig(ModuleConfig):
    """Module d'acquisition des données météorologiques externes."""

    name = "dt_data_management.data_acquisition.external_data_acquisition"
    label = "external_data_acquisition"
    verbose_name = "GRIDD — acquisition de données externes"
