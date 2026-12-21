"""Normalizzazione e controllo dei numeri di telefono, per qualunque paese.

Le regole si scelgono nelle opzioni dell'app:
- paese: il paese della linea (i numeri scritti senza prefisso sono di questo paese);
- paesi_consentiti: i paesi che si possono chiamare, ognuno eventualmente con i suoi
  tipi (es. "IT" e "GB:fisso");
- tipi_consentiti: i tipi per i paesi scritti senza tipi (fisso, cellulare,
  numero_verde, costo_condiviso, voip).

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
class Regola:
    """Una voce di paesi_consentiti: un paese (GB) o un prefisso intero (+44), con i suoi tipi."""
    testo: str
    regione: str = ""          # "GB": solo il Regno Unito, non Guernsey o Jersey
    prefisso: int = 0          # +44: tutti i paesi con quel prefisso
    tipi: set = field(default_factory=set)

    def vale_per(self, n) -> bool:
        if self.regione:
            return phonenumbers.region_code_for_number(n) == self.regione
        return n.country_code == self.prefisso

    def descrizione(self) -> str:
        chi = self.regione or f"+{self.prefisso}"
        return f"{chi} ({', '.join(sorted(self.tipi)) or 'nessun tipo'})"


def _leggi_regola(voce: str, tipi_predefiniti: set) -> Regola | None:
    """'IT' -> tipi predefiniti; 'GB:fisso' oppure 'GB: fisso, cellulare' -> solo quei tipi."""
    testo = str(voce or "").strip()
    paese, _, tipi = testo.partition(":")
    paese = paese.strip().upper()
    insieme = ({t.strip().lower() for t in tipi.split(",") if t.strip()} & TIPI_VALIDI
               if tipi.strip() else set(tipi_predefiniti))
    if paese.startswith("+") and paese[1:].isdigit():
        if phonenumbers.region_code_for_country_code(int(paese[1:])) == "ZZ":
            return None
        return Regola(testo, prefisso=int(paese[1:]), tipi=insieme)
    if phonenumbers.country_code_for_region(paese):
        return Regola(testo, regione=paese, tipi=insieme)
    return None


@dataclass
class RegoleNumeri:
    paese: str = "IT"
    paesi_consentiti: list[str] = field(default_factory=lambda: ["IT"])
    tipi_consentiti: list[str] = field(default_factory=lambda: ["fisso", "cellulare"])

    def __post_init__(self):
        self.paese_scritto = self.paese
        self.paese = _paese(self.paese) or "IT"
        self.tipi = {t.strip().lower() for t in (self.tipi_consentiti or []) if t} & TIPI_VALIDI
        voci = self.paesi_consentiti or [self.paese]
        self.regole = [r for r in (_leggi_regola(v, self.tipi) for v in voci) if r]
        self.prefissi = {r.prefisso or phonenumbers.country_code_for_region(r.regione) for r in self.regole}

    def descrizione(self) -> str:
        return "; ".join(r.descrizione() for r in self.regole) or "nessuno"

    def problemi(self) -> list[str]:
        """Opzioni che non hanno senso, da segnalare nel log all'avvio."""
        avvisi = []
        if not _paese(self.paese_scritto):
            avvisi.append(f"paese: non riconosco {self.paese_scritto!r}, uso IT")
        sconosciuti = [str(v) for v in self.paesi_consentiti or [] if not _leggi_regola(v, self.tipi)]
        if sconosciuti:
            avvisi.append(f"paesi_consentiti: non riconosco {', '.join(sconosciuti)} (usa i codici a due "
                          "lettere come IT, CH, GB o un prefisso come +39, eventualmente seguiti dai tipi: GB:fisso)")
        vuote = [r.testo for r in self.regole if not r.tipi]
        if vuote:
            avvisi.append(f"paesi_consentiti: nessun tipo di numero valido per {', '.join(vuote)} "
                          "(tipi possibili: fisso, cellulare, numero_verde, costo_condiviso, voip)")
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

    tipo = phonenumbers.number_type(n)
    if tipo == Tipo.PREMIUM_RATE:
        raise NumeroNonValido(f"Il numero '{numero}' è a tariffa maggiorata: non si può chiamare.")

    regione = phonenumbers.region_code_for_number(n) or f"+{n.country_code}"
    valide = [r for r in regole.regole if r.vale_per(n)]
    if not valide:
        raise NumeroNonValido(f"Il numero '{numero}' è di {regione} (+{n.country_code}), che non è tra i paesi "
                              f"consentiti ({regole.descrizione()}): vedi l'opzione paesi_consentiti.")
    tipi = set().union(*(r.tipi for r in valide))
    if not TIPI.get(tipo, set()) & tipi:
        nome = NOMI_TIPI.get(tipo) or "/".join(sorted(TIPI.get(tipo, {"di tipo sconosciuto"})))
        raise NumeroNonValido(f"Il numero '{numero}' è {nome}: per {regione} sono consentiti solo "
                              f"{', '.join(sorted(tipi)) or 'nessun tipo'} (opzioni paesi_consentiti e tipi_consentiti).")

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
