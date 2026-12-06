from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from dt_data_management.data_storage.models import Sensor, Zone


class SeedGriddTests(TestCase):
    def test_lab_zone_has_an_active_occupancy_sensor_that_stays_active(self):
        call_command("seed_gridd", stdout=StringIO())
        call_command("seed_gridd", stdout=StringIO())  # relancé à chaque démarrage

        lab = Zone.objects.get(code="gridd")
        self.assertEqual((lab.name, lab.zone_type), ("Laboratoire GRIDD", Zone.ZoneType.LAB))
        self.assertTrue(Sensor.objects.get(node_id="gridd-occupancy", sensor_type="occupancy").active)
        self.assertFalse(Sensor.objects.filter(zone=lab).exclude(sensor_type="occupancy").exists())


class SeedGriddRenameTests(TestCase):
    def test_renommer_restores_reference_names(self):
        from io import StringIO

        from django.core.management import call_command

        from dt_data_management.data_storage.models import Zone

        Zone.objects.create(code="meeting-room", name="Meeting room", zone_type=Zone.ZoneType.MEETING_ROOM)
        call_command("seed_gridd", stdout=StringIO())
        self.assertEqual(Zone.objects.get(code="meeting-room").name, "Meeting room")  # sans option : inchangé
        out = StringIO()
        call_command("seed_gridd", "--renommer", stdout=out)
        self.assertEqual(Zone.objects.get(code="meeting-room").name, "Salle de réunion")
        self.assertIn("Meeting room → Salle de réunion", out.getvalue())
