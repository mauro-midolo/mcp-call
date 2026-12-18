import asyncio
from types import SimpleNamespace

import modelli


class Pagina:
    def __init__(self, voci):
        self.voci = voci

    def __aiter__(self):
        async def gen():
            for v in self.voci:
                yield v
        return gen()


class ClientFinto:
    def __init__(self, voci=None, errore=None):
        async def elenca(config=None):
            if errore:
                raise errore
            return Pagina(voci or [])
        self.aio = SimpleNamespace(models=SimpleNamespace(list=elenca))


def m(nome, *azioni):
    return SimpleNamespace(name=f"models/{nome}", supported_actions=list(azioni))


def test_ordina_preferisce_i_nomi_noti_ed_esclude_traduzione():
    nomi = ["models/gemini-zeta-live-preview", "models/gemini-4-live-translate",
            "models/gemini-3.8-live", "models/gemini-live-1", "models/gemini-9-live"]
    assert modelli.ordina(nomi) == ["gemini-live-1", "gemini-3.8-live", "gemini-9-live",
                                    "gemini-zeta-live-preview"]


def test_errore_di_modello():
    assert modelli.errore_di_modello(Exception("server rejected WebSocket connection: HTTP 404"))
    assert modelli.errore_di_modello(Exception("1008 models/x is not found"))
    assert modelli.errore_di_modello(Exception("429 RESOURCE_EXHAUSTED"))
    assert not modelli.errore_di_modello(Exception("API key not valid. 404"))
    assert not modelli.errore_di_modello(Exception("connessione rifiutata"))


def test_auto_usa_solo_i_modelli_live_dell_elenco():
    client = ClientFinto([m("gemini-flash", "generateContent"),
                          m("gemini-3.8-live", "bidiGenerateContent"),
                          m("gemini-live-1", "bidiGenerateContent")])
    scelta = modelli.SceltaModello("auto")
    asyncio.run(scelta.aggiorna(client))
    assert scelta.candidati() == ["gemini-live-1", "gemini-3.8-live"]
    scelta.segna_funzionante("gemini-3.8-live")
    assert scelta.candidati()[0] == "gemini-3.8-live"


def test_modello_configurato_non_disponibile_viene_saltato():
    client = ClientFinto([m("gemini-live-1", "bidiGenerateContent")])
    scelta = modelli.SceltaModello("gemini-ritirato")
    asyncio.run(scelta.aggiorna(client))
    assert scelta.candidati() == ["gemini-live-1"]


def test_modello_configurato_disponibile_ha_la_precedenza():
    client = ClientFinto([m("gemini-live-1", "bidiGenerateContent"),
                          m("gemini-3.8-live", "bidiGenerateContent")])
    scelta = modelli.SceltaModello("gemini-3.8-live")
    asyncio.run(scelta.aggiorna(client))
    assert scelta.candidati() == ["gemini-3.8-live", "gemini-live-1"]


def test_senza_elenco_prova_il_configurato_poi_i_nomi_noti():
    scelta = modelli.SceltaModello("gemini-mio")
    asyncio.run(scelta.aggiorna(ClientFinto(errore=RuntimeError("rete assente"))))
    assert scelta.candidati()[0] == "gemini-mio"
    assert scelta.candidati()[1:] == modelli.PREFERITI


def test_il_client_usa_l_api_v1beta_dove_esiste_il_live():
    client = modelli.nuovo_client("chiave-finta")
    assert client._api_client._http_options.api_version == "v1beta"
