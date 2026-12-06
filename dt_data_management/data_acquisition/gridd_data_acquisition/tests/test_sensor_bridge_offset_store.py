from tempfile import TemporaryDirectory
from pathlib import Path

from django.test import SimpleTestCase

from dt_data_management.data_acquisition.gridd_data_acquisition.adapters.persistence.sensor_bridge_offset_store import (
    SensorBridgeOffsetStore,
)


class SensorBridgeOffsetStoreTests(SimpleTestCase):
    def test_offsets_survive_reopening_and_advance_monotonically(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "offsets.sqlite3"
            store = SensorBridgeOffsetStore(path)
            self.assertIsNone(store.last_offset("topic", 0))
            store.advance("topic", 0, 12)
            store.advance("topic", 0, 10)
            store.close()

            reopened = SensorBridgeOffsetStore(path)
            self.assertEqual(reopened.last_offset("topic", 0), 12)
            reopened.close()
