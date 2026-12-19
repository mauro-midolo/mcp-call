"""Telefonista AI: telefonate con Gemini Live dalla linea del FRITZ!Box.

Avvia Asterisk, si collega via AMI, riceve l'audio con AudioSocket e
offre una piccola API HTTP (solo su 127.0.0.1) usata da Home Assistant.
"""
import asyncio
import hmac
import json
import logging
import os
import re
import signal
import sys
from collections import OrderedDict

import aiohttp
from aiohttp import web

import audiosocket as aso
import chiamata as modulo_chiamata
import mcp_server
from ami import AMI
from modelli import SceltaModello, nuovo_client
from configurazione import (PORTA_AMI, PORTA_AUDIOSOCKET, carica_opzioni, controlla,
                            ip_verso, risolvi_ip, scrivi_config_asterisk)
from numeri import NumeroNonValido, RegoleNumeri, normalizza, stesso_numero

log = logging.getLogger("telefonista")
STORICO_PATH = os.environ.get("STORICO_PATH", "/data/chiamate.json")
ASTERISK_BIN = os.environ.get("ASTERISK_BIN", "asterisk")
MAX_STORICO = 30
# Righe di Asterisk innocue che nel log spaventerebbero soltanto (mostrate con livello_log debug).
RIGHE_INNOCUE = (
    "The use of '_.' for an extension",             # voluto: le chiamate in arrivo squillano e basta
    "Failed to receive frame from AudioSocket",      # normale quando l'add-on chiude la chiamata
)
# Lunghezza massima dei testi ricevuti (finiscono nelle istruzioni di Gemini).
LIMITI_TESTO = {"destinatario": 200, "obiettivo": 2000, "informazioni": 4000, "lingua": 30}


def come_testo(valore, massimo: int) -> str:
    """Rende testo qualunque valore arrivi da MCP/HTTP (anche liste o numeri)."""
    if valore is None:
        return ""
    if isinstance(valore, (list, tuple)):
        valore = "\n".join(str(v) for v in valore if v is not None)
    elif isinstance(valore, dict):
        valore = "\n".join(f"{k}: {v}" for k, v in valore.items())
    return str(valore).strip()[:massimo]


