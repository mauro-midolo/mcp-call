"""Test end-to-end: add-on reale + Asterisk reale + FRITZ!Box finto (Asterisk con Echo) + Gemini finto.

Le chiamate MCP passano dal client MCP ufficiale (pacchetto `mcp`).

Va eseguito dentro l'immagine dell'add-on, perché l'Asterisk dell'add-on usa /etc/asterisk:
    tests/esegui_e2e.sh
"""
import asyncio
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

RADICE = Path(__file__).resolve().parents[1]
CARTELLA_APP = RADICE / "telefonista_ai" / "app"
CARTELLA_FRITZ = Path(__file__).resolve().parent / "fritzbox_finto"
DIR_TEST = Path(os.environ.get("TEST_DIR") or tempfile.mkdtemp(prefix="telefonista-test-"))
DIR_TEST.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(CARTELLA_APP))
os.environ["OPZIONI_PATH"] = str(DIR_TEST / "options.json")
os.environ["STORICO_PATH"] = str(DIR_TEST / "chiamate.json")
os.environ["SILENZIO_MASSIMO"] = "6"  # per provare l'attesa senza aspettare 90 secondi
FILE_DTMF = Path("/tmp/telefonista-dtmf.txt")

TOKEN = "token-di-prova-1234567890"
with open(DIR_TEST / "options.json", "w", encoding="utf-8") as f:
    json.dump({
        "fritzbox_host": "127.0.0.2", "sip_utente": "telefonista", "sip_password": "segreta;123",
        "gemini_api_key": "finta", "token_api": TOKEN, "nome_cliente": "Mauro",
        "telefono_richiamata": "+39 011 1111",
        "webhook_id": "prova", "url_home_assistant": "http://127.0.0.1:18123",
        "secondi_squillo": 15, "ip_locale": "127.0.0.1", "livello_log": os.environ.get("LIVELLO_LOG", "info"),
    }, f)

from aiohttp import web  # noqa: E402
from google.genai import types  # noqa: E402

import chiamata  # noqa: E402
import main  # noqa: E402
import modelli  # noqa: E402

STATS = {"input_bytes": 0, "input_loud_chunks": 0, "tool_responses": [], "config": None}
WEBHOOK = []


# ---------------------------------------------------------------- FRITZ!Box finto
def avvia_fritzbox_finto() -> tuple[subprocess.Popen, Path]:
    """Un secondo Asterisk su 127.0.0.2:5060 che fa da FRITZ!Box: accetta la registrazione
    e risponde con l'eco (0111111 = occupato, 0222222 = squilla senza risposta)."""
    base = DIR_TEST / "fritzbox"
    if base.exists():
        shutil.rmtree(base)
    etc = base / "etc"
    etc.mkdir(parents=True)
    for conf in CARTELLA_FRITZ.glob("*.conf"):
        if conf.name != "asterisk.conf":
            shutil.copy(conf, etc / conf.name)
    dirs = {n: base / n for n in ("run", "log", "spool", "lib", "db")}
    for d in dirs.values():
        d.mkdir()
    (etc / "asterisk.conf").write_text(
        "[directories]\n"
        f"astetcdir => {etc}\n"
        f"astrundir => {dirs['run']}\n"
        f"astlogdir => {dirs['log']}\n"
        f"astspooldir => {dirs['spool']}\n"
        f"astvarlibdir => {dirs['lib']}\n"
        f"astdbdir => {dirs['db']}\n"
        "astdatadir => /usr/share/asterisk\n"
        "[options]\nverbose = 1\n", encoding="utf-8")
    conf = etc / "asterisk.conf"
    log_fritz = open(DIR_TEST / "fritzbox.log", "w", encoding="utf-8")  # noqa: SIM115
    proc = subprocess.Popen(["asterisk", "-f", "-vvv", "-C", str(conf)],
                            stdout=log_fritz, stderr=subprocess.STDOUT)
    return proc, conf


