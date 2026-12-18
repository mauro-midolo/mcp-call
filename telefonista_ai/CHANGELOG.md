# Changelog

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
