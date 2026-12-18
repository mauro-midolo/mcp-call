"""Normalizzazione e controllo dei numeri di telefono.

Per sicurezza sono ammessi solo numeri italiani fissi (iniziano con 0) o
cellulari (iniziano con 3). Così l'assistente non può chiamare numeri esteri,
numeri a pagamento (89x, 4xx...) o numeri di emergenza.
"""
import re


class NumeroNonValido(ValueError):
    pass


def normalizza(numero: str) -> str:
    if not numero or not str(numero).strip():
        raise NumeroNonValido("Numero di telefono mancante.")
    testo = str(numero).strip()
    con_piu = testo.startswith("+")
    cifre = re.sub(r"\D", "", testo)

    if con_piu:
        if not cifre.startswith("39"):
            raise NumeroNonValido("Sono ammessi solo numeri italiani (+39).")
        cifre = cifre[2:]
    elif cifre.startswith("0039"):
        cifre = cifre[4:]

    if re.fullmatch(r"0\d{5,10}", cifre) or re.fullmatch(r"3\d{8,9}", cifre):
        return cifre
    raise NumeroNonValido(
        f"Il numero '{numero}' non è un numero fisso o cellulare italiano valido."
    )