def ferma_fritzbox_finto(proc: subprocess.Popen, conf: Path) -> None:
    subprocess.run(["asterisk", "-C", str(conf), "-rx", "core stop now"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()


# ---------------------------------------------------------------- Gemini finto
class SessioneFinta:
    def __init__(self, config):
        STATS["config"] = config
        self.istruzioni = str(config.system_instruction)
        self.coda: asyncio.Queue = asyncio.Queue()
        self.avviato = False

    def _avvia_copione(self):
        if self.avviato:
            return
        self.avviato = True
        if "Linea in attesa" in self.istruzioni:
            return  # in attesa non dice niente
        if "Menu automatico" in self.istruzioni:
            asyncio.create_task(self._copione_menu())
        else:
            asyncio.create_task(self._copione())

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def send_realtime_input(self, audio=None, **kw):
        dati = audio.data
        STATS["input_bytes"] += len(dati)
        x = np.frombuffer(dati, dtype="<i2").astype(np.float32)
        if x.size and math.sqrt(float(np.mean(x * x))) > 1500:
            STATS["input_loud_chunks"] += 1
        self._avvia_copione()

    async def send_client_content(self, **kw):
        STATS["nudge"] = True
        self._avvia_copione()  # nessuno ha parlato (es. un menu che aspetta un tasto)

    async def send_tool_response(self, function_responses=None):
        STATS["tool_responses"].append([(r.name, r.response) for r in function_responses])

    async def _copione(self):
        await asyncio.sleep(0.5)
        t = np.arange(24000) / 24000.0
        tono = (np.sin(2 * math.pi * 600 * t) * 9000).astype("<i2").tobytes()
        for i in range(0, len(tono), 4800):  # pezzi da 100 ms
            await self.coda.put(types.LiveServerMessage(server_content=types.LiveServerContent(
                model_turn=types.Content(parts=[types.Part(inline_data=types.Blob(
                    data=tono[i:i + 4800], mime_type="audio/pcm;rate=24000"))]))))
        await self.coda.put(types.LiveServerMessage(server_content=types.LiveServerContent(
            output_transcription=types.Transcription(text="Buongiorno, sono l'assistente di Mauro."))))
        await self.coda.put(types.LiveServerMessage(server_content=types.LiveServerContent(turn_complete=True)))
        await asyncio.sleep(2.5)
        await self.coda.put(types.LiveServerMessage(server_content=types.LiveServerContent(
            input_transcription=types.Transcription(text="Sì, alle nove va bene."))))
        await self.coda.put(types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=[
            types.FunctionCall(id="a1", name="salva_esito", args={
                "obiettivo_raggiunto": True, "riassunto": "Prenotato per 4 alle 21:00.",
                "orario_confermato": "21:00", "serve_una_caparra": "no", "risposta": "persona"})])))
        await asyncio.sleep(0.3)
        await self.coda.put(types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=[
            types.FunctionCall(id="a2", name="termina_chiamata", args={})])))

    async def _copione_menu(self):
        await self.coda.put(types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=[
            types.FunctionCall(id="m1", name="premi_tasti", args={"tasti": "1"})])))
        await asyncio.sleep(2)
        await self.coda.put(types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=[
            types.FunctionCall(id="m2", name="salva_esito", args={
                "obiettivo_raggiunto": True, "riassunto": "Scelto 1 nel menu."})])))
        await asyncio.sleep(0.3)
        await self.coda.put(types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=[
            types.FunctionCall(id="m3", name="termina_chiamata", args={})])))

    async def receive(self):
        while True:
            msg = await self.coda.get()
            yield msg
            if msg.server_content and msg.server_content.turn_complete:
                return


class SessioneRifiutata:
    """Come risponde Google a un modello ritirato."""
    async def __aenter__(self):
        raise RuntimeError("server rejected WebSocket connection: HTTP 404")

    async def __aexit__(self, *_):
        return False


MODELLI_PROVATI: list[str] = []


def apri_sessione_finta(client, modello, config):
    MODELLI_PROVATI.append(modello)
    return SessioneRifiutata() if modello == "gemini-ritirato-live" else SessioneFinta(config)


