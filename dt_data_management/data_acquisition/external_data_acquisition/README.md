# External Data Acquisition

Acquiert périodiquement les conditions météo courantes et la prévision H+1
auprès d'Open-Meteo. Le module publie les snapshots sur le topic Kafka existant
`KAFKA_TOPIC_AI_PREDICTIONS` avec le type, la source, la clé et le payload
historiques, afin de préserver les contrats avec Database et Realtime.

## Contrat

| | |
|---|---|
| Commande | `python manage.py run_weather_acquisition` |
| Kafka sortie | `gridd.backend.ai_prediction.events`, événement `weather_snapshot.generated`, clé `weather`, source `ai_prediction_service` |
| Kafka entrée | aucune |
| Données persistées | le module Database consomme l'événement et persiste le snapshot PostgreSQL |
| Réutilisation | `weather_acquisition_service()` et `weather_source()` sont assemblés dans `composition.py` |

`OPEN_METEO_REFRESH_INTERVAL_SECONDS` configure l'intervalle de collecte. En
l'absence de cette variable, l'ancien réglage `AI_WEATHER_REFRESH_INTERVAL_SECONDS`
reste accepté, avec la même valeur par défaut de 300 secondes. La latitude,
la longitude et le délai HTTP sont configurés par `OPEN_METEO_LATITUDE`,
`OPEN_METEO_LONGITUDE` et `OPEN_METEO_HTTP_TIMEOUT_SECONDS`; ce dernier
reprend `AI_HTTP_TIMEOUT_SECONDS` comme valeur de repli.

Le worker météo est lancé avec `python manage.py run_weather_acquisition` dans
le service Compose `external-data-acquisition`, séparément du conteneur
`climate-prediction`. Il communique avec Data Storage uniquement par Kafka et
ne dépend pas du broker des capteurs GRIDD.
