# Module Energy

Calcule des estimations expérimentales de consommation HVAC à partir des
mesures et des faits météo/prédictifs déjà persistés par le module Database.
Il n'écrit pas dans la base. À son démarrage, un adaptateur en lecture seule
recharge les dernières entrées persistées afin de reconstruire son état en
mémoire; le traitement normal continue à recevoir les événements Kafka.

## Contrat

| | |
|---|---|
| Kafka entrée | `database.events` : `observation.persisted`, `weather_snapshot.persisted`, `climate_prediction.persisted` |
| Kafka sortie | `energy.events` : `hvac_energy_estimate.generated` |
| Configuration | `HVAC_PARAMETERS_BY_ZONE` : paramètres `airflow_cfm` et `mode` (`heating` ou `cooling`) par zone |
| Persistance | Le module Database consomme `energy.events`, persiste l'estimation et publie `hvac_energy_estimate.persisted` sur `database.events` |
| Redémarrage | Recharge en lecture seule les dernières observations, le snapshot météo et les prédictions; les mêmes contrôles de fraîcheur, qualité et alignement sont ensuite appliqués |

La configuration réelle par zone peut être fournie via
`HVAC_PARAMETERS_BY_ZONE`. Pour la présentation MGL869, une configuration
absente utilise explicitement un scénario hypothétique : `Vdot=480 CFM`,
`v=400 CFM` comme airflow de référence dans les corrections existantes, et
mode `heating`. Ces valeurs ne décrivent pas les équipements réels et
l'occupation n'est jamais supposée. Les observations GRIDD, la météo actuelle
Open-Meteo et les prédictions H+1 restent des entrées réelles et séparées des
hypothèses HVAC.

## Sécurité et limites

Les résultats sont toujours marqués `experimental` et ne représentent pas une
mesure de compteur. Les formules du compresseur et de l'auxiliaire travaillent
en kW; leurs sorties sont converties en W. La puissance ventilateur est
calculée en W depuis `V_mode_m3_s = airflow_cfm * 0.00047194745`, puis
convertie en kW uniquement pour les calculs auxiliaires et les sous-totaux
internes. Le bac à condensats, défini à `0.150 kW`, est publié à `150 W`
lorsqu'il est activé. Les sous-totaux de puissance sont publiés en W et
l'énergie correspondante en Wh. Dans les corrections existantes, `Vdot`
représente le débit effectif et `v` le débit de référence : leurs valeurs de
scénario sont interprétées en CFM par cohérence dimensionnelle avec les ratios
airflow CFM du code; le notebook source n'étant pas livré dans ce dépôt, cette
interprétation reste une hypothèse. La résistance du bac de condensats vaut
`0.150 kW` lorsqu'elle est activée sous 0 °C.

Les résultats sont publiés comme `partial` et comprennent uniquement les
composantes calculées sans résultat négatif ou non fini. Le champ
`partial_subtotal_*` est un sous-total expérimental, jamais une consommation
totale. Le terme additif `0.001`, dont le sens et l'unité sont inconnus, est
exclu. L'occupation peut rester inconnue; elle ne déclenche ni arrêt ni mise à
zéro du HVAC. Pour H+1, la prévision météo doit correspondre à `target_at` à
5 minutes près et le snapshot doit rester frais; sinon le variant est
indisponible. Pour l'actuel, `current_at` est conservé sans arrondi et peut
dater d'au plus 15 minutes (résolution des conditions courantes Open-Meteo);
les deux horodatages intérieurs doivent toujours être à 5 minutes l'un de
l'autre, et chaque observation doit rester fraîche et de qualité normale.

## Structure

```text
core/domain/                 calcul HVAC, paramètres, températures et domaine pur
adapters/messaging/          consommation des événements persistés et publication Kafka
adapters/persistence/        restauration en lecture seule de l'état Energy au démarrage
composition.py               assemblage du consommateur et du producteur
apps.py                       abonnement du module au bus d'événements
tests/                        tests du calcul, des événements et de la restauration
```

## Tests

Depuis `backend` :

```bash
python manage.py test dt_services.hvac_energy_estimation.tests
python manage.py test tests.test_architecture
```
