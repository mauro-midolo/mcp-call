# Telefonista AI — add-on per Home Assistant

Un assistente vocale (Gemini Live, piano gratuito) che telefona dalla linea fissa del
FRITZ!Box per svolgere un compito qualsiasi e restituisce un esito personalizzato.
Si usa da Muse (o da qualunque client MCP) tramite il server MCP integrato, oppure da
Home Assistant con `rest_command`.

```
Muse ──MCP (Tailscale, token Bearer)──► add-on sullo Yellow
                                         ├─ Asterisk ──SIP──► FRITZ!Box ──► linea fissa
                                         └─ bridge Python ◄──audio──► Gemini Live
```

- Strumenti MCP: `telefona` (numero, destinatario, obiettivo, informazioni, dati_da_raccogliere)
  ed `esito_telefonata` (call_id, attendi_secondi).
- Endpoint MCP: `http://<host>:8098/mcp`, header `Authorization: Bearer <token_api>`.
- Solo numeri italiani fissi (0…) e cellulari (3…), una telefonata alla volta.

## Installazione

Impostazioni → Componenti aggiuntivi → Store → ⋮ → Repository → aggiungi
`https://github.com/mauro-midolo/mcp-call`, poi installa **Telefonista AI**.
La prima installazione costruisce l'immagine sullo Yellow (10–20 minuti).
Configurazione e uso: [`telefonista_ai/DOCS.md`](telefonista_ai/DOCS.md).

## Sviluppo

- `tests/unit/`: unit test veloci (`python -m pytest tests/unit`, con le dipendenze di
  `telefonista_ai/requirements.txt`).
- `tests/esegui_e2e.sh`: costruisce l'immagine dell'add-on e ci esegue dentro un test
  end-to-end con Asterisk reale, un FRITZ!Box finto (un secondo Asterisk con eco), un
  Gemini finto e il client MCP ufficiale. Serve Docker.
- La CI su GitHub Actions esegue lint dell'add-on, unit test ed end-to-end a ogni push.
