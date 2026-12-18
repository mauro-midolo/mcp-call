from main import come_testo


def test_testo_accetta_valori_qualsiasi():
    assert come_testo(None, 10) == ""
    assert come_testo("  ciao  ", 10) == "ciao"
    assert come_testo(["a", "b", None], 10) == "a\nb"
    assert come_testo({"nome": "Mauro"}, 50) == "nome: Mauro"
    assert come_testo(42, 10) == "42"
    assert come_testo("x" * 100, 5) == "xxxxx"
