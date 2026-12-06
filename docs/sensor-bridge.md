# Pont des capteurs GRIDD

Le service `sensor-bridge` lit les topics capteurs GRIDD en SASL/TLS et republie
les observations acceptées uniquement sur le Kafka interne `kafka:9092`. Il
n'expose aucun port, ne publie jamais sur le broker GRIDD et ne lance ni
migration ni seed.

À la première installation, construire l'image et créer le volume de
checkpoints avec les permissions du compte non privilégié du conteneur :

```powershell
docker compose --env-file backend/.env -f docker-compose.integration.yml --profile sensor-bridge build sensor-bridge
docker volume create gridd-itest-20261205-1539-sensor-bridge-state
docker run --rm --user 0:0 --volume gridd-itest-20261205-1539-sensor-bridge-state:/state --entrypoint sh gridd-api:sensor-bridge-20261205-1539 -c "chown 10001:10001 /state && chmod 700 /state"
```

Depuis la racine du dépôt, démarrer ensuite uniquement ce service avec les
identifiants locaux de `backend/.env` :

```powershell
docker compose --env-file backend/.env -f docker-compose.integration.yml --profile sensor-bridge up --build --no-deps -d sensor-bridge
```

Le connecteur utilise un groupe dédié à l'environnement d'intégration et
n'effectue aucun commit Kafka. Il conserve son dernier offset traité dans le
volume `gridd-itest-20261205-1539-sensor-bridge-state` ; une nouvelle partition
commence à sa fin courante, sans rejeu historique. Les identifiants d'événement
stables permettent au stockage existant d'ignorer les duplications après une
interruption.

Le périmètre est volontairement limité :

- données température, humidité et CO₂ pour les cinq associations
  environnementales configurées dans Compose ;
- son uniquement si le message déclare une des cinq zones autorisées ;
- aucun message d'occupation ni mesure destinée à `meeting-room`.

Les autres messages, les zones manquantes ou incohérentes et les nœuds non
confirmés sont rejetés. Les mesures acceptées passent par la validation et la
persistance existantes ; les anomalies de qualité ne sont ni corrigées ni
masquées par le pont.

Suivre ou arrêter uniquement le connecteur :

```powershell
docker compose --env-file backend/.env -f docker-compose.integration.yml --profile sensor-bridge logs -f sensor-bridge
docker compose --env-file backend/.env -f docker-compose.integration.yml --profile sensor-bridge stop sensor-bridge
```
