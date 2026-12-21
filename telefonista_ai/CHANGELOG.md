# Changelog

## 0.6.2

- Voce dell'assistente più fluida: prima di parlare si accumulano 200 ms di audio
  (prima erano 100) e, se a metà frase la voce di Gemini arriva in ritardo, invece di
  mandare silenzi sparsi si aspetta di riaccumulare la riserva, che per il resto della
  chiamata si allunga fino a 600 ms.
- A fine chiamata il log riporta una riga "Audio:" con i secondi di voce, i vuoti di
  riserva e i ritardi di invio verso Asterisk, per capire da dove vengono gli scatti.

## 0.6.1

- Controllo delle opzioni già al salvataggio: `paese` si sceglie da un menu a tendina,
  e Home Assistant non salva una voce di `paesi_consentiti` con un codice di paese, un
  prefisso o un tipo sbagliati (es. `UK`, `GB:fissi`).
- Avviso nel log se `paese` non è un codice valido (prima si usava IT senza dirlo).

## 0.6.0

- Tipi di numero per paese: in `paesi_consentiti` si può scrivere `GB:fisso` per
  ammettere solo i fissi di quel paese. Così si descrive un'offerta come "Italia fissi e
  cellulari, estero solo fissi". I paesi scritti senza tipi usano `tipi_consentiti`.
- Un codice di paese ora vale solo per quel paese: `GB` non include più Guernsey,
  Jersey e Isola di Man, e `US` non include i Caraibi che usano il +1. Per ammettere
  tutti i paesi di un prefisso si scrive il prefisso (`+44`).
- All'avvio il log elenca paese per paese i tipi ammessi.

## 0.5.1

- Telefonate al proprietario: se il numero chiamato è il tuo (`telefono_richiamata`),
  l'assistente sa che sta chiamando te. Niente presentazioni né convenevoli: ti saluta
  per nome, ti dà del tu e va subito alla domanda. L'esito ha il campo
  `chiama_il_cliente`.

## 0.5.0

- Numeri internazionali: tre nuove opzioni decidono cosa si può chiamare.
  `paese` è il paese della linea, `paesi_consentiti` i paesi chiamabili (codici come
  `CH` o prefissi come `+41`), `tipi_consentiti` i tipi di numero (fisso, cellulare,
  numero verde, costo condiviso, VoIP). I valori predefiniti sono quelli di prima:
  linea italiana, solo fissi e cellulari italiani.
- Il controllo usa libphonenumber (Google): conosce i piani di numerazione di tutti i
  paesi. Emergenza e numeri a tariffa maggiorata restano sempre vietati.
