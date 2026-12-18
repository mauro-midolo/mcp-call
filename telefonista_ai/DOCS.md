# Telefonista AI

Fa telefonare un assistente vocale (Gemini Live, piano gratuito) dalla linea fissa
del FRITZ!Box, per svolgere un compito (prenotazioni, informazioni, appuntamenti)
e restituire un esito con i dati richiesti.

- L'API ascolta solo su `127.0.0.1:<porta_api>` ed è pensata per Home Assistant (`rest_command`).
- Sono ammessi solo numeri italiani fissi (0...) e cellulari (3...).
- Una telefonata alla volta.

Opzioni principali:

| Opzione | Cosa mettere |
|---|---|
| fritzbox_host | IP del FRITZ!Box (es. 192.168.0.1) |
| sip_utente / sip_password | Utente e password del telefono IP creato sul FRITZ!Box |
| gemini_api_key | Chiave gratuita di Google AI Studio |
| token_api | Una stringa casuale lunga (la stessa va in secrets.yaml di HA) |
| nome_cliente | Il nome con cui l'assistente si presenta ("assistente virtuale di ...") |
| telefono_richiamata | Numero da lasciare se chiedono un recapito (facoltativo) |

Controllo rapido: dal terminale di HA `curl -s http://127.0.0.1:8099/salute`.
