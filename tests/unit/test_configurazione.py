import json

import configurazione


def opzioni(tmp_path, **extra):
    dati = {"sip_utente": "telefonistaai", "sip_password": "pa;ss\\word",
            "gemini_api_key": "k", "token_api": "x" * 32, **extra}
    percorso = tmp_path / "options.json"
    percorso.write_text(json.dumps(dati))
    configurazione.OPZIONI_PATH = str(percorso)
    return configurazione.carica_opzioni()


def test_controlla_opzioni_mancanti(tmp_path):
    o = opzioni(tmp_path, sip_password="", token_api="corto")
    errori = configurazione.controlla(o)
    assert any("sip_password" in e for e in errori)
    assert any("token_api" in e for e in errori)
    assert configurazione.controlla(opzioni(tmp_path)) == []


def test_config_asterisk_scritta_e_protetta(tmp_path, monkeypatch):
    o = opzioni(tmp_path, porta_sip=5071, porta_api=8199)
    monkeypatch.setattr(configurazione, "ASTERISK_DIR", str(tmp_path / "etc"))
    segreto = configurazione.scrivi_config_asterisk(o, "192.168.0.1", "192.168.0.10")
    etc = tmp_path / "etc"
    pjsip = (etc / "pjsip.conf").read_text()
    assert "bind = 192.168.0.10:5071" in pjsip
    assert "password = pa\\;ss\\\\word" in pjsip  # ';' e '\\' protetti
    assert "client_uri = sip:telefonistaai@192.168.0.1" in pjsip
    assert segreto in (etc / "manager.conf").read_text()
    assert "bindaddr = 127.0.0.1" in (etc / "manager.conf").read_text()
    assert "127.0.0.1:8199/asterisk/fine" in (etc / "extensions.conf").read_text()
    assert (etc / "pjsip.conf").stat().st_mode & 0o777 == 0o600
