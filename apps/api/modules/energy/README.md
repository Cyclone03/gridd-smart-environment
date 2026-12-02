# Module Energy

Calcule des estimations expérimentales de consommation HVAC à partir des
mesures et des faits météo/prédictifs déjà persistés par le module Database.
Ce module ne lit ni n'écrit directement dans la base de données.

## Contrat

| | |
|---|---|
| Kafka entrée | `database.events` : `observation.persisted`, `weather_snapshot.persisted`, `climate_prediction.persisted` |
| Kafka sortie | `energy.events` : `hvac_energy_estimate.generated` |
| Configuration | `HVAC_PARAMETERS_BY_ZONE` : paramètres `airflow_cfm` et `mode` (`heating` ou `cooling`) par zone |
| Persistance | Le module Database consomme `energy.events`, persiste l'estimation et publie `hvac_energy_estimate.persisted` sur `database.events` |

Exemple de configuration :

```json
{
  "open-workspace": {
    "airflow_cfm": 480,
    "mode": "heating"
  }
}
```

La configuration est fournie via la variable d'environnement
`HVAC_PARAMETERS_BY_ZONE`. Si des paramètres ou des entrées fiables manquent,
l'événement décrit l'estimation comme indisponible et précise les entrées
manquantes.

## Sécurité et limites

Les résultats sont toujours marqués `experimental` et ne représentent pas une
mesure de compteur. Les estimations avec occupation positive sont bloquées
tant que les unités des équations HVAC de la source ne sont pas résolues. Les
estimations indisponibles restent publiées afin d'exposer les données ou
paramètres manquants sans présenter une valeur non vérifiée.

## Structure

```text
core/domain/                 calcul HVAC, paramètres, températures et domaine pur
adapters/messaging/          consommation des événements persistés et publication Kafka
composition.py               assemblage du consommateur et du producteur
apps.py                       abonnement du module au bus d'événements
tests/                        tests du calcul et du traitement des événements
```

## Tests

Depuis `apps/api` :

```bash
python manage.py test modules.energy.tests
python manage.py test tests.test_architecture
```
