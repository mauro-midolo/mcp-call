"""Test end-to-end: add-on reale + Asterisk reale + FRITZ!Box finto (Asterisk con Echo) + Gemini finto.
Le chiamate MCP passano dal client MCP ufficiale."""
import asyncio
import json
import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, "/home/claude/telefonista-ai/telefonista_ai/app")
os.environ["OPZIONI_PATH"] = "/home/claude/test/options.json"
os.environ["STORICO_PATH"] = "/home/claude/test/chiamate.json"

TOKEN = "token-di-prova-1234567890"
json.dump({
    "fritzbox_host": "127.0.0.2", "sip_utente": "telefonista", "sip_password": "segreta;123",
    "gemini_api_key": "finta", "token_api": TOKEN, "nome_cliente": "Mauro",
    "webhook_id": "prova", "url_home_assistant": "http://127.0.0.1:18123",
    "secondi_squillo": 15, "ip_locale": "127.0.0.1", "livello_log": "info",
}, open("/home/claude/test/options.json", "w"))

from aiohttp import web  # noqa: E402
from google.genai import types  # noqa: E402

import chiamata  # noqa: E402
import main  # noqa: E402

STATS = {"input_bytes": 0, "input_loud_chunks": 0, "tool_responses": [], "config": None}
WEBHOOK = []


class SessioneFinta:
    def __init__(self, config):
        STATS["config"] = config
        self.coda: asyncio.Queue = asyncio.Queue()
        self.avviato = False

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
        if not self.avviato:
            self.avviato = True
            asyncio.create_task(self._copione())

    async def send_client_content(self, **kw):
        STATS["nudge"] = True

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
                "orario_confermato": "21:00", "serve_una_caparra": "no"})])))
        await asyncio.sleep(0.3)
        await self.coda.put(types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=[
            types.FunctionCall(id="a2", name="termina_chiamata", args={})])))

    async def receive(self):
        while True:
            msg = await self.coda.get()
            yield msg
            if msg.server_content and msg.server_content.turn_complete:
                return


chiamata.apri_sessione = lambda client, modello, config: SessioneFinta(config)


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
    from mcp.client.streamable_http import streamable_http_client, create_mcp_http_client
    import httpx2
    http = create_mcp_http_client(headers={"Authorization": f"Bearer {TOKEN}"}, timeout=httpx2.Timeout(120, read=120))
    async with streamable_http_client("http://127.0.0.1:8098/mcp", http_client=http) as (r, w, *_):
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
            esito = await s.call_tool("esito_telefonata", {"call_id": avvio_d.get("call_id", ""), "attendi_secondi": 40})
            return init, [t.name for t in strumenti.tools], avvio_d, json.loads(esito.content[0].text), avvio.is_error


async def test():
    await finto_ha()
    compito = asyncio.create_task(main.principale())
    # attesa registrazione
    import aiohttp
    for _ in range(40):
        await asyncio.sleep(1)
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get("http://127.0.0.1:8099/salute") as r:
                    salute = await r.json()
            if salute["registrazione_fritzbox"] == "Registered":
                break
        except Exception:
            pass
    print("SALUTE", salute)
    assert salute["registrazione_fritzbox"] == "Registered"

    # auth MCP
    async with aiohttp.ClientSession() as s:
        async with s.post("http://127.0.0.1:8098/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}) as r:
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
    assert esito["dati_raccolti"] == {"orario confermato": "21:00", "serve una caparra?": "no"}
    assert STATS["input_loud_chunks"] > 5, "l'audio di Gemini non è tornato indietro dall'eco"
    await asyncio.sleep(1)
    print("WEBHOOK", len(WEBHOOK), WEBHOOK[-1]["stato"] if WEBHOOK else None)

    # occupato
    _, _, avvio, esito, _ = await client_mcp("0111111")
    print("OCCUPATO", esito["stato"], esito["riassunto"])
    assert esito["stato"] == "occupato"
    # numero non valido
    _, _, avvio, _, err = await client_mcp("+44 20 7946 0000")
    print("NON VALIDO", err, avvio)
    assert err and avvio["stato"] == "rifiutata"
    # nessuna risposta (squillo 15 s)
    _, _, avvio, esito, _ = await client_mcp("0222222")
    print("NON RISPONDE", esito["stato"], esito["riassunto"])
    assert esito["stato"] == "non_risponde"
    print("TUTTI I TEST OK")
    compito.cancel()
    os.system("asterisk -rx 'core stop now' >/dev/null 2>&1")


asyncio.run(test())
