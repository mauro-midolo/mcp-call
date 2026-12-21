"""Tutti i file YAML dell'app devono essere validi (HA li scarta in silenzio)."""
from pathlib import Path

import pytest
import yaml

RADICE = Path(__file__).resolve().parents[2] / "telefonista_ai"
FILE = sorted(RADICE.rglob("*.yaml"))


@pytest.mark.parametrize("percorso", FILE, ids=lambda p: str(p.relative_to(RADICE)))
def test_yaml_valido(percorso):
    assert isinstance(yaml.safe_load(percorso.read_text(encoding="utf-8")), dict)


def test_traduzioni_coprono_le_opzioni():
    opzioni = set(yaml.safe_load((RADICE / "config.yaml").read_text())["options"])
    for lingua in ("it", "en"):
        tradotte = yaml.safe_load((RADICE / "translations" / f"{lingua}.yaml").read_text())
        assert opzioni <= set(tradotte["configuration"]), lingua
