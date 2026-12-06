# DT Data Management — Data Acquisition

- `gridd_data_acquisition` reçoit et valide les messages des capteurs GRIDD.
- `external_data_acquisition` interroge Open-Meteo et publie les snapshots météo.

Les deux composants publient selon les contrats Kafka internes existants.
Leurs producteurs restent dans leurs propres adaptateurs; Data Storage
consomme et persiste les événements. Le simulateur demeure un outil de
développement extérieur à cette couche.
