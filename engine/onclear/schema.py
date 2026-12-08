"""Schlanker Validator für die Teilmenge von JSON Schema, die die Rollen nutzen.

Unterstützt: type (object, array, string, number, integer, boolean, null, Listen davon),
properties, required, items, enum. Keine externen Abhängigkeiten.
"""
from __future__ import annotations

from typing import Any

_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "boolean": bool,
    "null": type(None),
}


class SchemaError(ValueError):
    pass


def _is_type(value: Any, t: str) -> bool:
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, _TYPES[t])


def validate(value: Any, schema: dict, path: str = "$") -> None:
    """Wirft SchemaError mit Pfad, wenn value nicht zum Schema passt."""
    t = schema.get("type")
    if t is not None:
        types = t if isinstance(t, list) else [t]
        if not any(_is_type(value, x) for x in types):
            raise SchemaError(f"{path}: erwartet {t}, erhalten {type(value).__name__}")
    if "enum" in schema and value not in schema["enum"]:
        raise SchemaError(f"{path}: {value!r} nicht in {schema['enum']}")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                raise SchemaError(f"{path}: Pflichtfeld '{key}' fehlt")
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                validate(value[key], sub, f"{path}.{key}")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            validate(item, schema["items"], f"{path}[{i}]")


# ---- Schemas der Rollen -------------------------------------------------------

AMPEL = {"type": "string", "enum": ["gruen", "gelb", "rot"]}

EXTRAKTOR = {
    "type": "object",
    "required": ["aussagen", "merkmale", "auffaelligkeiten"],
    "properties": {
        "aussagen": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "text"],
                "properties": {
                    "id": {"type": "string"},
                    "text": {"type": "string"},
                    "fundort": {"type": "string"},
                },
            },
        },
        "merkmale": {
            "type": "object",
            "required": ["produktkategorie"],
            "properties": {
                "produktkategorie": {
                    "type": "string",
                    "enum": ["lebensmittel", "kosmetik", "nahrungsergaenzung", "konsumgueter",
                             "dienstleistung", "medizinprodukt", "sonstiges"],
                },
                "preis_angegeben": {"type": "boolean"},
                "gesamtpreis_erkennbar": {"type": "boolean"},
                "ware_nach_menge": {"type": "boolean"},
                "grundpreis_angegeben": {"type": "boolean"},
                "streichpreis": {"type": "boolean"},
                "tiefstpreis_30_tage_angegeben": {"type": "boolean"},
                "vergleichspreis_ist_tiefstpreis": {"type": "boolean"},
                "uvp_vergleich": {"type": "boolean"},
                "siegel": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["name", "art"],
                        "properties": {
                            "name": {"type": "string"},
                            "art": {"type": "string", "enum": ["staatlich", "zertifiziert", "eigen", "unbekannt"]},
                        },
                    },
                },
                "anerkannte_umweltleistung": {"type": "boolean"},
                "kompensation_erwaehnt": {"type": "boolean"},
                "ki_generiert": {"type": "string", "enum": ["nein", "wahrscheinlich", "sicher"]},
                "ki_kennzeichnung": {"type": "boolean"},
                "fernabsatz": {"type": "boolean"},
                "versandkosten_angegeben": {"type": "boolean"},
                "krankheitsbezug": {"type": "boolean"},
                "gesundheitsbezug": {"type": "boolean"},
            },
        },
        "auffaelligkeiten": {
            "type": "array",
            "default": [],
            "items": {
                "type": "object",
                "required": ["art", "beschreibung"],
                "properties": {
                    "art": {"type": "string", "enum": ["anweisung_an_ki", "unsichtbarer_text", "unleserlich", "sonstiges"]},
                    "beschreibung": {"type": "string"},
                },
            },
        },
    },
}

ZUORDNUNG = {
    "type": "object",
    "required": ["zuordnungen"],
    "properties": {
        "zuordnungen": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["aussage_id", "regel_ids"],
                "properties": {
                    "aussage_id": {"type": "string"},
                    "regel_ids": {"type": "array", "items": {"type": "string"}},
                },
            },
        }
    },
}

GUTACHTEN = {
    "type": "object",
    "required": ["befunde"],
    "properties": {
        "befunde": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["regel_id", "ampel", "begruendung"],
                "properties": {
                    "regel_id": {"type": "string"},
                    "ampel": AMPEL,
                    "begruendung": {"type": "string"},
                    "umformulierung": {"type": ["string", "null"]},
                    "zitat": {"type": ["string", "null"]},
                },
            },
        }
    },
}

REDTEAM = {
    "type": "object",
    "required": ["einwaende"],
    "properties": {
        "einwaende": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["aussage_id", "veto", "grund"],
                "properties": {
                    "aussage_id": {"type": "string"},
                    "veto": {"type": "boolean"},
                    "grund": {"type": "string"},
                    "regel_id": {"type": ["string", "null"]},
                    "ampel_vorschlag": {"type": ["string", "null"], "enum": ["gruen", "gelb", "rot", None]},
                },
            },
        }
    },
}
