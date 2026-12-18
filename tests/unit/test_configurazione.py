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


def test_asterisk_silenzioso_tranne_in_debug(tmp_path, monkeypatch):
    monkeypatch.setattr(configurazione, "ASTERISK_DIR", str(tmp_path / "etc"))
    configurazione.scrivi_config_asterisk(opzioni(tmp_path), "192.168.0.1", "192.168.0.10")
    etc = tmp_path / "etc"
    assert "verbose = 0" in (etc / "asterisk.conf").read_text()
    assert "verbose" not in (etc / "logger.conf").read_text().split("console =>")[1]
    moduli = (etc / "modules.conf").read_text()
    assert "autoload = no" in moduli
    for m in ("chan_pjsip", "res_pjsip_outbound_registration", "app_audiosocket", "app_senddtmf", "app_dial"):
        assert f"load => {m}.so" in moduli
    assert "enable = no" in (etc / "cdr.conf").read_text()

    configurazione.scrivi_config_asterisk(opzioni(tmp_path, livello_log="debug"), "192.168.0.1", "192.168.0.10")
    assert "verbose = 3" in (etc / "asterisk.conf").read_text()
    assert "verbose" in (etc / "logger.conf").read_text()
