# Telefonista AI — add-on per Home Assistant

> **Progetto in fase di sviluppo.** Funziona nei test automatici (Asterisk reale con FRITZ!Box e
> Gemini simulati), ma non è ancora stato provato con un FRITZ!Box e una linea veri.
> Opzioni e comportamento possono cambiare tra una versione e l'altra.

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
- Endpoint MCP: `http://<host>:8098/telefonista-ai/mcp` (porta dedicata, non sul percorso di Home Assistant), header `Authorization: Bearer <token_api>`.
- Paesi e tipi di numero chiamabili configurabili (di base fissi e cellulari italiani); emergenza e numeri a pagamento sempre vietati. Una telefonata alla volta.

## Installazione

Su Home Assistant OS: **Impostazioni → App → Installa app** → menu **⋮** → **Repository** →
**Aggiungi** `https://github.com/mauro-midolo/mcp-call`, poi installa **Telefonista AI** dallo
store delle app. Non dal Marketplace: quello non installa app (gli ex add-on).
Home Assistant scarica l'immagine già pronta da `ghcr.io` (amd64 o aarch64), senza costruirla
sullo Yellow: l'installazione richiede uno o due minuti.
Configurazione e uso: [`telefonista_ai/DOCS.md`](telefonista_ai/DOCS.md).

## Sviluppo

- `tests/unit/`: unit test veloci (`python -m pytest tests/unit`, con le dipendenze di
  `telefonista_ai/requirements.txt`).
- `tests/esegui_e2e.sh`: costruisce l'immagine dell'add-on e ci esegue dentro un test
  end-to-end con Asterisk reale, un FRITZ!Box finto (un secondo Asterisk con eco), un
  Gemini finto e il client MCP ufficiale. Serve Docker.
- La CI su GitHub Actions esegue a ogni push lint, unit test, build delle immagini amd64 e
  aarch64 (su runner nativi) e il test end-to-end dentro ciascuna.
- **Nuova versione:** alza `version` in `telefonista_ai/config.yaml`, aggiungi la voce nel
  CHANGELOG e fai push su `main`. La CI pubblica le immagini su `ghcr.io` e crea il rilascio
  `v<versione>` su GitHub. Una versione già pubblicata non viene mai sovrascritta.
