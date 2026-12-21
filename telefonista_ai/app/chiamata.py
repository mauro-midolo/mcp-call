"""Una telefonata: Asterisk (AudioSocket) <-> Gemini Live."""
import asyncio
import contextlib
import logging
import os
import re
import time
import uuid
from datetime import datetime

import numpy as np
import soxr
from websockets.exceptions import ConnectionClosed
from google.genai import types

import audiosocket as aso
from riproduzione import Riproduzione
from configurazione import PORTA_AUDIOSOCKET, Opzioni
from modelli import SceltaModello, errore_di_modello
from prompt import costruisci_istruzioni, costruisci_strumenti, elenco_dati, nome_lingua

log = logging.getLogger("telefonista.chiamata")

BYTE_16K_PER_INVIO = 1280      # 40 ms di audio a 16 kHz verso Gemini
# Secondi senza voce né suono prima di riattaccare. La musica d'attesa conta come suono.
SILENZIO_MASSIMO = int(os.environ.get("SILENZIO_MASSIMO", "90"))
SOGLIA_SUONO = 300             # RMS (PCM 16 bit) sopra cui l'audio in arrivo non è silenzio di linea
ATTESA_PRIMA_PAROLA = 4        # secondi di silenzio dopo la risposta prima di salutare

ESITI_DIAL = {
    "NOANSWER": ("non_risponde", "Non ha risposto nessuno."),
    "BUSY": ("occupato", "Il numero era occupato."),
    "CONGESTION": ("linea_non_disponibile", "La chiamata non è passata (linea congestionata o numero non raggiungibile)."),
    "CHANUNAVAIL": ("linea_non_disponibile", "Non è stato possibile chiamare: il FRITZ!Box non ha accettato la chiamata."),
    "CANCEL": ("annullata", "La chiamata è stata annullata prima della risposta."),
}
# Codici "Reason" dell'evento OriginateResponse di Asterisk
MOTIVI_ORIGINATE = {0: "CHANUNAVAIL", 1: "NOANSWER", 5: "BUSY", 8: "CONGESTION"}


def apri_sessione(client, modello: str, config: types.LiveConnectConfig):
    """Separata per poterla sostituire nei test."""
    return client.aio.live.connect(model=modello, config=config)


def livello_audio(campioni: np.ndarray) -> float:
    """RMS di un pezzo di PCM a 16 bit."""
    if not campioni.size:
        return 0.0
    return float(np.sqrt(np.mean(campioni.astype(np.float32) ** 2)))


def _descrivi_errore(e: BaseException) -> str:
    testo = str(e) or e.__class__.__name__
    if "1011" in testo or "quota" in testo.lower() or "RESOURCE_EXHAUSTED" in testo:
        testo += " (quota gratuita di Gemini esaurita o modello non disponibile nel piano gratuito)"
    if "API key" in testo or "API_KEY" in testo or "401" in testo or "403" in testo:
        testo += " (controlla la chiave API di Gemini)"
    if "not found" in testo.lower() or "404" in testo:
        testo += " (modello Gemini non disponibile: metti gemini_modello: auto)"
    return testo[:500]


