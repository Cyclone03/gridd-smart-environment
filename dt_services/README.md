# DT Services GRIDD

Les quatre services métier sont directement organisés sous cette couche :

- `monitoring_and_history` : observations, historiques et diffusion temps réel.
- `anomaly_detection_and_alerts` : évaluation des règles, anomalies et alertes.
- `climate_prediction` : chargement des modèles et inférence climatique H+1.
- `hvac_energy_estimation` : estimations énergétiques HVAC.

Il s'agit de frontières logiques. L'API Django et le déploiement des
consommateurs peuvent héberger du code de plusieurs services; Compose définit
un conteneur dédié à Climate Prediction.
