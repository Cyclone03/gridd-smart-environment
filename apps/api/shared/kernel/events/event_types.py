class EventTypes:
    """Types d'événements échangés entre modules (champ ``type`` de l'enveloppe).

    Le contenu de chaque événement est décrit dans docs/events.md.
    """

    # ingestion → database (topic ingestion.observations)
    OBSERVATION_VALIDATED = "observation.validated"

    # ia → database (topic ai_prediction.events, source « ai_prediction_service »)
    CLIMATE_PREDICTION_GENERATED = "climate_prediction.generated"
    WEATHER_SNAPSHOT_GENERATED = "weather_snapshot.generated"

    # energy → database (topic energy.events)
    HVAC_ENERGY_ESTIMATE_GENERATED = "hvac_energy_estimate.generated"

    # alarms → database (topic alarms.events)
    ALERT_RAISED = "alert.raised"
    ALERT_RESOLVED = "alert.resolved"
    ALARM_STATE_SAVED = "alarm_state.saved"
    ALARM_RULE_RESET = "alarm_rule.reset"
    ALARM_RULE_SEVERITY_PROPAGATED = "alarm_rule.severity_propagated"

    # alarms → database : commandes avec réponse (topic alarms.commands)
    ALARM_RULE_CREATE = "alarm_rule.create"
    ALARM_RULE_UPDATE = "alarm_rule.update"
    ALARM_RULE_DELETE = "alarm_rule.delete"

    # database → modules (topic database.events) : faits persistés
    OBSERVATION_PERSISTED = "observation.persisted"
    CLIMATE_PREDICTION_PERSISTED = "climate_prediction.persisted"
    WEATHER_SNAPSHOT_PERSISTED = "weather_snapshot.persisted"
    HVAC_ENERGY_ESTIMATE_PERSISTED = "hvac_energy_estimate.persisted"
    ALERTS_CHANGED = "alerts.changed"
    ZONES_CHANGED = "zones.changed"
    ALARM_RULE_CHANGED = "alarm_rule.changed"

    # database → émetteur d'une commande (topic database.replies)
    COMMAND_SUCCEEDED = "command.succeeded"
    COMMAND_FAILED = "command.failed"
