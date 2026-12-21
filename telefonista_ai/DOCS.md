# Telefonista AI

> Progetto in fase di sviluppo: non ancora provato con un FRITZ!Box e una linea veri.

Un assistente vocale (Gemini Live, piano gratuito) telefona dalla linea fissa del
FRITZ!Box, svolge un compito (prenotazioni, informazioni, appuntamenti) e
restituisce un esito con i dati richiesti. Si comanda da Muse o da qualunque
client MCP, oppure da Home Assistant con `rest_command`.

Durante la telefonata l'assistente conosce data e ora (per capire "domani" o
"sabato"), resta in linea se lo mettono in attesa con la musica e sa scegliere nei
menu automatici ("premi 1 per…") premendo i tasti del telefono. Riconosce le
segreterie e i messaggi dell'operatore e riattacca senza lasciare messaggi.
Se il numero chiamato è il tuo (`telefono_richiamata`), l'assistente sa che sta
chiamando te: niente presentazioni, ti saluta per nome e va subito alla domanda.
Così Muse può telefonarti per chiederti qualcosa.
Con il parametro `lingua` (`en`, `fr`, `de`, `es`…) parla in un'altra lingua;
l'esito resta in italiano.

Limiti voluti: si chiamano solo i paesi e i tipi di numero scelti nelle opzioni
(di base fissi e cellulari italiani), mai emergenza o numeri a tariffa maggiorata,
una telefonata alla volta, durata massima configurabile, mai pagamenti o dati di carte.
L'assistente si presenta sempre come "assistente virtuale di <nome_cliente>".

## Prima di installare

1. **Telefono IP sul FRITZ!Box**: Telefonia → Dispositivi telefonici → Configura
   nuovo dispositivo → Telefono → LAN/WLAN (telefono IP). Annota nome utente e
   password; come numero in uscita scegli la linea fissa.
