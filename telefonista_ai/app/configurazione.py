"""Lettura delle opzioni dell'add-on e generazione della configurazione di Asterisk."""
import json
import logging
import os
import secrets
import socket
from dataclasses import dataclass

log = logging.getLogger("telefonista.config")

OPZIONI_PATH = os.environ.get("OPZIONI_PATH", "/data/options.json")
ASTERISK_DIR = os.environ.get("ASTERISK_ETC", "/etc/asterisk")

PORTA_AMI = int(os.environ.get("PORTA_AMI", "5038"))
PORTA_AUDIOSOCKET = int(os.environ.get("PORTA_AUDIOSOCKET", "9092"))


@dataclass
class Opzioni:
    fritzbox_host: str
    sip_utente: str
    sip_password: str
    gemini_api_key: str
    gemini_modello: str
    voce: str
    nome_cliente: str
    telefono_richiamata: str
    token_api: str
    webhook_id: str
    secondi_squillo: int
    durata_massima_secondi: int
    ip_locale: str
    porta_sip: int
    porta_api: int
    porta_mcp: int
    porta_rtp_inizio: int
    url_home_assistant: str
    livello_log: str


def carica_opzioni() -> Opzioni:
    with open(OPZIONI_PATH, encoding="utf-8") as f:
        o = json.load(f)
    return Opzioni(
        fritzbox_host=str(o.get("fritzbox_host", "192.168.0.1")).strip(),
        sip_utente=str(o.get("sip_utente", "")).strip(),
        sip_password=str(o.get("sip_password", "")),
        gemini_api_key=str(o.get("gemini_api_key", "")).strip(),
        gemini_modello=str(o.get("gemini_modello", "gemini-3.8-live")).strip(),
        voce=str(o.get("voce", "Kore")).strip(),
        nome_cliente=str(o.get("nome_cliente", "")).strip(),
        telefono_richiamata=str(o.get("telefono_richiamata", "") or "").strip(),
        token_api=str(o.get("token_api", "")).strip(),
        webhook_id=str(o.get("webhook_id", "") or "").strip(),
        secondi_squillo=int(o.get("secondi_squillo", 40)),
        durata_massima_secondi=int(o.get("durata_massima_secondi", 420)),
        ip_locale=str(o.get("ip_locale", "") or "").strip(),
        porta_sip=int(o.get("porta_sip", 5070)),
        porta_api=int(o.get("porta_api", 8099)),
        porta_mcp=int(o.get("porta_mcp", 8098)),
        porta_rtp_inizio=int(o.get("porta_rtp_inizio", 16400)),
        url_home_assistant=str(o.get("url_home_assistant", "http://127.0.0.1:8123")).rstrip("/"),
        livello_log=str(o.get("livello_log", "info")).upper(),
    )


def controlla(o: Opzioni) -> list[str]:
    errori = []
    if not o.sip_utente:
        errori.append("Manca 'sip_utente' (nome utente del telefono IP creato sul FRITZ!Box).")
    if not o.sip_password:
        errori.append("Manca 'sip_password' (password del telefono IP creato sul FRITZ!Box).")
    if not o.gemini_api_key:
        errori.append("Manca 'gemini_api_key' (chiave gratuita da Google AI Studio).")
    if len(o.token_api) < 16:
        errori.append("'token_api' deve essere lungo almeno 16 caratteri (è il token Bearer per l'MCP).")
    return errori


def risolvi_ip(host: str) -> str:
    return socket.gethostbyname(host)


def ip_verso(destinazione_ip: str) -> str:
    """Indirizzo IP locale usato per raggiungere il FRITZ!Box (nessun pacchetto inviato)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((destinazione_ip, 5060))
        return s.getsockname()[0]
    finally:
        s.close()


def _escape(valore: str) -> str:
    # Nei file di Asterisk ';' inizia un commento.
    return valore.replace("\\", "\\\\").replace(";", "\\;")


def scrivi_config_asterisk(o: Opzioni, fritz_ip: str, mio_ip: str) -> str:
    """Scrive tutti i file di configurazione di Asterisk e restituisce la password AMI generata."""
    segreto_ami = secrets.token_hex(16)
    utente = _escape(o.sip_utente)
    password = _escape(o.sip_password)
    rtp_fine = o.porta_rtp_inizio + 100

    file = {
        "asterisk.conf": """[options]
verbose = 3
documentation_language = en_US
""",
        "modules.conf": """[modules]
