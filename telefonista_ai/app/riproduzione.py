"""Riserva (jitter buffer) per la voce di Gemini verso la linea telefonica.

Gemini manda l'audio a pezzi e non sempre più veloce del tempo reale: se la riserva
si svuota a metà frase, sulla linea finisce del silenzio e la voce arriva a scatti.
Qui si accumula un po' di audio prima di iniziare a parlare e, se la riserva si
svuota a metà frase, si aspetta di riaccumularla (allungandola un po' per il resto
della chiamata) invece di mandare pezzi sparsi.
"""
from dataclasses import dataclass, field

BYTE_PER_FRAME = 320       # 20 ms a 8 kHz, 16 bit
BYTE_PER_SECONDO = 16000


def _byte(ms: int) -> int:
    return ms * BYTE_PER_SECONDO // 1000 // 2 * 2


@dataclass
class Riproduzione:
    avvio_ms: int = 200         # audio da accumulare prima di iniziare a parlare
    massimo_ms: int = 600       # fin dove può crescere la riserva dopo i vuoti
    passo_ms: int = 100         # quanto cresce a ogni vuoto
    attesa_fine: float = 0.3    # senza audio nuovo per tanto, la frase è finita
    pausa_voluta: float = 1.0   # un buco più lungo è una pausa (es. uno strumento), non un vuoto

    buffer: bytearray = field(default_factory=bytearray)
    in_corso: bool = False
    turno_finito: bool = True
    svuotato: bool = False      # finita la riserva a metà frase
    ultima: float = 0.0         # quando è arrivato l'ultimo pezzo di audio
    vuoti: int = 0
    byte_ricevuti: int = 0

    def __post_init__(self):
        self.avvio = _byte(self.avvio_ms)

    @property
    def riserva_ms(self) -> int:
        return self.avvio * 1000 // BYTE_PER_SECONDO

    @property
    def secondi_ricevuti(self) -> float:
        return self.byte_ricevuti / BYTE_PER_SECONDO

    def aggiungi(self, dati: bytes, ora: float) -> bool:
        """Aggiunge audio a 8 kHz. Restituisce True se prima c'era stato un vuoto."""
        vuoto = self.svuotato and not self.turno_finito and ora - self.ultima < self.pausa_voluta
        if vuoto:
            self.vuoti += 1
            self.avvio = min(self.avvio + _byte(self.passo_ms), _byte(self.massimo_ms))
        self.svuotato = False
        self.turno_finito = False
        self.buffer += dati
        self.byte_ricevuti += len(dati)
        self.ultima = ora
        return vuoto

    def fine_turno(self) -> None:
        """Gemini ha finito di parlare: quello che resta si manda senza aspettare."""
        self.turno_finito = True
        self.svuotato = False

    def interrompi(self) -> None:
        """L'interlocutore ha parlato sopra: si butta quello che restava da dire."""
        self.buffer.clear()
        self.in_corso = False
        self.svuotato = False
        self.turno_finito = True

    def prossimo_frame(self, ora: float) -> bytes | None:
        """I prossimi 20 ms da mandare sulla linea, oppure None per il silenzio."""
        fermo = self.turno_finito or ora - self.ultima > self.attesa_fine
        if not self.in_corso:
            if len(self.buffer) >= self.avvio or (self.buffer and fermo):
                self.in_corso = True
            else:
                return None
        if len(self.buffer) >= BYTE_PER_FRAME:
            pezzo = bytes(self.buffer[:BYTE_PER_FRAME])
            del self.buffer[:BYTE_PER_FRAME]
            return pezzo
        if self.buffer and fermo:
            pezzo = bytes(self.buffer).ljust(BYTE_PER_FRAME, b"\0")
            self.buffer.clear()
            self.in_corso = False
            return pezzo
        # Riserva finita (o quasi) mentre Gemini sta ancora parlando: si riaccumula.
        self.in_corso = False
        self.svuotato = not fermo
        return None
