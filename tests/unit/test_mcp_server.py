import asyncio

from aiohttp.test_utils import TestClient, TestServer

import mcp_server

TOKEN = "t" * 32
P = mcp_server.PERCORSO


class ServizioFinto:
    def __init__(self):
        self.richieste = []

    async def nuova_chiamata(self, dati):
        self.richieste.append(dati)
        if dati["numero"] == "occupato":
            return 409, {"stato": "rifiutata", "errore": "C'è già una telefonata in corso"}
        return 200, {"call_id": "abc", "stato": "in_corso"}

    async def attendi_esito(self, call_id, secondi):
        return {"call_id": call_id, "stato": "conclusa", "attesa": secondi} if call_id != "nessuna" else None


def esegui(test):
    async def principale():
        servizio = ServizioFinto()
        async with TestClient(TestServer(mcp_server.crea_app(servizio, TOKEN))) as client:
            await test(client, servizio)
    asyncio.run(principale())


def rpc(metodo, parametri=None, id_=1):
    return {"jsonrpc": "2.0", "id": id_, "method": metodo, "params": parametri or {}}


AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_senza_token_401():
    async def t(client, _):
        r = await client.post(P, json=rpc("ping"))
        assert r.status == 401 and r.headers["WWW-Authenticate"] == "Bearer"
        r = await client.post(P, json=rpc("ping"), headers={"Authorization": "Bearer sbagliato"})
        assert r.status == 401
    esegui(t)


def test_initialize_e_lista_strumenti():
    async def t(client, _):
        r = await client.post(P, json=rpc("initialize", {"protocolVersion": "2025-06-18"}), headers=AUTH)
        corpo = await r.json()
        assert corpo["result"]["protocolVersion"] == "2025-06-18"
        assert corpo["result"]["serverInfo"]["name"] == "telefonista-ai"
        r = await client.post(P, json=rpc("initialize", {"protocolVersion": "1999-01-01"}), headers=AUTH)
        assert (await r.json())["result"]["protocolVersion"] in mcp_server.VERSIONI
        r = await client.post(P, json=rpc("tools/list"), headers=AUTH)
        nomi = [s["name"] for s in (await r.json())["result"]["tools"]]
        assert nomi == ["telefona", "esito_telefonata"]
    esegui(t)


def test_notifica_202_e_get_405():
    async def t(client, _):
        r = await client.post(P, json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=AUTH)
        assert r.status == 202
        r = await client.get(P, headers=AUTH)
        assert r.status == 405
    esegui(t)


def test_telefona_ed_esito():
    async def t(client, servizio):
        r = await client.post(P, json=rpc("tools/call", {"name": "telefona", "arguments": {
            "numero": "051123456", "obiettivo": "Prenotare", "extra": "ignorato"}}), headers=AUTH)
        risultato = (await r.json())["result"]
        assert risultato["isError"] is False and risultato["structuredContent"]["call_id"] == "abc"
        assert "extra" not in servizio.richieste[0]

        r = await client.post(P, json=rpc("tools/call", {"name": "telefona", "arguments": {
            "numero": "occupato", "obiettivo": "x"}}), headers=AUTH)
        assert (await r.json())["result"]["isError"] is True

        r = await client.post(P, json=rpc("tools/call", {"name": "esito_telefonata", "arguments": {
            "attendi_secondi": 999}}), headers=AUTH)
        esito = (await r.json())["result"]["structuredContent"]
        assert esito == {"call_id": "ultima", "stato": "conclusa", "attesa": 55}

        r = await client.post(P, json=rpc("tools/call", {"name": "esito_telefonata", "arguments": {
            "call_id": "nessuna"}}), headers=AUTH)
        assert (await r.json())["result"]["isError"] is True
    esegui(t)


def test_percorso_con_nome_del_servizio():
    async def t(client, _):
        assert P == "/telefonista-ai/mcp"
        r = await client.post("/mcp", json=rpc("ping"), headers=AUTH)
        assert r.status == 404  # il vecchio percorso generico non risponde più
        r = await client.post(P + "/", json=rpc("ping"), headers=AUTH)
        assert r.status == 200
    esegui(t)


def test_lotto_e_metodo_sconosciuto():
    async def t(client, _):
        r = await client.post(P, json=[rpc("ping", id_=1), rpc("boh", id_=2)], headers=AUTH)
        corpo = await r.json()
        assert corpo[0]["result"] == {} and corpo[1]["error"]["code"] == -32601
        r = await client.post(P, data="non json", headers=AUTH)
        assert r.status == 400
    esegui(t)
