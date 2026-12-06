"""Vérifie les frontières des couches GRIDD et leur structure applicative."""

import ast
import subprocess
import sys
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.test import SimpleTestCase

from shared.module_config import ModuleConfig

PYTHON_ROOT = Path(settings.BASE_DIR)
ROOT = PYTHON_ROOT.parent
MODULES = (
    ROOT / "dt_services" / "anomaly_detection_and_alerts",
    ROOT / "dt_services" / "climate_prediction",
    ROOT / "dt_services" / "hvac_energy_estimation",
    ROOT / "dt_services" / "monitoring_and_history" / "history",
    ROOT / "dt_services" / "monitoring_and_history" / "observations",
    ROOT / "dt_services" / "monitoring_and_history" / "realtime",
    ROOT / "dt_data_management" / "data_acquisition" / "external_data_acquisition",
    ROOT / "dt_data_management" / "data_acquisition" / "gridd_data_acquisition",
    ROOT / "dt_data_management" / "data_storage",
    ROOT / "backend" / "support" / "health",
    ROOT / "backend" / "tools" / "simulator",
)
SERVICE_ROOTS = (
    "dt_services.anomaly_detection_and_alerts",
    "dt_services.climate_prediction",
    "dt_services.hvac_energy_estimation",
    "dt_services.monitoring_and_history",
    "dt_data_management.data_acquisition.external_data_acquisition",
    "dt_data_management.data_acquisition.gridd_data_acquisition",
    "dt_data_management.data_storage",
    "support.health",
    "tools.simulator",
)
KERNEL = PYTHON_ROOT / "shared" / "kernel"
EXCLUDED_PARTS = {"migrations", "tests", "__pycache__", "artifacts"}
ALWAYS_WRITES = {"save", "delete", "bulk_create", "bulk_update", "get_or_create", "update_or_create"}
QUERYSET_WRITES = {"create", "update"}
FRAMEWORKS = ("django", "rest_framework", "channels", "asgiref", "daphne", "confluent_kafka", "redis", "psycopg")
REQUIRED_ENTRIES = ("README.md", "apps.py", "composition.py", "core/__init__.py", "adapters/__init__.py")


def source_files(base):
    for path in sorted(base.rglob("*.py")):
        if not EXCLUDED_PARTS.intersection(path.relative_to(ROOT).parts):
            yield path


def import_package_path(path):
    try:
        return path.relative_to(PYTHON_ROOT)
    except ValueError:
        return path.relative_to(ROOT)


