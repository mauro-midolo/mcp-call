"""Protocollo AudioSocket di Asterisk.

Ogni messaggio: 1 byte di tipo, 2 byte di lunghezza (big endian), dati.
L'audio è PCM lineare a 16 bit, 8 kHz, mono.
"""
import asyncio
import uuid

TIPO_FINE = 0x00
TIPO_UUID = 0x01
TIPO_DTMF = 0x03
TIPO_AUDIO = 0x10
TIPO_ERRORE = 0xFF

FREQUENZA = 8000
BYTE_PER_FRAME = 320  # 20 ms a 8 kHz, 16 bit
SILENZIO = bytes(BYTE_PER_FRAME)


def frame(tipo: int, dati: bytes = b"") -> bytes:
    return bytes([tipo]) + len(dati).to_bytes(2, "big") + dati


async def leggi_frame(reader: asyncio.StreamReader) -> tuple[int, bytes]:
    testa = await reader.readexactly(3)
    lunghezza = int.from_bytes(testa[1:3], "big")
    dati = await reader.readexactly(lunghezza) if lunghezza else b""
    return testa[0], dati


def uuid_da_bytes(dati: bytes) -> str:
    return str(uuid.UUID(bytes=dati))
