# DT Data Distribution — Kafka Event Bus

Ce package regroupe l'infrastructure de messagerie Kafka/mémoire, les contrats
de topics, le registre d'abonnements et les commandes Django de gestion des
consommateurs et des groupes. Les producteurs, consommateurs et abonnements
propres aux services restent dans leurs adaptateurs. Les topics, payloads et
noms d'abonnement existants sont conservés.
