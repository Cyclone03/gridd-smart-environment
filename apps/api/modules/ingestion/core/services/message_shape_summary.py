"""Structure observée des messages JSON d'un topic (outil de diagnostic)."""

from collections import Counter, defaultdict

MAX_EXAMPLES = 3
MAX_EXAMPLE_LENGTH = 80


class MessageShapeSummary:
    """Accumule, pour chaque chemin de clé (``metadata.zone``, ``readings[].value``…),
    les types JSON rencontrés, le nombre de messages qui le contiennent et
    quelques valeurs d'exemple. Sert à découvrir un format de message inconnu
    ou modifié sans écrire de parseur."""

    def __init__(self):
        self._messages = 0
        self._presence = Counter()
        self._types = defaultdict(Counter)
        self._examples = defaultdict(list)

    @property
    def messages(self) -> int:
        return self._messages

    def add(self, document):
        self._messages += 1
        seen = set()
        self._walk(document, "", seen)
        self._presence.update(seen)

    def fields(self) -> list[dict]:
        """Un élément par chemin, triés par chemin."""
        return [
            {
                "path": path or "(racine)",
                "types": sorted(self._types[path]),
                "present_in": self._presence[path],
                "of": self._messages,
                "examples": list(self._examples[path]),
            }
            for path in sorted(self._types)
        ]

    def lines(self) -> list[str]:
        """Rendu texte, une ligne par chemin."""
        rendered = []
        for field in self.fields():
            ratio = f"{field['present_in']}/{field['of']}"
            examples = f"  ex. {', '.join(field['examples'])}" if field["examples"] else ""
            rendered.append(f"{field['path']:<40} {'|'.join(field['types']):<18} {ratio:>9}{examples}")
        return rendered

    def _walk(self, value, path, seen):
        kind = self._kind(value)
        self._types[path][kind] += 1
        seen.add(path)
        if isinstance(value, dict):
            for key, child in value.items():
                self._walk(child, f"{path}.{key}" if path else str(key), seen)
        elif isinstance(value, list):
            for child in value:
                self._walk(child, f"{path}[]", seen)
        else:
            self._remember(path, value)

    def _remember(self, path, value):
        examples = self._examples[path]
        text = repr(value)
        if len(text) > MAX_EXAMPLE_LENGTH:
            text = text[: MAX_EXAMPLE_LENGTH - 1] + "…"
        if len(examples) < MAX_EXAMPLES and text not in examples:
            examples.append(text)

    @staticmethod
    def _kind(value) -> str:
        if value is None:
            return "null"
        if isinstance(value, bool):
            return "bool"
        if isinstance(value, int):
            return "int"
        if isinstance(value, float):
            return "float"
        if isinstance(value, str):
            return "string"
        if isinstance(value, list):
            return "array"
        if isinstance(value, dict):
            return "object"
        return type(value).__name__
