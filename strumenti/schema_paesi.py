"""Genera nello schema di config.yaml i controlli sui paesi, dai dati di phonenumbers.

Home Assistant controlla le opzioni quando si preme Salva: con questo schema
- `paese` è un menu a tendina con i codici di paese validi;
- ogni voce di `paesi_consentiti` deve essere un codice di paese o un prefisso
  internazionale esistenti, eventualmente seguiti dai tipi (GB:fisso).

Uso (dopo aver aggiornato phonenumbers):  python strumenti/schema_paesi.py
"""
import re
import sys
from pathlib import Path

import phonenumbers

CONFIG = Path(__file__).resolve().parents[1] / "telefonista_ai" / "config.yaml"
TIPI = ("fisso", "cellulare", "numero_verde", "costo_condiviso", "voip")


def regioni() -> list[str]:
    return sorted(phonenumbers.SUPPORTED_REGIONS)


def schema_paese() -> str:
    return f"list({'|'.join(regioni())})"


def regex_paesi_consentiti() -> str:
    prefissi = "|".join(str(c) for c in sorted(phonenumbers.COUNTRY_CODE_TO_REGION_CODE))
    tipi = "|".join(TIPI)
    return (rf"(?i)^\s*(?:{'|'.join(regioni())}|\+(?:{prefissi}))"
            rf"\s*(?::\s*(?:{tipi})(?:\s*,\s*(?:{tipi}))*\s*)?$")


def schema_paesi_consentiti() -> str:
    return f"match({regex_paesi_consentiti()})"


def aggiorna(testo: str) -> str:
    testo = re.sub(r"(?m)^(  paese: ).*$", lambda m: m.group(1) + schema_paese(), testo, count=1)
    testo = re.sub(r"(?m)^(  paesi_consentiti:\n    - ).*$",
                   lambda m: m.group(1) + "'" + schema_paesi_consentiti() + "'", testo, count=1)
    return testo


if __name__ == "__main__":
    vecchio = CONFIG.read_text(encoding="utf-8")
    schema_da = vecchio.index("\nschema:")
    nuovo = vecchio[:schema_da] + aggiorna(vecchio[schema_da:])
    CONFIG.write_text(nuovo, encoding="utf-8")
    print("config.yaml aggiornato" if nuovo != vecchio else "config.yaml già aggiornato", file=sys.stderr)
