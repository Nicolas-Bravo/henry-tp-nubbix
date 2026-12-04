"""Prompts versionados: se cargan desde YAML y se completan con las variables de cada consulta.

La plantilla (lo que se versiona) está separada de las variables (lo que cambia en cada pedido).
"""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from src.config import PROVIDERS, ROOT
from src.schema import CATEGORIES, ConfigError, ReasonedTriageResponse, TriageResponse

PROMPTS_DIR = ROOT / "prompts"
OUTPUT_MODELS = {"contract": TriageResponse, "reasoned": ReasonedTriageResponse}
_REQUIRED = ("id", "version", "technique", "changelog", "output", "system", "user_template")
_DELIMITERS = re.compile(r"</?\s*(ticket|ejemplos?|reglas)\s*>", re.IGNORECASE)


@dataclass(frozen=True)
class Prompt:
    version: str
    technique: str
    system: str
    user_template: str
    output_model: type[TriageResponse]
    providers: tuple[str, ...] = PROVIDERS  # con cuáles se puede usar

    def render(self, query: str) -> tuple[str, str]:
        """Devuelve (system, user). El texto del cliente nunca se mezcla con las reglas."""
        return self.system, self.user_template.replace("{query}", neutralize_delimiters(query))


def neutralize_delimiters(text: str) -> str:
    """Un ticket no puede cerrar su propio bloque para hacerse pasar por instrucciones."""
    return _DELIMITERS.sub("[etiqueta]", text)


def _format_examples(examples: list[dict]) -> str:
    blocks = [
        f"<ejemplo>\nTicket: {item['ticket']}\nCategoría: {item['category']}\nPor qué: {item['why']}\n</ejemplo>"
        for item in examples
    ]
    return "\n\nEjemplos de casos ambiguos ya resueltos:\n<ejemplos>\n" + "\n".join(blocks) + "\n</ejemplos>"


def available_versions(directory: Path = PROMPTS_DIR) -> list[str]:
    return sorted(path.stem.removeprefix("triage_") for path in directory.glob("triage_*.yaml"))


def load_prompt(version: str, directory: Path = PROMPTS_DIR) -> Prompt:
    path = directory / f"triage_{version}.yaml"
    if not re.fullmatch(r"v\d+", version) or not path.is_file():
        raise ConfigError(
            f"No existe el prompt '{version}'. Disponibles: {', '.join(available_versions(directory))}."
        )
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    missing = [key for key in _REQUIRED if key not in data]
    if missing:
        raise ConfigError(f"{path.name}: faltan las claves {', '.join(missing)}.")
    if data["version"] != version:
        raise ConfigError(f"{path.name}: declara la versión '{data['version']}'.")
    if data["output"] not in OUTPUT_MODELS:
        raise ConfigError(f"{path.name}: output tiene que ser uno de {', '.join(OUTPUT_MODELS)}.")
    if "{query}" not in data["user_template"]:
        raise ConfigError(f"{path.name}: user_template no incluye {{query}}.")

    system = data["system"].strip()
    if data.get("examples"):
        invalid = [item["category"] for item in data["examples"] if item["category"] not in CATEGORIES]
        if invalid:
            raise ConfigError(f"{path.name}: categorías de ejemplo no válidas: {invalid}.")
        system += _format_examples(data["examples"])
    providers = tuple(data.get("providers") or PROVIDERS)
    if set(providers) - set(PROVIDERS):
        raise ConfigError(f"{path.name}: proveedores no válidos: {sorted(set(providers) - set(PROVIDERS))}.")
    return Prompt(
        version, data["technique"], system, data["user_template"].strip(), OUTPUT_MODELS[data["output"]], providers
    )
