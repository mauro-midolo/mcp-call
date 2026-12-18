"""Client minimale per l'Asterisk Manager Interface (AMI)."""
import asyncio
import itertools
import logging
from typing import Awaitable, Callable

log = logging.getLogger("telefonista.ami")

Messaggio = dict[str, str | list[str]]


def _analizza(blocco: bytes) -> Messaggio:
    msg: Messaggio = {}
    for riga in blocco.decode("utf-8", "replace").split("\r\n"):
        if not riga or ":" not in riga:
            continue
        chiave, _, valore = riga.partition(":")
        chiave, valore = chiave.strip(), valore.strip()
        if chiave == "Output":
            msg.setdefault("Output", [])
            msg["Output"].append(valore)  # type: ignore[union-attr]
        else:
            msg[chiave] = valore
    return msg


class AMI:
    def __init__(self, host: str, porta: int, utente: str, segreto: str,
                 su_evento: Callable[[Messaggio], Awaitable[None]] | None = None):
        self.host, self.porta, self.utente, self.segreto = host, porta, utente, segreto
        self.su_evento = su_evento
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._in_attesa: dict[str, asyncio.Future] = {}
        self._contatore = itertools.count(1)
        self._lettore: asyncio.Task | None = None
        self.connesso = asyncio.Event()

    async def avvia(self) -> None:
        self._lettore = asyncio.create_task(self._ciclo())

    async def _ciclo(self) -> None:
        attesa = 1.0
        while True:
            try:
                self._reader, self._writer = await asyncio.open_connection(self.host, self.porta)
                await self._reader.readline()  # banner "Asterisk Call Manager/x.y"
                lettura = asyncio.create_task(self._leggi())
                risposta = await self.azione("Login", Username=self.utente, Secret=self.segreto,
                                             Events="on")
                if risposta.get("Response") != "Success":
                    raise RuntimeError(f"Login AMI rifiutato: {risposta.get('Message')}")
                log.info("Collegato ad Asterisk (AMI)")
                self.connesso.set()
                attesa = 1.0
                await lettura
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.debug("AMI non disponibile: %s", e)
            self.connesso.clear()
            for fut in self._in_attesa.values():
                if not fut.done():
                    fut.set_exception(ConnectionError("Connessione AMI persa"))
            self._in_attesa.clear()
            await asyncio.sleep(attesa)
            attesa = min(attesa * 2, 10.0)

    async def _leggi(self) -> None:
        assert self._reader
        while True:
            blocco = await self._reader.readuntil(b"\r\n\r\n")
            msg = _analizza(blocco)
            action_id = msg.get("ActionID")
            if "Response" in msg and isinstance(action_id, str) and action_id in self._in_attesa:
                fut = self._in_attesa.pop(action_id)
                if not fut.done():
                    fut.set_result(msg)
            elif "Event" in msg and self.su_evento:
                try:
                    await self.su_evento(msg)
                except Exception:  # noqa: BLE001
                    log.exception("Errore nella gestione di un evento AMI")

    async def azione(self, nome: str, timeout: float = 10.0, **campi: str) -> Messaggio:
        if not self._writer:
            raise ConnectionError("AMI non collegato")
        action_id = str(campi.pop("ActionID", None) or f"t{next(self._contatore)}")
        righe = [f"Action: {nome}", f"ActionID: {action_id}"]
        for chiave, valore in campi.items():
            if isinstance(valore, (list, tuple)):
                righe += [f"{chiave}: {v}" for v in valore]
            else:
                righe.append(f"{chiave}: {valore}")
        fut = asyncio.get_running_loop().create_future()
        self._in_attesa[action_id] = fut
        self._writer.write(("\r\n".join(righe) + "\r\n\r\n").encode())
        await self._writer.drain()
        return await asyncio.wait_for(fut, timeout)

    async def comando(self, cli: str) -> str:
        risposta = await self.azione("Command", Command=cli)
        output = risposta.get("Output", [])
        return "\n".join(output) if isinstance(output, list) else str(output)
