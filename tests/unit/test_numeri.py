import pytest

from numeri import NumeroNonValido, RegoleNumeri, normalizza


# --- regole predefinite: linea italiana, solo fissi e cellulari italiani (come prima)

@pytest.mark.parametrize("ingresso, atteso", [
    ("051 123456", "051123456"),
    ("06-1234-5678", "0612345678"),
    ("+39 333 1234567", "3331234567"),
    ("0039 02 1234567", "021234567"),
    ("347.123.4567", "3471234567"),
])
def test_numeri_validi(ingresso, atteso):
    assert normalizza(ingresso) == atteso


@pytest.mark.parametrize("ingresso", [
    "", "   ", None,
    "+44 20 7946 0000",   # estero
    "112", "113", "118",  # emergenza
    "899 123456",         # a pagamento
    "800 123456",         # numero verde (non tra i tipi predefiniti)
    "4242",               # servizi
    "33312",              # cellulare troppo corto
    "0123",               # fisso troppo corto
    "chiamami",           # non è un numero
])
def test_numeri_rifiutati(ingresso):
    with pytest.raises(NumeroNonValido):
        normalizza(ingresso)


def test_messaggi_spiegano_il_motivo():
    with pytest.raises(NumeroNonValido, match="paesi_consentiti"):
        normalizza("+44 20 7946 0000")
    with pytest.raises(NumeroNonValido, match="tipi_consentiti"):
        normalizza("800 123456")
    with pytest.raises(NumeroNonValido, match="tariffa maggiorata"):
        normalizza("899 123456")
    with pytest.raises(NumeroNonValido, match="emergenza"):
        normalizza("112")


# --- regole configurate

def test_estero_consentito_si_compone_con_il_prefisso_internazionale():
    r = RegoleNumeri("IT", ["IT", "GB", "+1"], ["fisso", "cellulare"])
    assert normalizza("+44 20 7946 0000", r) == "00442079460000"
    assert normalizza("+44 7911 123456", r) == "00447911123456"    # +44 anche per Guernsey
    assert normalizza("+1 212 555 0123", r) == "0012125550123"     # fisso o cellulare (USA)
    assert normalizza("051 123456", r) == "051123456"
    with pytest.raises(NumeroNonValido):
        normalizza("+33 1 42 68 53 00", r)                         # Francia non consentita


def test_numero_verde_se_consentito_ma_mai_tariffa_maggiorata():
    r = RegoleNumeri("IT", ["IT"], ["fisso", "cellulare", "numero_verde"])
    assert normalizza("800 123456", r) == "800123456"
    with pytest.raises(NumeroNonValido):
        normalizza("899 123456", r)


def test_linea_in_un_altro_paese():
    r = RegoleNumeri("GB", ["GB"], ["fisso", "cellulare"])
    assert normalizza("020 7946 0000", r) == "02079460000"          # senza prefisso = Regno Unito
    assert normalizza("+44 20 7946 0000", r) == "02079460000"
    with pytest.raises(NumeroNonValido, match="emergenza"):
        normalizza("999", r)
    with pytest.raises(NumeroNonValido):
        normalizza("+39 333 1234567", r)


def test_opzioni_sbagliate_segnalate():
    r = RegoleNumeri("it", ["IT", "Italia", "+41"], [])
    assert r.paese == "IT" and r.prefissi == {39, 41}
    avvisi = r.problemi()
    assert any("Italia" in a for a in avvisi) and any("tipi_consentiti" in a for a in avvisi)


def test_stesso_numero_in_formati_diversi():
    from numeri import stesso_numero
    assert stesso_numero("+39 340 931 5196", "3409315196")
    assert stesso_numero("0039 051 123456", "051-123456")
    assert not stesso_numero("051 123456", "51123456")      # lo zero iniziale conta
    assert not stesso_numero("3409315196", "")
    assert not stesso_numero("3409315196", "3409315197")
