"""Server MCP minimale (Streamable HTTP, risposte JSON, senza stato).

Espone due strumenti a Muse (o a qualunque client MCP):
- telefona: avvia una telefonata per un compito qualsiasi;
- esito_telefonata: restituisce l'esito (aspetta fino a 55 secondi se è ancora in corso).
"""
import hmac
import json
import logging

from aiohttp import web

log = logging.getLogger("telefonista.mcp")

VERSIONI = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
VERSIONE_SERVER = "0.6.2"
# Percorso con il nome del servizio, sulla porta dedicata (mai sul percorso principale di Home Assistant).
PERCORSO = "/telefonista-ai/mcp"

ISTRUZIONI = (
    "Questo server fa telefonare un assistente vocale dalla linea fissa di casa. "
    "Usa 'telefona' con un obiettivo chiaro, le informazioni che l'assistente può dire e i dati da "
    "riportare. La telefonata dura qualche minuto: 'telefona' risponde subito con un call_id, poi "
    "chiama 'esito_telefonata' finché lo stato non è più 'in_corso'. Una telefonata alla volta; "
    "i paesi e i tipi di numero chiamabili li decide il proprietario nelle opzioni (se un numero "
    "non è ammesso, l'errore lo spiega)."
)

STRUMENTI = [
    {
        "name": "telefona",
        "title": "Telefonata con assistente vocale",
        "description": (
            "Fa una telefonata dalla linea fissa di casa: un assistente vocale parla con la persona "
            "che risponde per raggiungere l'obiettivo, poi restituisce un esito con i dati richiesti. "
            "Esempi: prenotare un tavolo, chiedere un preventivo o un'informazione, spostare un "
            "appuntamento. Risponde subito con un call_id: per il risultato usa esito_telefonata."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "numero": {"type": "string",
                           "description": ("Numero da chiamare. Con il prefisso internazionale (es. +44 20 7946 0000) "
                                           "o, per il paese della linea, anche senza (es. 051 123456).")},
                "destinatario": {"type": "string",
                                 "description": "Chi si chiama (es. 'Ristorante Da Mario')."},
                "obiettivo": {"type": "string", "description": (
                    "Cosa deve ottenere l'assistente, con i limiti da rispettare. Es.: 'Prenotare un "
                    "tavolo per 4 persone sabato 20 dicembre alle 20:30; vanno bene orari tra le 20 e "
                    "le 21:30, altrimenti non prenotare.'")},
                "informazioni": {"type": "string", "description": (
                    "Informazioni che l'assistente può usare o dire: nome per la prenotazione, "
                    "preferenze, contesto, cose da non accettare.")},
                "lingua": {"type": "string", "description": (
                    "Lingua in cui parlare con chi risponde: 'it' (predefinita), 'en', 'fr', 'de', 'es'... "
                    "L'esito resta in italiano.")},
                "dati_da_raccogliere": {"type": "array", "items": {"type": "string"}, "description": (
                    "Cosa scoprire e riportare. Ogni voce diventa un campo dell'esito "
                    "(es. ['orario confermato', 'serve una caparra?', 'nome di chi ha risposto']).")},
            },
            "required": ["numero", "obiettivo"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": True},
    },
    {
        "name": "esito_telefonata",
        "title": "Esito di una telefonata",
        "description": (
            "Restituisce lo stato e l'esito di una telefonata fatta con 'telefona': obiettivo "
            "raggiunto sì/no, riassunto, i dati raccolti e la trascrizione. Se la telefonata è ancora "
            "in corso aspetta fino a 'attendi_secondi' prima di rispondere; se lo stato è ancora "
            "'in_corso', chiamalo di nuovo."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "call_id": {"type": "string",
                            "description": "Il call_id restituito da 'telefona'. Se manca: l'ultima telefonata."},
                "attendi_secondi": {"type": "integer", "minimum": 0, "maximum": 55, "default": 45,
                                    "description": "Quanto aspettare la fine della telefonata (massimo 55)."},
            },
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
]


class ServerMCP:
    def __init__(self, servizio, token: str):
        self.servizio = servizio
        self.token = token

    def _autorizzato(self, request: web.Request) -> bool:
        atteso = f"Bearer {self.token}".encode()
        ricevuto = request.headers.get("Authorization", "").encode()
        return hmac.compare_digest(atteso, ricevuto)

    async def gestisci(self, request: web.Request) -> web.StreamResponse:
        if not self._autorizzato(request):
            return web.json_response({"error": "unauthorized"}, status=401,
                                     headers={"WWW-Authenticate": "Bearer"})
        if request.method != "POST":
            return web.Response(status=405, headers={"Allow": "POST"})
        try:
            corpo = await request.json()
        except Exception:  # noqa: BLE001
            return web.json_response(_errore(None, -32700, "JSON non valido"), status=400)

        lotto = isinstance(corpo, list)
        messaggi = corpo if lotto else [corpo]
        risposte = []
        for msg in messaggi:
            if not isinstance(msg, dict) or "method" not in msg:
                if isinstance(msg, dict) and ("result" in msg or "error" in msg):
                    continue  # risposta del client a una nostra richiesta: non ne facciamo
                risposte.append(_errore(None, -32600, "Richiesta non valida"))
                continue
            if "id" not in msg:
                continue  # notifica
            risposte.append(await self._richiesta(msg))
        if not risposte:
            return web.Response(status=202)
        return web.json_response(risposte if lotto else risposte[0],
                                 dumps=lambda o: json.dumps(o, ensure_ascii=False))

    async def _richiesta(self, msg: dict) -> dict:
        id_, metodo, parametri = msg.get("id"), msg.get("method"), msg.get("params") or {}
        try:
            if metodo == "initialize":
                richiesta = parametri.get("protocolVersion")
                return _ok(id_, {
                    "protocolVersion": richiesta if richiesta in VERSIONI else VERSIONI[1],
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "telefonista-ai", "title": "Telefonista AI",
                                   "version": VERSIONE_SERVER},
                    "instructions": ISTRUZIONI,
                })
            if metodo == "ping":
                return _ok(id_, {})
            if metodo == "tools/list":
                return _ok(id_, {"tools": STRUMENTI})
            if metodo == "tools/call":
                return _ok(id_, await self._strumento(parametri.get("name"), parametri.get("arguments") or {}))
            if metodo in ("resources/list", "prompts/list"):
                return _ok(id_, {metodo.split("/")[0]: []})
            return _errore(id_, -32601, f"Metodo non supportato: {metodo}")
        except Exception as e:  # noqa: BLE001
            log.exception("Errore MCP su %s", metodo)
            return _errore(id_, -32603, str(e))

    async def _strumento(self, nome: str, argomenti: dict) -> dict:
        if nome == "telefona":
            dati = {k: argomenti.get(k) for k in
                    ("numero", "destinatario", "obiettivo", "informazioni", "lingua", "dati_da_raccogliere")}
            log.info("MCP: richiesta telefonata a %s (%s)", dati.get("numero"), dati.get("destinatario"))
            stato_http, risultato = await self.servizio.nuova_chiamata(dati)
            return _risultato(risultato, errore=stato_http != 200)
        if nome == "esito_telefonata":
            call_id = str(argomenti.get("call_id") or "ultima")
            try:
                attendi = max(0, min(int(argomenti.get("attendi_secondi", 45)), 55))
            except (TypeError, ValueError):
                attendi = 45
            risultato = await self.servizio.attendi_esito(call_id, attendi)
            if risultato is None:
                return _risultato({"errore": "Telefonata non trovata."}, errore=True)
            return _risultato(risultato)
        return _risultato({"errore": f"Strumento sconosciuto: {nome}"}, errore=True)


def _risultato(dati: dict, errore: bool = False) -> dict:
    return {
        "content": [{"type": "text", "text": json.dumps(dati, ensure_ascii=False, indent=1)}],
        "structuredContent": dati,
        "isError": errore,
    }


def _ok(id_, risultato: dict) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "result": risultato}


def _errore(id_, codice: int, messaggio: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": codice, "message": messaggio}}


def crea_app(servizio, token: str) -> web.Application:
    server = ServerMCP(servizio, token)
    app = web.Application()
    app.router.add_route("*", PERCORSO, server.gestisci)
    app.router.add_route("*", PERCORSO + "/", server.gestisci)
    return app
