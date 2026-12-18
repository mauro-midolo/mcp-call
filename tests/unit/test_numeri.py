import pytest

from numeri import NumeroNonValido, normalizza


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
    "800 123456",         # numero verde (non ammesso)
    "4242",               # servizi
    "33312",              # cellulare troppo corto
    "0123",               # fisso troppo corto
])
def test_numeri_rifiutati(ingresso):
    with pytest.raises(NumeroNonValido):
        normalizza(ingresso)