def orm_writes(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            method, receiver = node.func.attr, ast.unparse(node.func.value)
            if method in ALWAYS_WRITES or (method in QUERYSET_WRITES and "objects" in receiver):
                yield node.lineno, f"{receiver}.{method}(…)"


def imported_modules(path):
    """Return absolute module names, resolving relative imports."""
    package = ".".join(import_package_path(path).with_suffix("").parts[:-1])
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                yield node.module
            else:
                base = package.split(".")[: len(package.split(".")) - node.level + 1]
                yield ".".join([*base, node.module] if node.module else base)


def is_within(name, prefix):
    return name == prefix or name.startswith(prefix + ".")


def service_root(module_dir):
    parts = module_dir.relative_to(ROOT).parts
    if parts[0] == "backend":
        parts = parts[1:]
    if parts[0] == "dt_services" and parts[1] == "monitoring_and_history":
        return "dt_services.monitoring_and_history"
    return ".".join(parts[:2])


class ArchitectureTests(SimpleTestCase):
    def test_one_class_per_file(self):
        offenders = []
        roots = [*MODULES, PYTHON_ROOT / "shared", ROOT / "dt_data_distribution"]
        for root in roots:
            for path in source_files(root):
                classes = [node.name for node in ast.parse(path.read_text(encoding="utf-8")).body
                           if isinstance(node, ast.ClassDef)]
                if len(classes) > 1:
                    offenders.append(f"{path.relative_to(ROOT)} : {', '.join(classes)}")
        self.assertEqual(offenders, [], "Plusieurs classes dans un même fichier")

    def test_services_do_not_import_other_services(self):
        offenders = []
        for module_dir in MODULES:
            own_service = service_root(module_dir)
            for path in source_files(module_dir):
                in_core = "core" in path.relative_to(module_dir).parts
                for name in imported_modules(path):
                    if not any(is_within(name, prefix) for prefix in SERVICE_ROOTS):
                        continue
                    if is_within(name, own_service):
                        continue
                    if name == "dt_data_management.data_storage.models" and not in_core:
                        continue
                    offenders.append(f"{path.relative_to(ROOT)} → {name}")
        self.assertEqual(offenders, [], "Dépendance directe entre services")

    def test_core_is_framework_independent(self):
        offenders = []
        for module_dir in MODULES:
            own_service = service_root(module_dir)
            core = module_dir / "core"
            for path in source_files(core):
                for name in imported_modules(path):
                    forbidden = (
                        name.split(".")[0] in FRAMEWORKS
                        or (
                            any(is_within(name, prefix) for prefix in SERVICE_ROOTS)
                            and not is_within(name, own_service)
                        )
                        or (is_within(name, "shared") and not is_within(name, "shared.kernel"))
                        or is_within(name, "dt_data_distribution")
                    )
                    if forbidden:
                        offenders.append(f"{path.relative_to(ROOT)} → {name}")
        self.assertEqual(offenders, [], "Le cœur d'un service dépend du framework ou d'une autre couche")

    def test_cores_import_without_any_framework(self):
        packages = sorted(
            ".".join(import_package_path(path).with_suffix("").parts)
            for base in [KERNEL, *(module_dir / "core" for module_dir in MODULES)]
            for path in source_files(base)
            if path.name != "__init__.py"
        )
        script = (
            "import importlib, importlib.abc, sys\n"
            f"sys.path[:0] = {[str(PYTHON_ROOT), str(ROOT)]!r}\n"
            "class Block(importlib.abc.MetaPathFinder):\n"
            "    def find_spec(self, name, path=None, target=None):\n"
            f"        if name.split('.')[0] in {FRAMEWORKS!r}:\n"
            "            raise ImportError(f'framework interdit dans un cœur : {name}')\n"
            "sys.meta_path.insert(0, Block())\n"
            f"for name in {packages!r}:\n"
            "    importlib.import_module(name)\n"
        )
        result = subprocess.run(
            [sys.executable, "-I", "-c", script], cwd=ROOT, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])

    def test_kernel_only_uses_the_standard_library(self):
        offenders = []
        for path in source_files(KERNEL):
            for name in imported_modules(path):
                top = name.split(".")[0]
                if top not in sys.stdlib_module_names and not is_within(name, "shared.kernel"):
                    offenders.append(f"{path.relative_to(ROOT)} → {name}")
        self.assertEqual(offenders, [], "Le noyau partagé importe autre chose que la bibliothèque standard")

    def test_only_data_storage_writes(self):
        offenders = []
        for module_dir in MODULES:
            if module_dir == ROOT / "dt_data_management" / "data_storage":
                continue
            for path in source_files(module_dir):
                for number, call in orm_writes(ast.parse(path.read_text(encoding="utf-8"))):
                    offenders.append(f"{path.relative_to(ROOT)}:{number} {call}")
        self.assertEqual(offenders, [], "Écriture en base hors de Data Storage")

    def test_controllers_delegate_to_services(self):
        offenders = []
        for module_dir in MODULES:
            for path in module_dir.rglob("*_controller.py"):
                for name in imported_modules(path):
                    if ".adapters.persistence" in name or is_within(name, "django.db") or name.endswith(".models"):
                        offenders.append(f"{path.relative_to(ROOT)} → {name}")
        self.assertEqual(offenders, [], "Un contrôleur accède directement aux données")

    def test_services_have_the_expected_structure(self):
        missing = [
            f"{module_dir.relative_to(ROOT)}/{entry}"
            for module_dir in MODULES
            for entry in REQUIRED_ENTRIES
            if not (module_dir / entry).exists()
        ]
        self.assertEqual(missing, [], "Structure de service incomplète")

    def test_every_installed_module_is_checked(self):
        installed = {
            Path(config.path).resolve()
            for config in apps.get_app_configs()
            if isinstance(config, ModuleConfig)
        }
        expected = {module_dir.resolve() for module_dir in MODULES}
        self.assertEqual(installed, expected)