async def elenco_finto(client):
    return ["gemini-ritirato-live", "gemini-finto-live"]


chiamata.apri_sessione = apri_sessione_finta
modelli.elenca_modelli_live = elenco_finto


# ---------------------------------------------------------------- Home Assistant finto
async def finto_ha():
    async def wh(request):
        WEBHOOK.append(await request.json())
        return web.Response(text="ok")
    app = web.Application()
    app.router.add_post("/api/webhook/prova", wh)
    r = web.AppRunner(app)
    await r.setup()
    await web.TCPSite(r, "127.0.0.1", 18123).start()


async def client_mcp(numero, dati_extra=None):
    from mcp import ClientSession
    from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
    import httpx2
    http = create_mcp_http_client(headers={"Authorization": f"Bearer {TOKEN}"},
                                  timeout=httpx2.Timeout(120, read=120))
    async with streamable_http_client("http://127.0.0.1:8098/telefonista-ai/mcp", http_client=http) as (r, w, *_):
        async with ClientSession(r, w) as s:
            init = await s.initialize()
            strumenti = await s.list_tools()
            args = {"numero": numero, "destinatario": "Ristorante Da Prova",
                    "obiettivo": "Prenotare per 4 sabato alle 20:30, va bene fino alle 21:30.",
                    "informazioni": "A nome Mauro.",
                    "dati_da_raccogliere": ["orario confermato", "serve una caparra?"]}
            if dati_extra:
                args.update(dati_extra)
            avvio = await s.call_tool("telefona", args)
            avvio_d = json.loads(avvio.content[0].text)
            esito = await s.call_tool("esito_telefonata",
                                      {"call_id": avvio_d.get("call_id", ""), "attendi_secondi": 40})
            return init, [t.name for t in strumenti.tools], avvio_d, json.loads(esito.content[0].text), avvio.is_error


