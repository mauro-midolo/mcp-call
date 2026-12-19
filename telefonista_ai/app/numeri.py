"""Normalizzazione e controllo dei numeri di telefono, per qualunque paese.

Le regole si scelgono nelle opzioni dell'app:
- paese: il paese della linea (i numeri scritti senza prefisso sono di questo paese);
- paesi_consentiti: i paesi che si possono chiamare;
- tipi_consentiti: fisso, cellulare, numero_verde, costo_condiviso, voip.

Restano sempre vietati, qualunque cosa dicano le opzioni, i numeri di emergenza,
quelli a tariffa maggiorata e quelli che non sono numeri validi.
La validazione usa libphonenumber (la libreria di Google usata da Android).
"""
from dataclasses import dataclass, field

import phonenumbers
from phonenumbers import PhoneNumberType as Tipo
from phonenumbers import shortnumberinfo

TIPI = {
    Tipo.FIXED_LINE: {"fisso"},
    Tipo.MOBILE: {"cellulare"},
    Tipo.FIXED_LINE_OR_MOBILE: {"fisso", "cellulare"},
    Tipo.TOLL_FREE: {"numero_verde"},
    Tipo.SHARED_COST: {"costo_condiviso"},
    Tipo.VOIP: {"voip"},
}
TIPI_VALIDI = {"fisso", "cellulare", "numero_verde", "costo_condiviso", "voip"}
NOMI_TIPI = {Tipo.PREMIUM_RATE: "a tariffa maggiorata", Tipo.PAGER: "un cercapersone",
             Tipo.UAN: "un numero aziendale unico", Tipo.VOICEMAIL: "una casella vocale",
             Tipo.PERSONAL_NUMBER: "un numero personale"}


class NumeroNonValido(ValueError):
    pass


def _paese(codice: str) -> str:
    """'it', 'IT', '+39', '39' -> 'IT'. Stringa vuota se non riconosciuto."""
    testo = str(codice or "").strip().upper()
    if testo.lstrip("+").isdigit():
        regione = phonenumbers.region_code_for_country_code(int(testo.lstrip("+")))
        return "" if regione == "ZZ" else regione
    return testo if phonenumbers.country_code_for_region(testo) else ""


@dataclass
class RegoleNumeri:
    paese: str = "IT"
    paesi_consentiti: list[str] = field(default_factory=lambda: ["IT"])
    tipi_consentiti: list[str] = field(default_factory=lambda: ["fisso", "cellulare"])

    def __post_init__(self):
        self.paese = _paese(self.paese) or "IT"
        # Si confronta il prefisso internazionale: +44 vale per GB e per Guernsey, Jersey...
        self.prefissi = {phonenumbers.country_code_for_region(p)
                         for p in (_paese(x) for x in self.paesi_consentiti or [self.paese]) if p}
        self.tipi = {t.strip().lower() for t in (self.tipi_consentiti or []) if t} & TIPI_VALIDI

    def problemi(self) -> list[str]:
        """Opzioni che non hanno senso, da segnalare nel log all'avvio."""
        avvisi = []
        sconosciuti = [x for x in self.paesi_consentiti or [] if not _paese(x)]
        if sconosciuti:
            avvisi.append(f"paesi_consentiti: non riconosco {', '.join(map(str, sconosciuti))} "
                          "(usa i codici a due lettere, es. IT, CH, GB, oppure +39)")
        if not self.tipi:
            avvisi.append("tipi_consentiti è vuoto: nessun numero potrà essere chiamato")
        return avvisi


def normalizza(numero: str, regole: RegoleNumeri | None = None) -> str:
    """Restituisce il numero da comporre sul FRITZ!Box: formato nazionale per il paese
    della linea (es. 051123456), con il prefisso internazionale per gli altri (es. 0044...)."""
    regole = regole or RegoleNumeri()
    if not numero or not str(numero).strip():
        raise NumeroNonValido("Numero di telefono mancante.")
    testo = str(numero).strip()

    if shortnumberinfo.is_emergency_number(testo, regole.paese):
        raise NumeroNonValido("I numeri di emergenza non si possono chiamare.")
    try:
        n = phonenumbers.parse(testo, regole.paese)
    except phonenumbers.NumberParseException:
        raise NumeroNonValido(f"'{numero}' non è un numero di telefono.") from None
    if not phonenumbers.is_valid_number(n):
        raise NumeroNonValido(f"Il numero '{numero}' non è un numero di telefono valido.")

    if n.country_code not in regole.prefissi:
        consentiti = ", ".join(f"+{p}" for p in sorted(regole.prefissi)) or "nessuno"
        raise NumeroNonValido(f"Il numero '{numero}' è del prefisso +{n.country_code}, che non è "
                              f"tra quelli consentiti ({consentiti}): vedi l'opzione paesi_consentiti.")

    tipo = phonenumbers.number_type(n)
    if tipo == Tipo.PREMIUM_RATE:
        raise NumeroNonValido(f"Il numero '{numero}' è a tariffa maggiorata: non si può chiamare.")
    if not TIPI.get(tipo, set()) & regole.tipi:
        nome = NOMI_TIPI.get(tipo) or "/".join(sorted(TIPI.get(tipo, {"di tipo sconosciuto"})))
        raise NumeroNonValido(f"Il numero '{numero}' è {nome}: non è tra i tipi consentiti "
                              f"({', '.join(sorted(regole.tipi)) or 'nessuno'}), vedi l'opzione tipi_consentiti.")

    if phonenumbers.region_code_for_number(n) == regole.paese or (
            n.country_code == phonenumbers.country_code_for_region(regole.paese)):
        composto = phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.NATIONAL)
    else:
        composto = phonenumbers.format_out_of_country_calling_number(n, regole.paese)
    return "".join(c for c in composto if c.isdigit())


def stesso_numero(a: str, b: str, paese: str = "IT") -> bool:
    """True se a e b sono lo stesso numero, scritti in qualunque formato (+39, 0039, spazi...)."""
    if not a or not b:
        return False
    try:
        na = phonenumbers.parse(str(a), _paese(paese) or "IT")
        nb = phonenumbers.parse(str(b), _paese(paese) or "IT")
    except phonenumbers.NumberParseException:
        return False
    return (na.country_code, na.national_number, na.italian_leading_zero) == \
        (nb.country_code, nb.national_number, nb.italian_leading_zero)