- I numeri esteri si compongono con il prefisso internazionale del paese della linea
  (es. `0044…` dall'Italia). All'avvio il log dice quali prefissi e tipi sono ammessi.
- L'errore restituito a Muse spiega quale opzione blocca il numero.

## 0.4.0

- Nuovo parametro `lingua` di `telefona` (`it` predefinita, `en`, `fr`, `de`, `es`, `pt`,
  `nl` o il nome di una lingua): l'assistente parla con chi risponde in quella lingua e
  scrive l'esito in italiano. I numeri da dettare non vengono più scritti in parole
  italiane quando la lingua è un'altra.
- Segreterie riconosciute meglio: l'assistente ascolta prima di presentarsi, distingue
  segreteria e messaggio dell'operatore ("numero non raggiungibile") e riattacca subito,
  senza parlare. Il nuovo campo `risposta` dell'esito dice chi ha risposto: `persona`,
  `segreteria` o `messaggio_operatore`.

## 0.3.7

- Tolto il falso `ERROR Errore nell'audio in arrivo` a fine telefonata: arrivava
  quando l'ultimo pezzo di audio trovava la sessione Gemini già chiusa.

## 0.3.6

- Prenotazioni e appuntamenti contano solo se l'altra persona li conferma in modo
  esplicito: se non lo dice chiaramente, l'assistente lo chiede con una domanda breve
  sul punto essenziale ("Quindi mi conferma sabato alle nove?"), senza riepilogare tutto.
  `obiettivo_raggiunto` è vero solo con quella conferma.

## 0.3.5

- Numeri dettati piano: l'assistente detta i numeri di telefono una cifra alla volta,
  a gruppi di tre o quattro con una pausa, aspetta un cenno e offre di ripeterli.
  Il `telefono_richiamata` arriva nelle istruzioni già diviso in gruppi e scritto
  come va pronunciato ("tre, quattro, zero... nove, tre, uno... cinque, uno, nove, sei").

## 0.3.4

- Telefonate più naturali: l'assistente non fa più il riepilogo di tutti i dati prima
  di chiudere. Al massimo riprende in poche parole il punto essenziale, e chiede di
  ripetere solo quello che non ha capito.
- Esclusi dalla scelta automatica i modelli Live di sola trascrizione e di robotica.

## 0.3.3

- Corretto l'errore `HTTP 404` a ogni telefonata: la libreria google-genai 3.x usa di
  default l'API `v1`, dove il WebSocket del Live API non esiste. Ora l'app usa `v1beta`,
  sia per la connessione sia per l'elenco dei modelli Live.
- Se Google non elenca nessun modello Live per la chiave, il log lo dice.

## 0.3.2

- `gemini_modello: auto` (nuovo predefinito): l'app chiede a Google quali modelli
  supportano il Live API con la tua chiave, li scrive nel log e usa il primo che
  accetta la connessione. Se un modello è ritirato (HTTP 404) o non è nel tuo piano
  (quota), passa da solo al successivo prima di comporre il numero, e ricorda
  quello che funziona.
- Un nome scritto a mano in `gemini_modello` ha ancora la precedenza, se Google lo offre.

## 0.3.1

- Immagini già pronte su ghcr.io per amd64 e aarch64 (Yellow): Home Assistant le scarica
  invece di costruirle, e l'installazione passa da 10-20 minuti a uno o due.
- La CI costruisce le immagini su runner nativi, esegue il test end-to-end dentro
  ciascuna e le pubblica da main solo per le versioni nuove, con il rilascio su GitHub.

## 0.3.0

- Endpoint MCP spostato su `/telefonista-ai/mcp` (sempre sulla porta dedicata 8098,
  separata da Home Assistant). Il vecchio `/mcp` non risponde più: aggiorna l'URL in Muse.
- L'assistente conosce data e ora (fuso di Home Assistant), così capisce "domani" o
  "sabato" e conferma le date con giorno e numero.
- Attesa con musica: l'audio in arrivo conta come attività, quindi l'assistente non
  riattacca più dopo 60 secondi di musica d'attesa. Il limite di silenzio vero è 90 secondi.
- Menu automatici: nuovo strumento `premi_tasti` con cui Gemini preme i tasti (toni DTMF).
- L'esito riporta `motivo_chiusura`.
- Log puliti: Asterisk carica solo i moduli che servono (48 invece di 335) e non
  scrive più decine di errori innocui all'avvio; i dettagli solo con `livello_log: debug`.
- L'esito completo (nomi, dettagli) non finisce più nel log, se non in debug.
- Messaggio chiaro se `fritzbox_host` è sbagliato, invece di un errore Python.

## 0.2.0

- Una sola telefonata alla volta anche con richieste simultanee (prima due
  richieste nello stesso istante potevano partire entrambe).
- I campi `destinatario`, `obiettivo` e `informazioni` accettano anche liste o
  numeri e hanno una lunghezza massima: prima una lista faceva fallire la chiamata.
- Confronto del token dell'API locale a tempo costante, come per l'MCP.
- Nomi e descrizioni delle opzioni in italiano e inglese nella scheda
  Configurazione.
- Documentazione completa nella scheda Documentazione (MCP, rest_command, esiti,
  problemi comuni).
- Test: unit test e test end-to-end eseguibile dentro l'immagine dell'add-on,
  con CI su GitHub Actions.

## 0.1.0

- Prima versione: Asterisk registrato sul FRITZ!Box, bridge audio verso Gemini
  Live, server MCP con `telefona` ed `esito_telefonata`.
