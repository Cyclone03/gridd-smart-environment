from django.test import SimpleTestCase

from dt_data_management.data_acquisition.gridd_data_acquisition.core.domain.zone_resolver import ZoneResolver
from shared.kernel.vocabulary import ZoneType
from shared.kernel.zones import ZoneCatalog


class ZoneCatalogTests(SimpleTestCase):
    def test_reference_names_whatever_the_sensor_label(self):
        resolver = ZoneResolver()
        for label in ("Meeting room", "Salle de réunion", None):
            zone = resolver.resolve({"zone": {"id": "meeting-room", "label": label}}, "node04")
            self.assertEqual((zone.name, zone.zone_type), ("Salle de réunion", ZoneType.MEETING_ROOM))
        cubicle = resolver.resolve({"zone": {"id": "individual-work-cubicle-07", "label": "Cubicle 7"}}, "n")
        self.assertEqual(cubicle.name, "Cubicule de travail individuel 07")

    def test_unknown_zone_keeps_the_sensor_label(self):
        zone = ZoneResolver().resolve({"zone": {"id": "atelier", "label": "Atelier"}}, "n")
        self.assertEqual((zone.name, zone.zone_type), ("Atelier", None))

    def test_provisional_names(self):
        self.assertTrue(ZoneCatalog.is_provisional("Meeting room", "meeting-room"))
        self.assertTrue(ZoneCatalog.is_provisional("Individual work cubicle 01", "individual-work-cubicle-01"))
        self.assertTrue(ZoneCatalog.is_provisional("Professors' office", "professors-office"))
        self.assertTrue(ZoneCatalog.is_provisional("meeting-room", "meeting-room"))
        self.assertFalse(ZoneCatalog.is_provisional("Salle de réunion", "meeting-room"))
        self.assertFalse(ZoneCatalog.is_provisional("Bureau des profs", "professors-office"))
