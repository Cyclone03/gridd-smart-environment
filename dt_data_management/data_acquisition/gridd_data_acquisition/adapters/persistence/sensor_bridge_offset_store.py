import sqlite3
from pathlib import Path


class SensorBridgeOffsetStore:
    """Local checkpoints only; Kafka consumer offsets are never committed."""

    def __init__(self, path):
        database_path = Path(path)
        database_path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(database_path, timeout=5)
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sensor_bridge_offsets (
                topic TEXT NOT NULL,
                partition_id INTEGER NOT NULL,
                last_offset INTEGER NOT NULL,
                PRIMARY KEY (topic, partition_id)
            )
            """
        )
        self._connection.commit()

    def last_offset(self, topic, partition):
        row = self._connection.execute(
            "SELECT last_offset FROM sensor_bridge_offsets WHERE topic = ? AND partition_id = ?",
            (topic, partition),
        ).fetchone()
        return None if row is None else row[0]

    def advance(self, topic, partition, offset):
        with self._connection:
            self._connection.execute(
                """
                INSERT INTO sensor_bridge_offsets (topic, partition_id, last_offset)
                VALUES (?, ?, ?)
                ON CONFLICT(topic, partition_id) DO UPDATE
                SET last_offset = MAX(last_offset, excluded.last_offset)
                """,
                (topic, partition, offset),
            )

    def close(self):
        self._connection.close()