class Servizio:
    def __init__(self, opz):
        self.opz = opz
        self.chiamate: "OrderedDict[str, modulo_chiamata.Chiamata]" = OrderedDict()
        self.storico: "OrderedDict[str, dict]" = OrderedDict()
        self.ami: AMI | None = None
        self.client = nuovo_client(opz.gemini_api_key)
        self.modelli = SceltaModello(opz.gemini_modello)
        self.regole_numeri = RegoleNumeri(opz.paese, opz.paesi_consentiti, opz.tipi_consentiti)
        self.asterisk: asyncio.subprocess.Process | None = None
        self.fritz_ip = ""
        self.mio_ip = ""
        self._avvio_chiamata = asyncio.Lock()  # una telefonata alla volta, anche con richieste simultanee
        self._carica_storico()

    # -------------------------------------------------------------- storico
    def _carica_storico(self) -> None:
        try:
            with open(STORICO_PATH, encoding="utf-8") as f:
                for voce in json.load(f):
                    self.storico[voce["call_id"]] = voce
        except FileNotFoundError:
            pass
        except Exception as e:  # noqa: BLE001
            log.warning("Storico non leggibile: %s", e)

    def _salva_storico(self) -> None:
        while len(self.storico) > MAX_STORICO:
            self.storico.popitem(last=False)
        try:
            with open(STORICO_PATH, "w", encoding="utf-8") as f:
                json.dump(list(self.storico.values()), f, ensure_ascii=False, indent=1)
        except Exception as e:  # noqa: BLE001
            log.warning("Impossibile salvare lo storico: %s", e)

    def trova(self, call_id: str) -> dict | None:
        if call_id == "ultima":
            if self.chiamate:
                return next(reversed(self.chiamate.values())).come_dizionario()
            return next(reversed(self.storico.values()), None) if self.storico else None
        if call_id in self.chiamate:
            return self.chiamate[call_id].come_dizionario()
        return self.storico.get(call_id)

    # -------------------------------------------------------------- avvio
    async def avvia(self) -> None:
        try:
            self.fritz_ip = risolvi_ip(self.opz.fritzbox_host)
        except OSError as e:
            raise RuntimeError(f"Non trovo il FRITZ!Box '{self.opz.fritzbox_host}' ({e}). "
                               "Controlla l'opzione fritzbox_host: di solito è 192.168.0.1 o 192.168.178.1.")
        self.mio_ip = self.opz.ip_locale or ip_verso(self.fritz_ip)
        log.info("FRITZ!Box: %s - IP di questo add-on verso il FRITZ!Box: %s", self.fritz_ip, self.mio_ip)
        r = self.regole_numeri
        log.info("Numeri: linea in %s; si possono chiamare i prefissi %s, tipi: %s", r.paese,
                 ", ".join(f"+{p}" for p in sorted(r.prefissi)) or "nessuno", ", ".join(sorted(r.tipi)) or "nessuno")
        for avviso in r.problemi():
            log.warning("Opzioni dei numeri: %s", avviso)
        segreto = scrivi_config_asterisk(self.opz, self.fritz_ip, self.mio_ip)

        dettagli = ["-vvv"] if self.opz.livello_log == "DEBUG" else []  # i passi di Asterisk solo con debug
        self.asterisk = await asyncio.create_subprocess_exec(
            ASTERISK_BIN, "-f", "-n", *dettagli,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        asyncio.create_task(self._inoltra_log_asterisk(self.asterisk.stdout))
        log.info("Asterisk avviato (pid %s)", self.asterisk.pid)

        self.ami = AMI("127.0.0.1", PORTA_AMI, "telefonista", segreto, self._evento_ami)
        await self.ami.avvia()
        try:
            await asyncio.wait_for(self.ami.connesso.wait(), 60)
        except asyncio.TimeoutError:
            raise RuntimeError("Asterisk non risponde sull'AMI dopo 60 secondi")
        asyncio.create_task(self._controlla_registrazione_iniziale())
        asyncio.create_task(self.modelli.aggiorna(self.client))

    async def _inoltra_log_asterisk(self, flusso: asyncio.StreamReader) -> None:
        tutto = self.opz.livello_log == "DEBUG"
        while riga := await flusso.readline():
            testo = riga.decode("utf-8", "replace").rstrip()
            if testo and (tutto or not any(r in testo for r in RIGHE_INNOCUE)):
                print(testo, flush=True)

    async def _controlla_registrazione_iniziale(self) -> None:
        for _ in range(12):
            await asyncio.sleep(5)
            stato = await self.stato_registrazione()
            if stato == "Registered":
                log.info("Registrato sul FRITZ!Box come telefono IP '%s': pronto a telefonare", self.opz.sip_utente)
                return
        log.error("Il telefono IP NON risulta registrato sul FRITZ!Box (stato: %s). Controlla "
                  "fritzbox_host, sip_utente e sip_password, e che sul FRITZ!Box il telefono IP sia attivo.",
                  await self.stato_registrazione())

    async def stato_registrazione(self) -> str:
        if not self.ami or not self.ami.connesso.is_set():
            return "AMI non collegato"
        try:
            testo = await self.ami.comando("pjsip show registrations")
        except Exception as e:  # noqa: BLE001
            return f"sconosciuto ({e})"
        m = re.search(r"fritzbox-reg\S*\s+\S+\s+(\w+)", testo)
        return m.group(1) if m else "sconosciuto"

    async def _evento_ami(self, evento: dict) -> None:
        if evento.get("Event") == "OriginateResponse":
            ch = self.chiamate.get(str(evento.get("ActionID", "")))
            if ch:
                try:
                    motivo = int(str(evento.get("Reason", "0")))
                except ValueError:
                    motivo = 0
                ch.segnala_originate(str(evento.get("Response", "")), motivo, str(evento.get("Channel", "")))

    # -------------------------------------------------------------- chiamate
    def in_corso(self) -> modulo_chiamata.Chiamata | None:
        for ch in self.chiamate.values():
            if ch.stato == "in_corso":
                return ch
        return None

    async def nuova_chiamata(self, dati: dict) -> tuple[int, dict]:
        try:
            numero = normalizza(dati.get("numero", ""), self.regole_numeri)
        except NumeroNonValido as e:
            return 400, {"stato": "rifiutata", "errore": str(e)}
        dati = {
            **{campo: come_testo(dati.get(campo), massimo) for campo, massimo in LIMITI_TESTO.items()},
            "dati_da_raccogliere": dati.get("dati_da_raccogliere"),
            # Chiama il proprietario (il suo numero è telefono_richiamata): niente presentazioni
            "chiama_il_cliente": stesso_numero(dati.get("numero", ""), self.opz.telefono_richiamata,
                                               self.regole_numeri.paese),
        }
        if not dati["obiettivo"]:
            return 400, {"stato": "rifiutata", "errore": "Manca l'obiettivo della telefonata."}
        async with self._avvio_chiamata:
            attiva = self.in_corso()
            if attiva:
                return 409, {"stato": "rifiutata", "call_id_in_corso": attiva.id,
                             "errore": "C'è già una telefonata in corso: aspetta che finisca."}
            registrazione = await self.stato_registrazione()
            if registrazione != "Registered":
                return 503, {"stato": "rifiutata",
                             "errore": f"Il telefono IP non è registrato sul FRITZ!Box (stato: {registrazione})."}

            ch = modulo_chiamata.Chiamata(self.opz, dati, numero, self.ami, self.client, self.modelli)
            self.chiamate[ch.id] = ch
            while len(self.chiamate) > 5:
                self.chiamate.popitem(last=False)
        asyncio.create_task(self._segui(ch))
        try:
            await asyncio.wait_for(ch.pronta.wait(), 30)
        except asyncio.TimeoutError:
            pass
        return 200, ch.come_dizionario()

    async def attendi_esito(self, call_id: str, secondi: int) -> dict | None:
        ch = (self.chiamate.get(call_id) if call_id != "ultima"
              else (next(reversed(self.chiamate.values())) if self.chiamate else None))
        if ch and ch.stato == "in_corso" and secondi:
            try:
                await asyncio.wait_for(ch.finita.wait(), secondi)
            except asyncio.TimeoutError:
                pass
            await asyncio.sleep(0.2)
        return self.trova(call_id)

    async def _segui(self, ch: modulo_chiamata.Chiamata) -> None:
        await ch.esegui()
        risultato = ch.come_dizionario()
        self.storico[ch.id] = risultato
        self._salva_storico()
        await self._notifica_home_assistant(risultato)

    async def _notifica_home_assistant(self, risultato: dict) -> None:
        if not self.opz.webhook_id:
            return
        url = f"{self.opz.url_home_assistant}/api/webhook/{self.opz.webhook_id}"
        try:
            async with aiohttp.ClientSession() as s:
                async with s.post(url, json=risultato, timeout=aiohttp.ClientTimeout(total=10)) as r:
                    log.info("Esito inviato a Home Assistant (HTTP %s)", r.status)
        except Exception as e:  # noqa: BLE001
            log.warning("Impossibile inviare l'esito a Home Assistant: %s", e)

    # -------------------------------------------------------------- AudioSocket
    async def connessione_audiosocket(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            tipo, dati = await asyncio.wait_for(aso.leggi_frame(reader), 5)
            if tipo != aso.TIPO_UUID:
                raise ValueError(f"primo messaggio inatteso: {tipo}")
            call_id = aso.uuid_da_bytes(dati)
        except Exception as e:  # noqa: BLE001
            log.warning("Connessione AudioSocket non valida: %s", e)
            writer.close()
            return
        ch = self.chiamate.get(call_id)
        if not ch:
            log.warning("AudioSocket per una chiamata sconosciuta: %s", call_id)
            writer.write(aso.frame(aso.TIPO_FINE))
            writer.close()
            return
        await ch.gestisci_audiosocket(reader, writer)

    # -------------------------------------------------------------- API HTTP
    def app(self) -> web.Application:
        @web.middleware
        async def autorizzazione(request: web.Request, handler):
            if request.path.startswith("/chiamate"):
                ricevuto = request.headers.get("Authorization", "").encode()
                if not hmac.compare_digest(ricevuto, f"Bearer {self.opz.token_api}".encode()):
                    return web.json_response({"errore": "token non valido"}, status=401)
            return await handler(request)

        async def crea(request: web.Request):
            try:
                dati = await request.json()
            except Exception:  # noqa: BLE001
                return web.json_response({"errore": "JSON non valido"}, status=400)
            if not isinstance(dati, dict):
                return web.json_response({"errore": "JSON non valido"}, status=400)
            stato, corpo = await self.nuova_chiamata(dati)
            return web.json_response(corpo, status=stato)

        async def leggi(request: web.Request):
            call_id = request.match_info["call_id"]
            try:
                attendi = max(0, min(int(request.query.get("attendi", "0")), 55))
            except ValueError:
                attendi = 0
            risultato = await self.attendi_esito(call_id, attendi)
            if not risultato:
                return web.json_response({"errore": "telefonata non trovata"}, status=404)
            return web.json_response(risultato)

        async def fine_da_asterisk(request: web.Request):
            if request.remote not in ("127.0.0.1", "::1"):
                return web.json_response({"errore": "vietato"}, status=403)
            ch = self.chiamate.get(request.query.get("id", ""))
            if ch:
                ch.segnala_fine_dial(request.query.get("dialstatus", ""), request.query.get("causa", ""))
            return web.json_response({"ok": True})

        async def salute(_request: web.Request):
            return web.json_response({
                "asterisk_attivo": bool(self.asterisk and self.asterisk.returncode is None),
                "ami_collegato": bool(self.ami and self.ami.connesso.is_set()),
                "registrazione_fritzbox": await self.stato_registrazione(),
                "fritzbox": self.fritz_ip,
                "ip_locale": self.mio_ip,
                "telefonata_in_corso": (self.in_corso().id if self.in_corso() else None),
            })

        app = web.Application(middlewares=[autorizzazione])
        app.router.add_post("/chiamate", crea)
        app.router.add_get("/chiamate/{call_id}", leggi)
        app.router.add_post("/asterisk/fine", fine_da_asterisk)
        app.router.add_get("/salute", salute)
        return app


async def principale() -> int:
    opz = carica_opzioni()
    logging.basicConfig(level=getattr(logging, opz.livello_log, logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", stream=sys.stdout)
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    errori = controlla(opz)
    if errori:
        for e in errori:
            log.error("Configurazione: %s", e)
        return 1

    servizio = Servizio(opz)
    try:
        await servizio.avvia()
    except RuntimeError as e:
        log.error("%s", e)
        if servizio.asterisk and servizio.asterisk.returncode is None:
            servizio.asterisk.kill()
        return 1

    server_audio = await asyncio.start_server(servizio.connessione_audiosocket, "127.0.0.1", PORTA_AUDIOSOCKET)
    runner = web.AppRunner(servizio.app())
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", opz.porta_api).start()
    log.info("API pronta su http://127.0.0.1:%s", opz.porta_api)

    runner_mcp = web.AppRunner(mcp_server.crea_app(servizio, opz.token_api))
    await runner_mcp.setup()
    await web.TCPSite(runner_mcp, "0.0.0.0", opz.porta_mcp).start()
    log.info("Server MCP pronto su http://<IP di Home Assistant>:%s%s (token Bearer richiesto)",
             opz.porta_mcp, mcp_server.PERCORSO)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    attesa_asterisk = asyncio.create_task(servizio.asterisk.wait())
    attesa_stop = asyncio.create_task(stop.wait())
    await asyncio.wait({attesa_asterisk, attesa_stop}, return_when=asyncio.FIRST_COMPLETED)

    codice = 0
    if attesa_asterisk.done():
        log.error("Asterisk si è fermato (codice %s): esco", servizio.asterisk.returncode)
        codice = 1
    else:
        log.info("Arresto in corso")
        servizio.asterisk.terminate()
        try:
            await asyncio.wait_for(servizio.asterisk.wait(), 10)
        except asyncio.TimeoutError:
            servizio.asterisk.kill()
    server_audio.close()
    await runner.cleanup()
    await runner_mcp.cleanup()
    return codice


if __name__ == "__main__":
    sys.exit(asyncio.run(principale()))