async def test():
    import aiohttp
    await finto_ha()
    compito = asyncio.create_task(main.principale())
    salute = {}
    for _ in range(40):
        await asyncio.sleep(1)
        if compito.done():
            raise RuntimeError(f"L'add-on si è fermato: {compito.result()}")
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get("http://127.0.0.1:8099/salute") as r:
                    salute = await r.json()
            if salute["registrazione_fritzbox"] == "Registered":
                break
        except Exception:  # noqa: BLE001
            pass
    print("SALUTE", salute)
    assert salute.get("registrazione_fritzbox") == "Registered"

    async with aiohttp.ClientSession() as s:
        async with s.post("http://127.0.0.1:8098/telefonista-ai/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}) as r:
            print("MCP senza token ->", r.status)
            assert r.status == 401

    t0 = time.time()
    init, nomi, avvio, esito, err = await client_mcp("051 123456")
    print("INIT", init.server_info.name, init.protocol_version, "TOOLS", nomi)
    print("AVVIO", json.dumps(avvio, ensure_ascii=False))
    print("ESITO", json.dumps(esito, ensure_ascii=False, indent=1))
    print("STATS", {k: v for k, v in STATS.items() if k != "config"}, "durata", round(time.time() - t0, 1))
    props = STATS["config"].tools[0].function_declarations[0].parameters.properties
    print("CAMPI SCHEMA", list(props))
    assert esito["stato"] == "conclusa" and esito["obiettivo_raggiunto"] is True
    assert esito["risposta"] == "persona" and esito["lingua"] == "italiano"
    assert esito["chiama_il_cliente"] is False
    assert esito["dati_raccolti"] == {"orario confermato": "21:00", "serve una caparra?": "no"}
    assert STATS["input_loud_chunks"] > 5, "l'audio di Gemini non è tornato indietro dall'eco"
    await asyncio.sleep(1)
    print("WEBHOOK", len(WEBHOOK), WEBHOOK[-1]["stato"] if WEBHOOK else None)
    assert WEBHOOK and WEBHOOK[-1]["stato"] == "conclusa"
    print("MODELLI PROVATI", MODELLI_PROVATI)
    assert MODELLI_PROVATI == ["gemini-ritirato-live", "gemini-finto-live"], "manca il passaggio al modello successivo"

    _, _, avvio, esito, _ = await client_mcp("0111111")
    print("OCCUPATO", esito["stato"], esito["riassunto"])
    assert esito["chiama_il_cliente"] is True, "0111111 è il numero del proprietario (telefono_richiamata)"
    assert MODELLI_PROVATI[-1] == "gemini-finto-live" and len(MODELLI_PROVATI) == 3, "il modello funzionante non è stato ricordato"
    assert esito["stato"] == "occupato"

    _, _, avvio, _, err = await client_mcp("+44 20 7946 0000")
    print("NON VALIDO", err, avvio)
    assert err and avvio["stato"] == "rifiutata"

    _, _, avvio, esito, _ = await client_mcp("0222222")
    print("NON RISPONDE", esito["stato"], esito["riassunto"])
    assert esito["stato"] == "non_risponde"

    # Due richieste nello stesso istante: deve partirne una sola.
    async def via_api(numero):
        async with aiohttp.ClientSession(headers={"Authorization": f"Bearer {TOKEN}"}) as s:
            async with s.post("http://127.0.0.1:8099/chiamate",
                              json={"numero": numero, "obiettivo": "Prova di concorrenza",
                                    "informazioni": ["una lista", "invece di un testo"]}) as r:
                return r.status, await r.json()
    risposte = await asyncio.gather(via_api("0222222"), via_api("0222222"))
    print("CONCORRENTI", [(s, c.get("stato"), c.get("errore")) for s, c in risposte])
    assert sorted(s for s, _ in risposte) == [200, 409], risposte
    partita = next(c for s, c in risposte if s == 200)
    async with aiohttp.ClientSession(headers={"Authorization": f"Bearer {TOKEN}"}) as s:
        async with s.get(f"http://127.0.0.1:8099/chiamate/{partita['call_id']}?attendi=40") as r:
            esito = await r.json()
    print("CONCORRENTE FINITA", esito["stato"], esito["errore"])
    assert esito["stato"] == "non_risponde"

    # Musica d'attesa (12 s di tono, poi silenzio): non deve riattaccare durante il tono.
    _, _, avvio, esito, _ = await client_mcp("0555555", {"destinatario": "Linea in attesa"})
    print("ATTESA", esito["stato"], esito["motivo_chiusura"], esito["durata_conversazione_secondi"], "s")
    assert esito["stato"] == "conclusa" and esito["motivo_chiusura"] == "silenzio"
    assert esito["durata_conversazione_secondi"] >= 15, "ha riattaccato durante l'attesa"

    # Menu automatico: l'assistente preme 1 e il FRITZ!Box finto lo riceve.
    FILE_DTMF.unlink(missing_ok=True)
    _, _, avvio, esito, _ = await client_mcp("0444444", {"destinatario": "Menu automatico"})
    premuto = FILE_DTMF.read_text().strip() if FILE_DTMF.exists() else None
    print("MENU", esito["stato"], esito["riassunto"], "tasto ricevuto:", premuto)
    assert ("premi_tasti", {"risultato": "Tasti premuti: 1. Ascolta cosa succede."}) in sum(STATS["tool_responses"], [])
    assert premuto == "1", "il tasto non è arrivato al FRITZ!Box"
    assert esito["stato"] == "conclusa" and esito["obiettivo_raggiunto"] is True

    assert json.loads((DIR_TEST / "chiamate.json").read_text(encoding="utf-8")), "storico vuoto"
    print("TUTTI I TEST OK")
    compito.cancel()
    subprocess.run(["asterisk", "-rx", "core stop now"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


if __name__ == "__main__":
    fritz, conf_fritz = avvia_fritzbox_finto()
    try:
        asyncio.run(test())
    except BaseException:
        print("---- ultime righe del FRITZ!Box finto ----")
        print("".join((DIR_TEST / "fritzbox.log").read_text(errors="replace").splitlines(True)[-40:]))
        raise
    finally:
        ferma_fritzbox_finto(fritz, conf_fritz)
