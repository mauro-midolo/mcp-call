from riproduzione import BYTE_PER_FRAME, Riproduzione

VENTI_MS = 0.02


def voce(ms):
    return b"\x01\x00" * (ms * 8)


def suona(r, inizio, durata, arrivi=()):
    """Simula l'invio a 20 ms: arrivi = [(istante, ms di audio)]. Restituisce i frame (None = silenzio)."""
    arrivi = sorted(arrivi)
    uscita, t = [], inizio
    while t < inizio + durata - 1e-9:
        while arrivi and arrivi[0][0] <= t + 1e-9:
            istante, ms = arrivi.pop(0)
            r.aggiungi(voce(ms), istante)
        uscita.append(r.prossimo_frame(t))
        t += VENTI_MS
    return uscita


def test_aspetta_la_riserva_prima_di_parlare():
    r = Riproduzione()
    r.aggiungi(voce(100), 0.0)
    assert r.prossimo_frame(0.0) is None          # 100 ms < 200 ms di riserva
    r.aggiungi(voce(100), 0.05)
    assert r.prossimo_frame(0.06) is not None


def test_frase_breve_finita_parte_subito():
    r = Riproduzione()
    r.aggiungi(voce(60), 0.0)
    r.fine_turno()
    frame = [r.prossimo_frame(0.0) for _ in range(4)]
    assert [f is not None for f in frame] == [True, True, True, False]


def test_vuoto_a_meta_frase_riaccumula_e_allunga_la_riserva():
    r = Riproduzione()
    r.aggiungi(voce(200), 0.0)
    for i in range(10):                            # 200 ms suonati, riserva finita
        assert r.prossimo_frame(i * VENTI_MS) is not None
    assert r.prossimo_frame(0.2) is None and r.svuotato
    assert r.aggiungi(voce(100), 0.25)             # arriva altro audio: era un vuoto
    assert r.vuoti == 1 and r.riserva_ms == 300
    assert r.prossimo_frame(0.26) is None          # non riparte con 100 ms: aspetta la riserva
    r.aggiungi(voce(200), 0.3)
    assert r.prossimo_frame(0.3) is not None


def test_niente_buchi_se_l_audio_arriva_in_tempo_reale_a_scatti():
    """Pezzi da 100 ms ogni 100 ms con 60 ms di ritardo variabile: con la riserva non ci sono silenzi."""
    r = Riproduzione()
    arrivi = [(i * 0.1 + (0.06 if i % 3 == 1 else 0.0), 100) for i in range(20)]
    frame = suona(r, 0.0, 2.0, arrivi)
    inizio = next(i for i, f in enumerate(frame) if f is not None)
    parlato = frame[inizio:inizio + 80]
    assert all(f is not None for f in parlato)
    assert r.vuoti == 0


def test_interruzione_svuota():
    r = Riproduzione()
    r.aggiungi(voce(500), 0.0)
    assert r.prossimo_frame(0.0) is not None
    r.interrompi()
    assert r.prossimo_frame(0.02) is None and not r.buffer


def test_pausa_lunga_non_e_un_vuoto():
    r = Riproduzione()
    r.aggiungi(voce(40), 0.0)
    r.prossimo_frame(0.0); r.prossimo_frame(0.02)
    assert r.prossimo_frame(0.04) is None
    assert not r.aggiungi(voce(200), 2.0)          # 2 s dopo (es. uno strumento): non conta
    assert r.vuoti == 0 and r.riserva_ms == 200


def test_riserva_non_supera_il_massimo():
    r = Riproduzione()
    for i in range(10):
        r.svuotato, r.turno_finito, r.ultima = True, False, float(i)
        r.aggiungi(voce(20), i + 0.1)
    assert r.riserva_ms == 600


def test_frame_della_dimensione_giusta():
    r = Riproduzione()
    r.aggiungi(voce(250), 0.0)
    r.fine_turno()
    frame = [f for f in (r.prossimo_frame(0.0) for _ in range(20)) if f]
    assert len(frame) == 13 and all(len(f) == BYTE_PER_FRAME for f in frame)