class Chiamata:
    def __init__(self, opz: Opzioni, dati: dict, numero: str, ami, client,
                 modelli: SceltaModello | None = None):
        self.id = str(uuid.uuid4())
        self.opz, self.dati, self.numero, self.ami, self.client = opz, dati, numero, ami, client
        self.modelli = modelli or SceltaModello(opz.gemini_modello if opz else "")
        self.modello: str | None = None
        self.stato = "in_corso"
        self.fase = "preparazione"
        self.creata = time.time()
        self.inizio_conversazione: float | None = None
        self.fine: float | None = None
        self.esito: dict | None = None
        self.errore: str | None = None
        self.dialstatus: str | None = None
        self.causa: str | None = None
        self.motivo_chiusura: str | None = None
        self.canale: str | None = None    # canale Asterisk della chiamata (per i toni DTMF)
        self.trascrizione: list[list[str]] = []
        self.dati_da_raccogliere = elenco_dati(dati.get("dati_da_raccogliere"))
        self._strumenti, self._etichette = costruisci_strumenti(self.dati_da_raccogliere)

        self.pronta = asyncio.Event()     # la chiamata squilla, oppure è già fallita
        self.finita = asyncio.Event()
        self._collegata = asyncio.Event()  # hanno risposto (AudioSocket collegato)
        self._chiudi = asyncio.Event()

        self._sessione = None
        self._writer: asyncio.StreamWriter | None = None
        self._voce = Riproduzione()       # riserva della voce di Gemini verso la linea
        self._ultima_uscita = 0.0
        self._invio_in_ritardo = 0         # frame mandati ad Asterisk con più di 40 ms di ritardo
        self._ritardo_massimo = 0.0
        self._ultima_attivita = time.monotonic()
        self._qualcuno_ha_parlato = False
        self._rs_ingresso = soxr.ResampleStream(8000, 16000, 1, dtype="int16", quality="MQ")
        self._rs_uscita: dict[int, soxr.ResampleStream] = {}

    # ------------------------------------------------------------------ ciclo di vita
    async def _apri_gemini(self, pila: contextlib.AsyncExitStack, config):
        """Apre la sessione Live provando i modelli disponibili finché uno accetta."""
        await self.modelli.aggiorna(self.client)
        ultimo: BaseException | None = None
        for modello in self.modelli.candidati():
            try:
                sessione = await pila.enter_async_context(apri_sessione(self.client, modello, config))
            except Exception as e:  # noqa: BLE001
                if not errore_di_modello(e):
                    raise
                log.warning("[%s] Il modello %s non è disponibile (%s): provo il prossimo",
                            self.id[:8], modello, str(e)[:200])
                self.modelli.segna_rifiutato(modello)
                ultimo = e
                continue
            self.modello = modello
            self.modelli.segna_funzionante(modello)
            return sessione
        raise ultimo or RuntimeError("Nessun modello Gemini Live disponibile per questa chiave")

    async def esegui(self) -> None:
        compiti: list[asyncio.Task] = []
        try:
            config = types.LiveConnectConfig(
                response_modalities=[types.Modality.AUDIO],
                system_instruction=costruisci_istruzioni(
                    self.dati, self.dati_da_raccogliere,
                    self.opz.nome_cliente, self.opz.telefono_richiamata),
                speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self.opz.voce))),
                input_audio_transcription=types.AudioTranscriptionConfig(),
                output_audio_transcription=types.AudioTranscriptionConfig(),
                tools=self._strumenti,
                realtime_input_config=types.RealtimeInputConfig(
                    automatic_activity_detection=types.AutomaticActivityDetection(
                        prefix_padding_ms=200, silence_duration_ms=800)),
            )
            async with contextlib.AsyncExitStack() as pila:
                sessione = await self._apri_gemini(pila, config)
                self._sessione = sessione
                log.info("[%s] Sessione Gemini aperta (%s), chiamo %s", self.id[:8], self.modello, self.numero)
                compiti.append(asyncio.create_task(self._ricevi_da_gemini()))
                await self._componi()
                self.fase = "squilla"
                self.pronta.set()

                await self._attendi_uno(self._collegata, self._chiudi,
                                        timeout=self.opz.secondi_squillo + 30)
                if self._collegata.is_set() and not self._chiudi.is_set():
                    self.fase = "in_conversazione"
                    self.inizio_conversazione = time.time()
                    self._ultima_attivita = time.monotonic()
                    log.info("[%s] Hanno risposto: inizia la conversazione", self.id[:8])
                    compiti.append(asyncio.create_task(self._invia_ad_asterisk()))
                    compiti.append(asyncio.create_task(self._sorveglia()))
                    await self._chiudi.wait()
                elif not self._chiudi.is_set():
                    self.errore = "Asterisk non ha segnalato né la risposta né la fine della chiamata."
        except Exception as e:  # noqa: BLE001
            if not self.errore:
                self.errore = _descrivi_errore(e)
            log.error("[%s] Errore: %s", self.id[:8], self.errore)
        finally:
            for c in compiti:
                c.cancel()
            await self._riaggancia()
            self._concludi()
            self.pronta.set()
            self.finita.set()
            if self._voce.byte_ricevuti:
                log.info("[%s] Audio: %.0f s di voce dall'assistente, %d vuoti (riserva finale %d ms), "
                         "%d frame inviati in ritardo (massimo %d ms)", self.id[:8], self._voce.secondi_ricevuti,
                         self._voce.vuoti, self._voce.riserva_ms, self._invio_in_ritardo,
                         self._ritardo_massimo * 1000)
            log.info("[%s] Fine: %s - %s", self.id[:8], self.stato, self.riassunto())

    async def _componi(self) -> None:
        risposta = await self.ami.azione(
            "Originate",
            ActionID=self.id,
            Channel=f"Local/{self.numero}@telefonista-uscita",
            Application="AudioSocket",
            Data=f"{self.id},127.0.0.1:{PORTA_AUDIOSOCKET}",
            Timeout=str((self.opz.secondi_squillo + 15) * 1000),
            Async="true",
            Variable=f"CALL_ID={self.id}",
        )
        if risposta.get("Response") != "Success":
            raise RuntimeError(f"Asterisk ha rifiutato la chiamata: {risposta.get('Message')}")

    @staticmethod
    async def _attendi_uno(*eventi: asyncio.Event, timeout: float) -> None:
        compiti = [asyncio.create_task(e.wait()) for e in eventi]
        try:
            await asyncio.wait(compiti, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for c in compiti:
                c.cancel()

    def chiudi(self, motivo: str) -> None:
        if not self._chiudi.is_set():
            self.motivo_chiusura = motivo
            self._chiudi.set()

    # ------------------------------------------------------------------ segnali da Asterisk
    def segnala_fine_dial(self, dialstatus: str, causa: str) -> None:
        self.dialstatus = dialstatus or self.dialstatus
        self.causa = causa or self.causa
        log.info("[%s] Asterisk: DIALSTATUS=%s causa=%s", self.id[:8], dialstatus, causa)
        if not self._collegata.is_set():
            self.chiudi(f"dial_{dialstatus or 'sconosciuto'}")

    def segnala_originate(self, risposta: str, motivo: int, canale: str = "") -> None:
        if risposta == "Success":
            self.canale = canale or self.canale
            return
        if self._collegata.is_set():
            return

        async def piu_tardi():
            await asyncio.sleep(3)  # lascia arrivare prima il DIALSTATUS, più preciso
            if not self._collegata.is_set() and not self._chiudi.is_set():
                self.dialstatus = self.dialstatus or MOTIVI_ORIGINATE.get(motivo, "CHANUNAVAIL")
                self.chiudi(f"originate_{motivo}")
        asyncio.create_task(piu_tardi())

    async def gestisci_audiosocket(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self._writer is not None or self._chiudi.is_set() or self._sessione is None:
            writer.write(aso.frame(aso.TIPO_FINE))
            writer.close()
            return
        self._writer = writer
        self._collegata.set()
        da_inviare = bytearray()
        try:
            while not self._chiudi.is_set():
                tipo, dati = await aso.leggi_frame(reader)
                if tipo == aso.TIPO_AUDIO:
                    campioni = np.frombuffer(dati[: len(dati) // 2 * 2], dtype="<i2")
                    if livello_audio(campioni) > SOGLIA_SUONO:
                        self._ultima_attivita = time.monotonic()  # voce, musica d'attesa, menu
                    pcm16 = self._rs_ingresso.resample_chunk(campioni)
                    da_inviare += pcm16.astype("<i2").tobytes()
                    if len(da_inviare) >= BYTE_16K_PER_INVIO:
                        await self._sessione.send_realtime_input(audio=types.Blob(
                            data=bytes(da_inviare), mime_type="audio/pcm;rate=16000"))
                        da_inviare.clear()
                elif tipo == aso.TIPO_FINE:
                    break
                elif tipo == aso.TIPO_ERRORE:
                    log.warning("[%s] AudioSocket ha segnalato un errore: %s", self.id[:8], dati.hex())
                    break
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        except ConnectionClosed:
            # La sessione Gemini si è chiusa (fine chiamata) mentre arrivava l'ultimo audio
            log.debug("[%s] Sessione Gemini chiusa: smetto di inoltrare l'audio", self.id[:8])
        except Exception:  # noqa: BLE001
            log.exception("[%s] Errore nell'audio in arrivo", self.id[:8])
        finally:
            self.chiudi("riattaccato_dall_interlocutore")

    # ------------------------------------------------------------------ Gemini
    async def _ricevi_da_gemini(self) -> None:
        try:
            while not self._chiudi.is_set():
                ricevuti = 0
                async for msg in self._sessione.receive():
                    ricevuti += 1
                    await self._gestisci_messaggio(msg)
                if ricevuti == 0:
                    raise ConnectionError("La sessione Gemini si è chiusa")
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            if not self._chiudi.is_set():
                self.errore = _descrivi_errore(e)
                log.error("[%s] Errore da Gemini: %s", self.id[:8], self.errore)
                self.chiudi("errore_gemini")

    async def _gestisci_messaggio(self, msg: types.LiveServerMessage) -> None:
        sc = msg.server_content
        if sc:
            if sc.interrupted:
                self._voce.interrompi()
            if sc.model_turn and sc.model_turn.parts:
                for parte in sc.model_turn.parts:
                    if parte.inline_data and parte.inline_data.data:
                        self._aggiungi_audio(parte.inline_data.data, parte.inline_data.mime_type or "")
            if sc.input_transcription and sc.input_transcription.text:
                self._trascrivi("Interlocutore", sc.input_transcription.text)
            if sc.output_transcription and sc.output_transcription.text:
                self._trascrivi("Assistente", sc.output_transcription.text)
            if sc.turn_complete or sc.generation_complete:
                self._voce.fine_turno()
        if msg.tool_call and msg.tool_call.function_calls:
            await self._esegui_strumenti(msg.tool_call.function_calls)
        if msg.go_away:
            log.warning("[%s] Gemini chiuderà presto la sessione", self.id[:8])

    def _aggiungi_audio(self, dati: bytes, mime: str) -> None:
        m = re.search(r"rate=(\d+)", mime)
        frequenza = int(m.group(1)) if m else 24000
        rs = self._rs_uscita.get(frequenza)
        if rs is None:
            rs = self._rs_uscita[frequenza] = soxr.ResampleStream(frequenza, 8000, 1, dtype="int16", quality="MQ")
        campioni = np.frombuffer(dati[: len(dati) // 2 * 2], dtype="<i2")
        self._ultima_uscita = time.monotonic()
        if self._voce.aggiungi(rs.resample_chunk(campioni).astype("<i2").tobytes(), self._ultima_uscita):
            log.debug("[%s] Voce di Gemini in ritardo: riserva portata a %d ms", self.id[:8], self._voce.riserva_ms)
        self._ultima_attivita = self._ultima_uscita
        self._qualcuno_ha_parlato = True

    def _trascrivi(self, chi: str, testo: str) -> None:
        self._ultima_attivita = time.monotonic()
        self._qualcuno_ha_parlato = True
        if self.trascrizione and self.trascrizione[-1][0] == chi:
            self.trascrizione[-1][1] += testo
        else:
            self.trascrizione.append([chi, testo])

    async def _esegui_strumenti(self, chiamate) -> None:
        risposte = []
        for fc in chiamate:
            argomenti = dict(fc.args or {})
            if fc.name == "salva_esito":
                self.esito = argomenti
                log.info("[%s] Esito salvato (obiettivo raggiunto: %s, risposta: %s)", self.id[:8],
                         "sì" if argomenti.get("obiettivo_raggiunto") else "no",
                         argomenti.get("risposta") or "?")
                log.debug("[%s] Esito: %s", self.id[:8], argomenti)
                risultato = {"risultato": "salvato"}
            elif fc.name == "premi_tasti":
                risultato = await self._premi_tasti(argomenti.get("tasti"))
            elif fc.name == "termina_chiamata":
                risultato = {"risultato": "ok"}
                asyncio.create_task(self._chiudi_dopo_saluto())
            else:
                risultato = {"errore": "funzione sconosciuta"}
            risposte.append(types.FunctionResponse(id=fc.id, name=fc.name, response=risultato))
        await self._sessione.send_tool_response(function_responses=risposte)

    async def _premi_tasti(self, tasti) -> dict:
        cifre = re.sub(r"[^0-9*#]", "", str(tasti or ""))[:20]
        if not cifre:
            return {"errore": "Nessun tasto valido: usa solo le cifre 0-9, * e #."}
        if not self.canale:
            return {"errore": "La linea non è ancora collegata: riprova tra poco."}
        log.info("[%s] Premo i tasti %s", self.id[:8], cifre)
        log.debug("[%s] Toni DTMF sul canale %s", self.id[:8], self.canale)
        for cifra in cifre:
            risposta = await self.ami.azione("PlayDTMF", Channel=self.canale, Digit=cifra, Duration="250")
            if risposta.get("Response") != "Success":
                return {"errore": f"Il tasto {cifra} non è stato inviato: {risposta.get('Message')}"}
            await asyncio.sleep(0.4)
        self._ultima_attivita = time.monotonic()
        return {"risultato": f"Tasti premuti: {cifre}. Ascolta cosa succede."}

    async def _chiudi_dopo_saluto(self) -> None:
        limite = time.monotonic() + 12
        await asyncio.sleep(0.5)
        while time.monotonic() < limite:
            if not self._voce.buffer and time.monotonic() - self._ultima_uscita > 1.2:
                break
            await asyncio.sleep(0.1)
        await asyncio.sleep(0.3)
        self.chiudi("terminata_dall_assistente")

    # ------------------------------------------------------------------ audio verso Asterisk
    async def _invia_ad_asterisk(self) -> None:
        """Manda a Asterisk un frame da 20 ms ogni 20 ms: voce di Gemini o silenzio."""
        prossimo = time.monotonic()
        try:
            while not self._chiudi.is_set():
                ora = time.monotonic()
                pezzo = self._voce.prossimo_frame(ora) or aso.SILENZIO
                self._writer.write(aso.frame(aso.TIPO_AUDIO, pezzo))
                await self._writer.drain()
                prossimo += 0.02
                ritardo = prossimo - time.monotonic()
                if ritardo < -0.04:
                    self._invio_in_ritardo += 1
                    self._ritardo_massimo = max(self._ritardo_massimo, -ritardo)
                if ritardo > 0:
                    await asyncio.sleep(ritardo)
                elif ritardo < -0.2:
                    prossimo = time.monotonic()
        except (ConnectionError, RuntimeError):
            self.chiudi("riattaccato_dall_interlocutore")

    async def _sorveglia(self) -> None:
        inizio = time.monotonic()
        salutato = False
        while not self._chiudi.is_set():
            await asyncio.sleep(0.5)
            ora = time.monotonic()
            if not salutato and not self._qualcuno_ha_parlato and ora - inizio > ATTESA_PRIMA_PAROLA:
                salutato = True
                try:
                    await self._sessione.send_client_content(turns=types.Content(role="user", parts=[
                        types.Part(text=(
                            "(Ha risposto ma non parla. Salutalo per nome e vai al motivo della chiamata.)"
                            if self.dati.get("chiama_il_cliente") else
                            "(Hanno risposto al telefono ma nessuno parla. Saluta e presentati.)"))]),
                        turn_complete=True)
                except Exception as e:  # noqa: BLE001
                    log.warning("[%s] Impossibile sollecitare il saluto: %s", self.id[:8], e)
            if ora - inizio > self.opz.durata_massima_secondi:
                log.warning("[%s] Durata massima raggiunta", self.id[:8])
                self.chiudi("durata_massima")
            elif ora - self._ultima_attivita > SILENZIO_MASSIMO:
                log.warning("[%s] Troppo silenzio, riattacco", self.id[:8])
                self.chiudi("silenzio")

    async def _riaggancia(self) -> None:
        if self._writer is not None:
            try:
                self._writer.write(aso.frame(aso.TIPO_FINE))
                await self._writer.drain()
                self._writer.close()
            except Exception:  # noqa: BLE001
                pass
        elif self.fase == "squilla" and self.dialstatus is None:
            # Chiamata ancora in squillo (es. errore di Gemini): la interrompo.
            try:
                await self.ami.azione(
                    "Hangup", Channel=f"/^Local\\/{self.numero}@telefonista-uscita-.*$/", Cause="16")
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------------ risultato
    def _concludi(self) -> None:
        self.fine = time.time()
        self.fase = "terminata"
        if self.inizio_conversazione:
            self.stato = "conclusa"
        elif self.dialstatus in ESITI_DIAL:
            self.stato = ESITI_DIAL[self.dialstatus][0]
        elif self.dialstatus == "ANSWER":
            self.stato = "conclusa"
        else:
            self.stato = "errore"
            if not self.errore:
                self.errore = f"Chiamata non riuscita (DIALSTATUS={self.dialstatus}, causa={self.causa})."

    def riassunto(self) -> str:
        if self.stato == "in_corso":
            return {"preparazione": "Sto preparando la chiamata.",
                    "squilla": "Il telefono sta squillando.",
                    "in_conversazione": "L'assistente è al telefono."}.get(self.fase, "")
        if self.esito and self.esito.get("riassunto"):
            return str(self.esito["riassunto"])
        if self.stato == "conclusa":
            return "La telefonata si è chiusa senza un esito registrato: controlla la trascrizione."
        if self.dialstatus in ESITI_DIAL:
            return ESITI_DIAL[self.dialstatus][1]
        return f"Errore: {self.errore}"

    def dati_raccolti(self) -> dict:
        """I dati richiesti da Muse, con le etichette originali."""
        esito = self.esito or {}
        return {etichetta: esito.get(k) or "" for k, etichetta in self._etichette.items()}

    def testo_trascrizione(self) -> str:
        return "\n".join(f"{chi}: {testo.strip()}" for chi, testo in self.trascrizione if testo.strip())

    def come_dizionario(self) -> dict:
        d = {
            "call_id": self.id,
            "numero": self.numero,
            "destinatario": self.dati.get("destinatario") or "",
            "stato": self.stato,
            "fase": self.fase,
            "obiettivo_raggiunto": (bool(self.esito.get("obiettivo_raggiunto"))
                                    if self.esito else None),
            "riassunto": self.riassunto(),
            "dati_raccolti": self.dati_raccolti(),
            "note": (self.esito or {}).get("note") or "",
            "risposta": (self.esito or {}).get("risposta"),
            "lingua": nome_lingua(self.dati.get("lingua")),
            "chiama_il_cliente": bool(self.dati.get("chiama_il_cliente")),
            "trascrizione": self.testo_trascrizione(),
            "durata_conversazione_secondi": (round((self.fine or time.time()) - self.inizio_conversazione)
                                             if self.inizio_conversazione else 0),
            "creata": datetime.fromtimestamp(self.creata).isoformat(timespec="seconds"),
            "motivo_chiusura": self.motivo_chiusura,
            "errore": self.errore,
        }
        if self.stato == "in_corso":
            d["suggerimento"] = "La telefonata è ancora in corso: chiedi di nuovo l'esito tra 30-60 secondi."
        return d
