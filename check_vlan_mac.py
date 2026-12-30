#!/usr/bin/env python3
"""
Revisa en varios switches Cisco que cada servicio aprenda MACs en su puerto/VLAN
y reporta cada uno a NodePulse (POST /api/push): status 1 = al menos una de sus VLAN tiene MACs, 0 = ninguna.

    Credenciales e IPs:  .env  (SW_USER, SW_PASS, TOKEN_NODE, NODE_URL, SW1_HOST, SW2_HOST)
    Servicios:           servicios.json  (puerto y VLAN de cada crossconexión)

Cada servicio debe existir en NodePulse con el mismo nombre, habilitado y con
poll_interval = 86400.

Códigos de salida:
    0 = todo revisado y notificado | 2 = falta configuración | 3 = falla SSH
    4 = falla push | 5 = timeout global (HARD_TIMEOUT, default 300 s)
"""

import json
import logging
import os
import re
import sys
import threading
from pathlib import Path

import paramiko
import requests
from dotenv import load_dotenv


# .env junto al script; las variables del entorno (compose) tienen prioridad.
_BASE_DIR = Path(__file__).resolve().parent
_ENV_CANDIDATES = [_BASE_DIR / "credenciales.env", _BASE_DIR / ".env"]
ENV_PATH = next((p for p in _ENV_CANDIDATES if p.is_file()), _ENV_CANDIDATES[0])
load_dotenv(ENV_PATH, override=False, encoding="utf-8-sig")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("vlan-check")

# En la tabla MAC los puertos salen abreviados (Gi1/0/24, Po1).
PORT_PREFIXES = {
    "Gi": "GigabitEthernet",
    "Te": "TenGigabitEthernet",
    "Fa": "FastEthernet",
    "Eth": "Ethernet",
    "Po": "Port-channel",
}


def normalize_port(port: str) -> str:
    """GigabitEthernet1/0/15 -> Gi1/0/15, etc."""
    for short, long_ in PORT_PREFIXES.items():
        if port.startswith(long_):
            return port.replace(long_, short, 1)
    return port


def run_command(host, user, password, command, port=22, timeout=15):
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(
            hostname=host, port=port, username=user, password=password,
            timeout=timeout, banner_timeout=timeout, auth_timeout=timeout,
            look_for_keys=False, allow_agent=False,
        )
        _, stdout, stderr = client.exec_command(command, timeout=timeout)
        out = stdout.read().decode(errors="ignore")
        err = stderr.read().decode(errors="ignore")
        if err.strip():
            log.warning("stderr del equipo: %s", err.strip())
        return out
    finally:
        client.close()


MAC_RE = re.compile(r"^[0-9a-f]{4}\.[0-9a-f]{4}\.[0-9a-f]{4}$", re.IGNORECASE)


def parse_mac_table(output: str) -> list[tuple[int, str]]:
    """
    Devuelve (vlan, puerto) por cada MAC. Sirve para los formatos IOS comunes:
    la VLAN va antes de la MAC y el puerto es la última columna.
    """
    entries = []
    for line in output.splitlines():
        cols = line.split()
        for i, col in enumerate(cols):
            if i and MAC_RE.match(col) and cols[i - 1].isdigit():
                for port in cols[-1].split(","):
                    entries.append((int(cols[i - 1]), normalize_port(port).lower()))
                break
    return entries


def node_push(url, token, name, status, message, timeout=30):
    """Push HTTP a NodePulse. status: 1 = up, 0 = down."""
    r = requests.post(
        f"{url.rstrip('/')}/api/push",
        json={"name": name, "status": status, "message": message[:500]},
        headers={"Authorization": f"Bearer {token}"},
        timeout=timeout,
    )
    if r.status_code != 200:
        raise RuntimeError(f"NodePulse respondió {r.status_code}: {r.text[:200]}")
    log.info("Push a NodePulse OK: %s", r.text)