2. **Chiave Gemini**: crea una chiave gratuita su
   [Google AI Studio](https://aistudio.google.com/apikey), in un progetto senza
   fatturazione.
3. **Token**: genera una stringa casuale, per esempio con `openssl rand -hex 24`.

## Opzioni

| Opzione | Cosa mettere |
|---|---|
| `fritzbox_host` | IP del FRITZ!Box (es. `192.168.0.1` o `192.168.178.1`) |
| `sip_utente` / `sip_password` | Utente e password del telefono IP |
| `gemini_api_key` | Chiave di Google AI Studio |
| `gemini_modello` | `auto` (consigliato): l'app chiede a Google quali modelli Live puoi usare e prende il primo che funziona. Oppure il nome esatto di un modello |
| `voce` | Voce di Gemini, es. `Kore` o `Charon` |
| `nome_cliente` | Nome con cui l'assistente si presenta |
| `telefono_richiamata` | Facoltativo: numero da lasciare se chiedono un recapito |
| `paese` | Paese della tua linea, codice a due lettere (`IT`, `CH`, `DE`, `GB`…). I numeri senza prefisso internazionale sono di questo paese |
| `paesi_consentiti` | Paesi che si possono chiamare: codici (`IT`, `CH`…) o prefissi (`+39`, `+41`…), anche con i tipi ammessi solo per quel paese (`GB:fisso`). Di base solo `IT` |
| `tipi_consentiti` | Tipi di numero per i paesi scritti senza tipi: `fisso`, `cellulare`, `numero_verde`, `costo_condiviso`, `voip`. Di base fisso e cellulare |
| `token_api` | Token Bearer per MCP e API (almeno 16 caratteri) |
| `webhook_id` | Facoltativo: webhook di HA che riceve l'esito a fine chiamata |
| `secondi_squillo` | Quanto lasciar squillare (15–90) |
| `durata_massima_secondi` | Durata massima della conversazione (60–900) |
| `ip_locale` | Lascia vuoto; vedi "Problemi comuni" |
| porte | `porta_sip` 5070, `porta_api` 8099, `porta_mcp` 8098, RTP da 16400 |

Dopo l'avvio, nella scheda **Log** deve comparire
`Registrato sul FRITZ!Box come telefono IP ... pronto a telefonare`.

## Uso con Muse (MCP)

- Endpoint: `http://<host di Home Assistant>:8098/telefonista-ai/mcp` (Streamable HTTP).
  È su una porta dedicata, separata da quella di Home Assistant (8123): non passa dal
  percorso principale di HA né dall'accesso remoto.
- Header: `Authorization: Bearer <token_api>`.
- Strumenti:
  - `telefona`: `numero`, `destinatario`, `obiettivo`, `informazioni`,
    `dati_da_raccogliere` (lista). Risponde subito con un `call_id`.
  - `esito_telefonata`: `call_id` (vuoto = ultima), `attendi_secondi` (max 55).
    Va richiamato finché `stato` non è più `in_corso`.

Il server MCP ascolta su tutte le interfacce ed è protetto dal token. Per
raggiungerlo da fuori casa usa Tailscale e limita l'accesso alla porta 8098 con
le ACL.

## Quali numeri si possono chiamare

Il numero viene controllato con libphonenumber, la libreria di Google usata da
Android, che conosce i piani di numerazione di tutti i paesi. Passa solo se:

1. è un numero valido;
2. il suo paese è in `paesi_consentiti`;
3. il suo tipo (fisso, cellulare, numero verde…) è tra quelli ammessi per quel
   paese: quelli scritti dopo i due punti (`GB:fisso`) oppure, se non ce ne sono,
   quelli di `tipi_consentiti`.

Home Assistant controlla questi campi quando premi **Salva**: `paese` si sceglie da
un menu a tendina e una voce di `paesi_consentiti` scritta male (per esempio `UK`
invece di `GB`, o `GB:fissi`) non viene salvata. Il messaggio d'errore è quello
standard di Home Assistant ("does not match regular expression") seguito dalla voce
sbagliata.

Un codice a due lettere vale solo per quel paese: `GB` è il Regno Unito, non
Guernsey o Jersey, e `US` sono gli Stati Uniti, non i Caraibi che usano anch'essi
il +1 (alcuni sono noti per le truffe "squillo e richiama"). Un prefisso come `+44`
vale invece per tutti i paesi che lo usano.

**Sempre vietati**, qualunque cosa ci sia nelle opzioni: numeri di emergenza
(112, 113, 118, 999, 911…), numeri a tariffa maggiorata (899, 892…), numeri
non validi. Se Muse chiede un numero non ammesso riceve un errore che spiega quale
opzione lo blocca.

Esempio di un'offerta tipica: in Italia fissi e cellulari, all'estero solo i
fissi dei paesi inclusi (i cellulari stranieri si pagano):

```yaml
paese: IT
paesi_consentiti:
  - IT
  - FR:fisso
  - DE:fisso
  - ES:fisso
  - CH:fisso
  - GB:fisso
  - US:fisso
  - CA:fisso
tipi_consentiti:
  - fisso
  - cellulare
```

Attenzione a Stati Uniti e Canada: lì fissi e cellulari hanno numeri dello stesso
tipo e non si possono distinguere, quindi con `US:fisso` passano anche i cellulari.

Le chiamate internazionali possono costare care e non sempre sono incluse nel
piano della linea; alcuni prefissi esteri vengono usati per truffe a pagamento.
Aggiungi solo i paesi che ti servono davvero. I numeri esteri vengono composti
sul FRITZ!Box con il prefisso internazionale (es. `0044…` dall'Italia).

## Uso da Home Assistant (rest_command)

L'API ascolta solo su `127.0.0.1:8099`. In `secrets.yaml`:

```yaml
telefonista_auth: "Bearer IL_TUO_TOKEN_API"
```

In `configuration.yaml`:

```yaml
rest_command:
  telefonista_chiama:
    url: http://127.0.0.1:8099/chiamate
    method: POST
    headers:
      Authorization: !secret telefonista_auth
    content_type: application/json
    payload: >-
      {{ {"numero": numero, "destinatario": destinatario | default(""),
          "obiettivo": obiettivo, "informazioni": informazioni | default(""),
          "dati_da_raccogliere": dati | default([])} | to_json }}
```

L'esito arriva al webhook indicato in `webhook_id` (trigger "Webhook" in
un'automazione), oppure con `GET /chiamate/<call_id>?attendi=30`.

Controllo rapido dal terminale di HA: `curl -s http://127.0.0.1:8099/salute`.

## Esiti possibili

`stato`: `in_corso`, `conclusa`, `non_risponde`, `occupato`,
`linea_non_disponibile`, `annullata`, `errore`. Con `conclusa` trovi
`obiettivo_raggiunto`, `riassunto`, `dati_raccolti` (un campo per ogni dato
richiesto), `note`, `trascrizione` e `risposta`: chi ha risposto (`persona`,
`segreteria` o `messaggio_operatore`, per esempio "numero non raggiungibile").

`motivo_chiusura` dice perché è finita: `terminata_dall_assistente`,
`riattaccato_dall_interlocutore`, `silenzio` (90 secondi senza voce né musica),
`durata_massima`, `errore_gemini`, oppure l'esito della chiamata (`dial_BUSY`…).

## Log

Con `livello_log: info` la scheda Log mostra solo i passaggi della telefonata e
gli avvisi di Asterisk. Con `debug` compaiono anche tutti i passi interni di
Asterisk e l'esito completo: utile per capire un problema, poi torna a `info`.

## Problemi comuni

| Sintomo | Cosa fare |
|---|---|
| "NON risulta registrato sul FRITZ!Box" | Controlla `fritzbox_host`, `sip_utente`, `sip_password` e che il telefono IP sia attivo |
| La chiamata parte ma non si sente nulla | Nel log leggi "IP di questo add-on verso il FRITZ!Box"; se non è l'IP di casa dello Yellow, scrivilo in `ip_locale` |
| Errore "1011" o "quota" | Quota gratuita di Gemini esaurita o modello non disponibile: controlla AI Studio |
| "modello Gemini non disponibile" | Metti `gemini_modello: auto`. All'avvio il log elenca i "Modelli Gemini Live disponibili con la tua chiave" |
| La voce dell'assistente arriva a scatti | A fine chiamata il log scrive una riga "Audio:". Molti "vuoti" significano che la voce arriva da Google in ritardo (connessione internet di casa: la riserva si allunga da sola fino a 600 ms); molti "frame inviati in ritardo" significano che lo Yellow è sovraccarico |
| "C'è già una telefonata in corso" | Aspetta la fine e chiedi l'esito |
| Porta occupata all'avvio | Cambia `porta_sip`, `porta_mcp` o `porta_api` |
