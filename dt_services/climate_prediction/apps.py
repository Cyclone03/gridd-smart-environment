from shared.module_config import ModuleConfig


class ClimatePredictionConfig(ModuleConfig):
    """Prédictions climatiques H+1 par zone (modèles Keras).

    Aucun abonnement Kafka : le service est piloté par son planificateur
    (``python manage.py run_ai_predictions``). L'importer ne charge ni
    TensorFlow ni numpy.
    """

    name = "dt_services.climate_prediction"
    label = "climate_prediction"
    verbose_name = "GRIDD — prédictions IA"
