from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test.runner import DiscoverRunner


class LayeredDiscoverRunner(DiscoverRunner):
    default_test_labels = (
        "tests",
        "shared.tests",
        "support.health",
        "tools.simulator",
        "dt_services",
        "dt_data_management",
        "dt_data_distribution",
    )

    def build_suite(self, test_labels=None, **kwargs):
        if not test_labels:
            test_labels = self.default_test_labels
        return super().build_suite(test_labels, **kwargs)

    def run_tests(self, test_labels, **kwargs):
        self._assert_isolated_settings()
        return super().run_tests(test_labels, **kwargs)

    @staticmethod
    def _assert_isolated_settings():
        if settings.EVENT_BUS != "memory":
            raise ImproperlyConfigured(
                "Django tests require EVENT_BUS=memory; refusing to run with an external event bus."
            )

        databases = settings.DATABASES
        if not databases:
            raise ImproperlyConfigured("Django tests require an in-memory SQLite database.")
        for alias, database in databases.items():
            if (
                database.get("ENGINE") != "django.db.backends.sqlite3"
                or database.get("NAME") != ":memory:"
            ):
                raise ImproperlyConfigured(
                    "Django tests require every database alias to use SQLite :memory:; "
                    f"refusing unsafe configuration for alias {alias!r}."
                )
