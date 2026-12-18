# Telefonista AI — add-on per Home Assistant

Un assistente vocale (Gemini Live, piano gratuito) che telefona dalla linea fissa del
FRITZ!Box per svolgere un compito qualsiasi e restituisce un esito personalizzato.
Si usa da Meta Muse (o da qualunque client MCP) tramite il server MCP integrato.

```
Muse ──MCP (Tailscale, token Bearer)──► add-on sullo Yellow
                                         ├─ Asterisk ──SIP──► FRITZ!Box ──► linea fissa
                                         └─ bridge Python ◄──audio──► Gemini Live
```

- Strumenti MCP: `telefona` (numero, destinatario, obiettivo, informazioni, dati_da_raccogliere)
  ed `esito_telefonata` (call_id, attendi_secondi).
- Endpoint MCP: `http://<host>:8098/mcp`, header `Authorization: Bearer <token_api>`.
- Solo numeri italiani fissi (0…) e cellulari (3…), una telefonata alla volta.

Installazione: Impostazioni → Componenti aggiuntivi → Store → ⋮ → Repository → URL di questo repository.
Configurazione: vedi `telefonista_ai/DOCS.md`.

`tests/harness.py` è un test end-to-end (Asterisk reale + FRITZ!Box simulato + Gemini simulato).
