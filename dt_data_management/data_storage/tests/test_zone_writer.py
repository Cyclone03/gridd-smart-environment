from django.test import TestCase

from dt_data_management.data_storage.adapters.persistence.zone_writer import ZoneWriter
from dt_data_management.data_storage.models import Zone


class ZoneWriterNamingTests(TestCase):
    """Le libellé d'un capteur nomme une zone nouvelle, sans écraser un nom existant."""

    def test_sensor_label_names_a_new_zone(self):
        zone, changed = ZoneWriter().upsert("meeting-room", "Meeting room", "meeting_room")
        self.assertTrue(changed)
        self.assertEqual(zone.name, "Meeting room")

    def test_existing_name_is_kept(self):
        Zone.objects.create(code="meeting-room", name="Salle de réunion", zone_type=Zone.ZoneType.MEETING_ROOM)
        zone, changed = ZoneWriter().upsert("meeting-room", "Meeting room", Zone.ZoneType.MEETING_ROOM)
        self.assertFalse(changed)
        self.assertEqual(Zone.objects.get(code="meeting-room").name, "Salle de réunion")

    def test_english_label_left_by_a_sensor_is_replaced_by_the_reference_name(self):
        Zone.objects.create(code="meeting-room", name="Meeting room", zone_type=Zone.ZoneType.MEETING_ROOM)
        zone, changed = ZoneWriter().upsert("meeting-room", "Salle de réunion", Zone.ZoneType.MEETING_ROOM)
        self.assertTrue(changed)
        self.assertEqual(zone.name, "Salle de réunion")

    def test_placeholder_name_and_unknown_type_are_completed(self):
        Zone.objects.create(code="meeting-room", name="meeting-room", zone_type=Zone.ZoneType.OTHER)
        zone, changed = ZoneWriter().upsert("meeting-room", "Salle de réunion", Zone.ZoneType.MEETING_ROOM)
        self.assertTrue(changed)
        self.assertEqual((zone.name, zone.zone_type), ("Salle de réunion", Zone.ZoneType.MEETING_ROOM))
