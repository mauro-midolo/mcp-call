from prompt import chiave, costruisci_istruzioni, costruisci_strumenti, elenco_dati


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


def test_istruzioni_contengono_obiettivo_e_cliente():
    testo = costruisci_istruzioni(
        {"destinatario": "Trattoria", "obiettivo": "Prenotare per 4", "informazioni": "A nome Mauro"},
        ["orario"], "Mauro", "")
    assert "assistente virtuale di Mauro" in testo
    assert "Prenotare per 4" in testo and "Trattoria" in testo and "- orario" in testo
    assert "Non accettare pagamenti" in testo
