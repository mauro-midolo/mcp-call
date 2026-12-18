from datetime import datetime
from zoneinfo import ZoneInfo

from prompt import (chiave, costruisci_istruzioni, costruisci_strumenti, descrivi_adesso, elenco_dati,
                    fuso_orario)


def test_elenco_dati_da_testo_e_lista():
    assert elenco_dati("orario; caparra,\n nome") == ["orario", "caparra", "nome"]
    assert elenco_dati(["Orario", "orario", " - nome"]) == ["Orario", "nome"]
    assert elenco_dati(None) == []
    assert len(elenco_dati([f"d{i}" for i in range(40)])) == 15


def test_chiavi_uniche_e_riservate():
    usate = set()
    assert chiave("Serve una caparra?", usate) == "serve_una_caparra"
    assert chiave("serve una caparra!", usate) == "serve_una_caparra_2"
    assert chiave("riassunto", usate) == "dato_riassunto"
    assert chiave("2 persone", usate) == "d_2_persone"
    assert chiave("???", usate) == "dato"


def test_strumenti_hanno_un_campo_per_dato():
    strumenti, mappa = costruisci_strumenti(["orario confermato", "città"])
    salva = strumenti[0].function_declarations[0]
    assert salva.name == "salva_esito"
    assert set(salva.parameters.properties) == {
        "obiettivo_raggiunto", "riassunto", "note", "orario_confermato", "citta"}
    assert mappa == {"orario_confermato": "orario confermato", "citta": "città"}
    nomi = [f.name for f in strumenti[0].function_declarations]
    assert nomi == ["salva_esito", "premi_tasti", "termina_chiamata"]
    assert strumenti[0].function_declarations[1].parameters.required == ["tasti"]


def test_istruzioni_contengono_obiettivo_e_cliente():
    testo = costruisci_istruzioni(
        {"destinatario": "Trattoria", "obiettivo": "Prenotare per 4", "informazioni": "A nome Mauro"},
        ["orario"], "Mauro", "")
    assert "assistente virtuale di Mauro" in testo
    assert "Prenotare per 4" in testo and "Trattoria" in testo and "- orario" in testo
    assert "Non accettare pagamenti" in testo


def test_data_in_italiano():
    adesso = datetime(2026, 12, 18, 15, 30, tzinfo=ZoneInfo("Europe/Rome"))
    assert descrivi_adesso(adesso) == "venerdì 18 dicembre 2026, ore 15:30"
    assert descrivi_adesso(datetime(2027, 3, 7, 9, 5)) == "domenica 7 marzo 2027, ore 09:05"


def test_fuso_da_tz_o_italiano(monkeypatch):
    monkeypatch.setenv("TZ", "America/New_York")
    assert str(fuso_orario()) == "America/New_York"
    monkeypatch.setenv("TZ", "Non/Esiste")
    assert str(fuso_orario()) == "Europe/Rome"
    monkeypatch.delenv("TZ")
    assert str(fuso_orario()) == "Europe/Rome"


def test_istruzioni_con_data_menu_e_attesa():
    testo = costruisci_istruzioni({"obiettivo": "Prenotare"}, [], "Mauro", "",
                                  adesso=datetime(2026, 12, 18, 15, 30))
    assert "Oggi è venerdì 18 dicembre 2026, ore 15:30" in testo
    assert "premi_tasti" in testo and "musica" in testo


def test_istruzioni_senza_riepiloghi_meccanici():
    testo = costruisci_istruzioni({"obiettivo": "Prenotare"}, [], "Mauro", "")
    assert "ripeti i dati importanti" not in testo
    assert "Non fare riepiloghi" in testo
    assert "conferma in modo esplicito" in testo


def test_numero_dettato_a_gruppi():
    from prompt import gruppi_numero, numero_da_dettare
    assert gruppi_numero("3409315196") == ["340", "931", "5196"]
    assert gruppi_numero("+39 340 931 5196") == ["+39", "340", "931", "5196"]
    assert gruppi_numero("051 1234567") == ["051", "123", "4567"]
    assert gruppi_numero("051123456") == ["051", "123", "456"]
    assert numero_da_dettare("3409315196") == "tre, quattro, zero... nove, tre, uno... cinque, uno, nove, sei"
    testo = costruisci_istruzioni({"obiettivo": "x"}, [], "Mauro", "3409315196")
    assert "340 931 5196" in testo and "tre, quattro, zero..." in testo
    assert "una cifra alla volta" in testo