autoload = yes
noload => chan_iax2.so
noload => chan_mgcp.so
noload => chan_skinny.so
noload => chan_unistim.so
noload => chan_ooh323.so
noload => chan_dahdi.so
noload => chan_motif.so
noload => chan_console.so
noload => chan_alsa.so
noload => chan_oss.so
noload => res_phoneprov.so
noload => res_pjsip_phoneprov_provider.so
noload => res_xmpp.so
noload => res_hep.so
noload => res_hep_pjsip.so
noload => res_hep_rtcp.so
noload => cdr_radius.so
noload => cel_radius.so
noload => res_snmp.so
noload => res_calendar.so
noload => res_calendar_caldav.so
noload => res_calendar_exchange.so
noload => res_calendar_icalendar.so
noload => res_calendar_ews.so
noload => res_config_ldap.so
noload => res_config_pgsql.so
noload => res_config_mysql.so
noload => cdr_pgsql.so
noload => cel_pgsql.so
noload => res_stasis_test.so
noload => pbx_dundi.so
noload => pbx_lua.so
noload => pbx_ael.so
noload => res_pjsip_notify.so
""",
        "ari.conf": """[general]
enabled = no
""",
        "logger.conf": """[general]
[logfiles]
console => notice,warning,error,verbose
""",
        "rtp.conf": f"""[general]
rtpstart = {o.porta_rtp_inizio}
rtpend = {rtp_fine}
""",
        "manager.conf": f"""[general]
enabled = yes
port = {PORTA_AMI}
bindaddr = 127.0.0.1

[telefonista]
secret = {segreto_ami}
deny = 0.0.0.0/0.0.0.0
permit = 127.0.0.1/255.255.255.255
read = all
write = all
""",
        "pjsip.conf": f"""[global]
type = global
user_agent = TelefonistaAI

[transport-udp]
type = transport
protocol = udp
bind = {mio_ip}:{o.porta_sip}

[fritzbox-auth]
type = auth
auth_type = userpass
username = {utente}
password = {password}

[fritzbox-reg]
type = registration
transport = transport-udp
outbound_auth = fritzbox-auth
server_uri = sip:{fritz_ip}
client_uri = sip:{utente}@{fritz_ip}
contact_user = {utente}
retry_interval = 30
forbidden_retry_interval = 120
fatal_retry_interval = 120
max_retries = 100000
expiration = 300
line = yes
endpoint = fritzbox

[fritzbox]
type = aor
contact = sip:{fritz_ip}

[fritzbox]
type = endpoint
transport = transport-udp
context = telefonista-entrata
disallow = all
allow = alaw,ulaw
outbound_auth = fritzbox-auth
aors = fritzbox
from_user = {utente}
from_domain = {fritz_ip}
media_address = {mio_ip}
direct_media = no
rtp_symmetric = yes
force_rport = yes
rewrite_contact = yes
dtmf_mode = rfc4733

[fritzbox-identify]
type = identify
endpoint = fritzbox
match = {fritz_ip}
""",
        "extensions.conf": f"""[general]
static = yes
writeprotect = yes

; Le chiamate in arrivo non vengono gestite: si lascia squillare senza rispondere
; (rifiutarle potrebbe chiudere la chiamata anche per gli altri telefoni di casa).
[telefonista-entrata]
exten => _.,1,Ringing()
 same => n,Wait(300)
 same => n,Hangup()

[telefonista-uscita]
exten => _X.,1,NoOp(Telefonista ${{CALL_ID}} verso ${{EXTEN}})
 same => n,Set(CHANNEL(hangup_handler_push)=telefonista-fine,s,1)
 same => n,Dial(PJSIP/${{EXTEN}}@fritzbox,{o.secondi_squillo})
 same => n,Hangup()

[telefonista-fine]
exten => s,1,System(curl -s -o /dev/null -m 5 -X POST "http://127.0.0.1:{o.porta_api}/asterisk/fine?id=${{CALL_ID}}&dialstatus=${{DIALSTATUS}}&causa=${{HANGUPCAUSE}}")
 same => n,Return()
""",
    }
    os.makedirs(ASTERISK_DIR, exist_ok=True)
    for nome, contenuto in file.items():
        percorso = os.path.join(ASTERISK_DIR, nome)
        with open(percorso, "w", encoding="utf-8") as f:
            f.write(contenuto)
        if nome in ("pjsip.conf", "manager.conf"):
            os.chmod(percorso, 0o600)
    return segreto_ami
