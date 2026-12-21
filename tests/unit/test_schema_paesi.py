"""Lo schema di config.yaml fa controllare a Home Assistant paese e paesi_consentiti al salvataggio."""
import re
import sys
from pathlib import Path

import phonenumbers
import pytest
import yaml

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "strumenti"))
import schema_paesi  # noqa: E402

from numeri import _leggi_regola  # noqa: E402

CONFIG = yaml.safe_load((RADICE / "telefonista_ai" / "config.yaml").read_text(encoding="utf-8"))

# Come il Supervisor di Home Assistant legge un elemento dello schema (supervisor/addons/options.py)
ELEMENTO = re.compile(r"^(?:|bool|email|url|port|str(?:\((?P<s_min>\d+)?,(?P<s_max>\d+)?\))?"
                      r"|password(?:\((?P<p_min>\d+)?,(?P<p_max>\d+)?\))?"
                      r"|int(?:\((?P<i_min>\d+)?,(?P<i_max>\d+)?\))?"
                      r"|match\((?P<match>.*)\)|list\((?P<list>.+)\))\??$")


def _schema(nome):
    valore = CONFIG["schema"][nome]
    return ELEMENTO.match(valore[0] if isinstance(valore, list) else valore)


def accettato(voce: str) -> bool:
    return re.match(_schema("paesi_consentiti").group("match"), str(voce)) is not None


def test_schema_generato_aggiornato():
    """Se fallisce: python strumenti/schema_paesi.py"""
    assert CONFIG["schema"]["paese"] == schema_paesi.schema_paese()
    assert CONFIG["schema"]["paesi_consentiti"] == [schema_paesi.schema_paesi_consentiti()]


def test_paese_menu_a_tendina():
    codici = _schema("paese").group("list").split("|")
    assert CONFIG["options"]["paese"] in codici
    assert {"IT", "GB", "US", "CH", "DE"} <= set(codici)
    assert set(codici) <= phonenumbers.SUPPORTED_REGIONS
    assert "UK" not in codici


@pytest.mark.parametrize("voce", ["IT", "GB:fisso", "gb : Fisso", "GB: fisso, cellulare", "+44", "+1:fisso",
                                  "US:fisso,cellulare,numero_verde", " CH ", "IT:voip"])
def test_voci_accettate(voce):
    assert accettato(voce)
    regola = _leggi_regola(voce, {"fisso"})
    assert regola is not None and regola.tipi


@pytest.mark.parametrize("voce", ["UK", "UK:fisso", "Inghilterra", "GB:fissi", "GB:", "GB fisso", "+999", "+0",
                                  "IT,GB", "GB:fisso;cellulare", "", "ITA", "+39 0"])
def test_voci_rifiutate(voce):
    assert not accettato(voce)


def test_opzioni_predefinite_valide():
    assert all(accettato(v) for v in CONFIG["options"]["paesi_consentiti"])