def check_switch(sw, servicios, url, token):
    """Consulta un switch una sola vez y notifica cada uno de sus servicios."""
    env = os.environ.get
    host = env(f"{sw}_HOST")
    user = env(f"{sw}_USER") or env("SW_USER")
    password = env(f"{sw}_PASS") or env("SW_PASS")
    if not all([host, user, password]):
        log.error("%s: falta %s_HOST, SW_USER o SW_PASS", sw, sw)
        return 2

    try:
        output = run_command(host, user, password, "show mac address-table dynamic",
                             port=int(env(f"{sw}_SSH_PORT") or 22))
    except (paramiko.SSHException, OSError) as e:
        log.error("%s: no se pudo consultar el switch %s: %s", sw, host, e)
        return 3

    entries = parse_mac_table(output)
    if not entries:
        # Comando rechazado o formato distinto: no marcar todo como caído
        log.error("%s: no se reconoció ninguna MAC; no se notifica. Salida:\n%s",
                  sw, output[:500])
        return 3

    # Servicios con el mismo "grupo" (principal y respaldo) se evalúan juntos:
    # cuentan las MACs aprendidas en cualquiera de sus puertos.
    grupos = {}
    for s in servicios:
        if s.get("grupo"):
            grupos.setdefault(s["grupo"], []).append(normalize_port(s["puerto"]))

    code = 0
    for s in servicios:
        name, port, vlan = s["nombre"], normalize_port(s["puerto"]), s["vlan"]
        # "vlan" puede ser un número (2) o una lista ([2, 10, 20])
        vlans = vlan if isinstance(vlan, list) else [vlan]
        if not vlans or not all(isinstance(v, int) for v in vlans):
            log.error("%s: VLAN sin definir o inválida en servicios.json; no se notifica", name)
            code = max(code, 2)
            continue
        puertos = grupos.get(s.get("grupo"), [port])
        buscados = {p.lower() for p in puertos}
        vlans = list(dict.fromkeys(vlans))  # sin repetidas
        macs = {v: sum(1 for ev, p in entries if ev == v and p in buscados) for v in vlans}
        ausentes = [v for v, n in macs.items() if not n]
        status = 1 if len(ausentes) < len(vlans) else 0  # down solo si no hay ninguna
        propias = sum(1 for v in vlans if any(ev == v and p == port.lower() for ev, p in entries))
        donde = " + ".join(puertos)
        resumen = f"{donde}: {len(vlans) - len(ausentes)}/{len(vlans)} VLAN; en {port}: {propias}"
        message = resumen if status else f"{resumen}; sin MACs en ninguna VLAN"
        log.log(logging.INFO if status else logging.WARNING, "%s: %s", name, message)
        try:
            node_push(url, token, name, status, message)
        except Exception as e:
            log.error("%s: falló el push a NodePulse: %s", name, e)
            code = max(code, 4)
    return code


def main():
    env = os.environ.get

    # Watchdog: si algo se cuelga, el proceso se mata solo.
    hard_timeout = int(env("HARD_TIMEOUT", 300))

    def _kill():
        log.error("Timeout global de %ss alcanzado; abortando.", hard_timeout)
        os._exit(5)

    wd = threading.Timer(hard_timeout, _kill)
    wd.daemon = True
    wd.start()

    url, token = env("NODE_URL"), env("TOKEN_NODE")
    if not url or not token:
        log.error("Faltan NODE_URL o TOKEN_NODE en el .env")
        return 2

    # Se lee en cada ejecución; un JSON mal escrito se reporta sin traza
    try:
        switches = json.loads((_BASE_DIR / "servicios.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        log.error("No se pudo leer servicios.json: %s", e)
        return 2

    codes = [check_switch(sw, servicios, url, token) for sw, servicios in switches.items()]
    wd.cancel()
    return max(codes)


if __name__ == "__main__":
    sys.exit(main())