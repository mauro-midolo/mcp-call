import asyncio

import numpy as np

import chiamata


def test_livello_audio():
    assert chiamata.livello_audio(np.zeros(160, dtype="<i2")) == 0.0
    assert chiamata.livello_audio(np.array([], dtype="<i2")) == 0.0
    tono = (np.sin(np.arange(160) / 3) * 5000).astype("<i2")
    assert chiamata.livello_audio(tono) > chiamata.SOGLIA_SUONO
    fruscio = (np.random.default_rng(1).normal(0, 50, 160)).astype("<i2")
    assert chiamata.livello_audio(fruscio) < chiamata.SOGLIA_SUONO


class AMIFinto:
    def __init__(self):
        self.azioni = []

    async def azione(self, nome, **campi):
        self.azioni.append((nome, campi))
        return {"Response": "Success"}


def nuova(ami):
    return chiamata.Chiamata(opz=None, dati={}, numero="051123456", ami=ami, client=None)


def test_premi_tasti_filtra_e_usa_il_canale(monkeypatch):
    async def senza_attesa(_):
        return None
    monkeypatch.setattr(chiamata.asyncio, "sleep", senza_attesa)
    ami = AMIFinto()
    ch = nuova(ami)

    async def prova():
        assert "errore" in await ch._premi_tasti("1")          # linea non ancora collegata
        ch.segnala_originate("Success", 0, "Local/051123456@telefonista-uscita-00000001;1")
        assert "errore" in await ch._premi_tasti("abc")        # nessun tasto valido
        risultato = await ch._premi_tasti("1 2#x")
        assert risultato == {"risultato": "Tasti premuti: 12#. Ascolta cosa succede."}
    asyncio.run(prova())
    assert [c["Digit"] for _, c in ami.azioni] == ["1", "2", "#"]
    assert {c["Channel"] for _, c in ami.azioni} == {"Local/051123456@telefonista-uscita-00000001;1"}


def test_audio_dopo_la_chiusura_della_sessione_non_e_un_errore(caplog):
    import audiosocket as aso
    from websockets.exceptions import ConnectionClosedOK
    from websockets.frames import Close

    class SessioneChiusa:
        async def send_realtime_input(self, **_):
            raise ConnectionClosedOK(Close(1000, ""), Close(1000, ""), True)

    class WriterFinto:
        def write(self, _):
            pass

        def close(self):
            pass

    async def prova():
        ch = nuova(AMIFinto())
        ch._sessione = SessioneChiusa()
        reader = asyncio.StreamReader()
        reader.feed_data(aso.frame(aso.TIPO_AUDIO, b"\x10\x27" * 1000))
        reader.feed_eof()
        await ch.gestisci_audiosocket(reader, WriterFinto())

    with caplog.at_level("INFO", logger="telefonista.chiamata"):
        asyncio.run(prova())
    assert not [r for r in caplog.records if r.levelname == "ERROR"]
