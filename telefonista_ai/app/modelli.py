"""Scelta del modello Gemini Live.

Google rinomina e ritira spesso i modelli Live. Invece di fidarci di un nome
scritto a mano, chiediamo all'API (con la chiave dell'utente) quali modelli
supportano il Live API e proviamo quelli, in ordine di preferenza, finché
uno accetta la connessione.
"""
import asyncio
import logging
import re
import time

log = logging.getLogger("telefonista.modelli")

AUTO = "auto"
METODO_LIVE = "bidiGenerateContent"
VALIDITA_ELENCO = 6 * 3600       # secondi prima di richiedere di nuovo l'elenco a Google
TIMEOUT_ELENCO = 15              # secondi massimi per la richiesta dell'elenco

# Nomi noti, dal più preferito. Si usano solo se compaiono nell'elenco dell'API
# (oppure, se l'elenco non è disponibile, come ultimo tentativo alla cieca).
PREFERITI = [
    "gemini-live-1",
    "gemini-4-live",
    "gemini-3.8-live",
    "gemini-2.5-flash-native-audio-latest",
    "gemini-2.5-flash-native-audio-preview-12-2025",
    "gemini-2.5-flash-native-audio-preview-09-2025",
    "gemini-live-2.5-flash-preview",
    "gemini-2.0-flash-live-001",
]
# Modelli Live che non servono per una telefonata normale
ESCLUSI = ("translate", "transcribe", "robotics", "tts", "embedding", "image", "video")


# google-genai 3.x usa di default l'API "v1", dove il WebSocket del Live API non
# esiste (risponde HTTP 404) e i modelli non dichiarano bidiGenerateContent.
VERSIONE_API = "v1beta"


def nuovo_client(chiave: str):
    from google import genai
    from google.genai import types
    return genai.Client(api_key=chiave, http_options=types.HttpOptions(api_version=VERSIONE_API))


def nome_breve(nome: str) -> str:
    return nome.split("/")[-1].strip()


def _chiave_ordinamento(nome: str) -> tuple:
    if nome in PREFERITI:
        return (0, PREFERITI.index(nome), "")
    anteprima = "preview" in nome or "exp" in nome
    voce = 0 if "native-audio" in nome or "live" in nome else 1
    numeri = tuple(-int(n) for n in re.findall(r"\d+", nome))  # versioni più recenti prima
    return (1, voce, anteprima, numeri, nome)


def ordina(nomi) -> list[str]:
    unici = {nome_breve(n) for n in nomi if n}
    adatti = [n for n in unici if not any(e in n for e in ESCLUSI)]
    return sorted(adatti, key=_chiave_ordinamento)


def errore_di_modello(e: BaseException) -> bool:
    """True se l'errore dipende dal modello scelto (allora ha senso provarne un altro)."""
    testo = str(e).lower()
    if "api key" in testo or "api_key" in testo or "401" in testo:
        return False  # chiave sbagliata: nessun modello funzionerà
    return any(s in testo for s in (
        "404", "not found", "not supported", "unsupported", "is not available",
        "1008", "403", "permission", "429", "quota", "resource_exhausted", "free tier"))


async def elenca_modelli_live(client) -> list[str]:
    """Nomi dei modelli che supportano il Live API per questa chiave."""
    trovati = []
    async for m in await client.aio.models.list(config={"page_size": 200}):
        if METODO_LIVE in (m.supported_actions or []):
            trovati.append(m.name or "")
    return ordina(trovati)


class SceltaModello:
    def __init__(self, configurato: str):
        configurato = (configurato or "").strip()
        self.configurato = configurato if configurato.lower() != AUTO else ""
        self.disponibili: list[str] = []
        self.funzionante: str | None = None
        self._aggiornato = 0.0
        self._lock = asyncio.Lock()

    async def aggiorna(self, client, forza: bool = False) -> None:
        async with self._lock:
            if not forza and self.disponibili and time.monotonic() - self._aggiornato < VALIDITA_ELENCO:
                return
            try:
                elenco = await asyncio.wait_for(elenca_modelli_live(client), TIMEOUT_ELENCO)
            except Exception as e:  # noqa: BLE001
                log.warning("Non riesco a leggere da Google l'elenco dei modelli Live (%s): "
                            "uso %s", str(e)[:200], self.configurato or "i nomi noti")
                return
            self._aggiornato = time.monotonic()
            if not elenco:
                log.warning("Google non elenca nessun modello Live per questa chiave: "
                            "provo %s", self.configurato or "i nomi noti")
            elif elenco != self.disponibili:
                log.info("Modelli Gemini Live disponibili con la tua chiave: %s", ", ".join(elenco))
            self.disponibili = elenco
            if self.configurato and elenco and self.configurato not in elenco:
                log.warning("Il modello '%s' (opzione gemini_modello) non è tra quelli disponibili: "
                            "userò %s. Metti gemini_modello: auto per non vedere più questo avviso.",
                            self.configurato, elenco[0])

    def candidati(self) -> list[str]:
        """Modelli da provare, in ordine."""
        ordine: list[str] = []
        if self.funzionante:
            ordine.append(self.funzionante)
        if self.configurato and (not self.disponibili or self.configurato in self.disponibili):
            ordine.append(self.configurato)
        ordine += self.disponibili or PREFERITI
        visti: set[str] = set()
        return [m for m in ordine if not (m in visti or visti.add(m))]

    def segna_funzionante(self, modello: str) -> None:
        if modello != self.funzionante:
            log.info("Uso il modello Gemini Live: %s", modello)
        self.funzionante = modello

    def segna_rifiutato(self, modello: str) -> None:
        if modello == self.funzionante:
            self.funzionante = None
