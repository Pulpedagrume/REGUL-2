"""Script pédagogique d'audit Modbus TCP - usage limité au laboratoire.

Exemples :
    uv run cli/modbus_audit.py identify
    uv run cli/modbus_audit.py read --watch
    uv run cli/modbus_audit.py write coil 0 0          (arrête le régleur)
    uv run cli/modbus_audit.py write register 0 22000  (change la consigne)
    uv run cli/modbus_audit.py report

Chaque action est notée dans logs/audit.log.
"""

import argparse
import datetime
import ipaddress
import os
import sys
import time

from pymodbus.client import ModbusTcpClient

LAB_ALLOWED = {"127.0.0.1"}
LOG_FILE = "logs/audit.log"
REPORT_FILE = "docs/rapport-audit.md"


def log(texte):
    """Ajoute une ligne horodatée dans le journal."""
    os.makedirs("logs", exist_ok=True)
    heure = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"{heure} | {texte}\n")


def check_target(host, extra):
    """Refuse toute cible qui n'est pas dans la liste blanche du laboratoire."""
    ipaddress.ip_address(host)  # lève ValueError si l'adresse est invalide
    if host not in LAB_ALLOWED | set(extra):
        sys.exit(f"Cible {host} hors liste blanche du laboratoire : refus.")


def cmd_identify(client, args):
    """Reconnaissance : on cherche quelles adresses répondent dans chaque bloc."""
    blocs = {
        "CO (coils)": client.read_coils,
        "DI (discrete inputs)": client.read_discrete_inputs,
        "HR (holding registers)": client.read_holding_registers,
        "IR (input registers)": client.read_input_registers,
    }
    print(f"Sondage des adresses 0 à {args.max - 1} de chaque bloc...")
    for nom, lire in blocs.items():
        trouvees = []
        for adresse in range(args.max):
            reponse = lire(adresse, count=1, device_id=args.unit)
            if not reponse.isError():
                trouvees.append(adresse)
        print(f"  {nom:24s} : adresses {trouvees}")
        log(f"identify {nom} -> {trouvees}")


def lire_tout(client, unit):
    """Lit les 4 blocs et renvoie les valeurs brutes."""
    co = client.read_coils(0, count=4, device_id=unit)
    di = client.read_discrete_inputs(0, count=4, device_id=unit)
    hr = client.read_holding_registers(0, count=2, device_id=unit)
    ir = client.read_input_registers(0, count=4, device_id=unit)
    if co.isError() or di.isError() or hr.isError() or ir.isError():
        return None
    return co.bits[:4], di.bits[:4], hr.registers, ir.registers


def cmd_read(client, args):
    """Espionnage : lit toutes les variables, une fois ou en continu (--watch)."""
    while True:
        valeurs = lire_tout(client, args.unit)
        if valeurs is None:
            print("Erreur de lecture.")
            log("read ERREUR")
        else:
            co, di, hr, ir = valeurs
            print(f"CO {[int(b) for b in co]}  DI {[int(b) for b in di]}  HR {hr}  IR {ir}")
            log(f"read CO={co} DI={di} HR={hr} IR={ir}")
        if not args.watch:
            break
        time.sleep(1)


def cmd_write(client, args):
    """Atteinte à l'intégrité : écrit une bobine ou un registre."""
    print(f"Écriture demandée : {args.type} {args.address} = {args.value} sur {args.host}:{args.port}")
    if not args.yes:
        reponse = input("Confirmer cette écriture ? (oui/non) ")
        if reponse.strip().lower() != "oui":
            print("Annulé.")
            log(f"write {args.type} {args.address}={args.value} ANNULE")
            return
    if args.type == "coil":
        resultat = client.write_coil(args.address, bool(args.value), device_id=args.unit)
    else:
        resultat = client.write_register(args.address, args.value, device_id=args.unit)
    etat = "ERREUR" if resultat.isError() else "acceptée par le protocole"
    print(f"Écriture {etat}.")
    log(f"write {args.type} {args.address}={args.value} -> {etat}")


def cmd_report(client, args):
    """Produit un résumé Markdown à partir du journal."""
    if not os.path.exists(LOG_FILE):
        sys.exit("Pas de journal : lancez d'abord identify, read ou write.")
    with open(LOG_FILE, encoding="utf-8") as f:
        lignes = f.read().splitlines()
    ecritures = [ligne for ligne in lignes if "| write" in ligne]
    lectures = [ligne for ligne in lignes if "| read" in ligne]
    erreurs = [ligne for ligne in lectures if "ERREUR" in ligne]
    rapport = [
        "# Rapport d'audit Modbus TCP",
        "",
        f"Rapport du {datetime.datetime.now():%d/%m/%Y à %H:%M} à partir de `{LOG_FILE}`.",
        "",
        "## Constats",
        "",
        f"- {len(lignes)} actions journalisées, dont {len(ecritures)} écritures.",
        f"- {len(lectures) - len(erreurs)} lectures abouties sur {len(lectures)} sans qu'aucune authentification ne soit demandée.",
        "- Les écritures sont acceptées par le protocole ; seul l'automate peut les refuser.",
        "",
        "## Écritures réalisées",
        "",
    ]
    for ligne in ecritures:
        rapport.append(f"- `{ligne}`")
    rapport += [
        "",
        "## Contre-mesures proposées",
        "",
        "- Segmenter le réseau en zones et conduits (IEC 62443).",
        "- Pare-feu qui filtre les codes fonction d'écriture (05, 06, 15, 16).",
        "- Liste blanche des clients autorisés à écrire.",
        "- Modbus/TCP Security (TLS, port 802).",
        "- Bornage des consignes dans l'automate (déjà en place).",
        "- Détection d'intrusion : alerter sur une commande que l'IHM n'a pas envoyée.",
    ]
    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(rapport) + "\n")
    print(f"Rapport écrit dans {REPORT_FILE}")
    log("report")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1", help="adresse de l'automate (défaut 127.0.0.1)")
    parser.add_argument("--port", type=int, default=502, help="port Modbus TCP (défaut 502)")
    parser.add_argument("--unit", type=int, default=1, help="unit id de l'automate (défaut 1)")
    parser.add_argument("--allow", nargs="*", default=[], help="adresses ajoutées à la liste blanche")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_identify = sub.add_parser("identify", help="sonder les adresses qui répondent")
    p_identify.add_argument("--max", type=int, default=16, help="nombre d'adresses à sonder par bloc")

    p_read = sub.add_parser("read", help="lire toutes les variables")
    p_read.add_argument("--watch", action="store_true", help="relire chaque seconde (Ctrl+C pour arrêter)")

    p_write = sub.add_parser("write", help="écrire une bobine ou un registre")
    p_write.add_argument("type", choices=["coil", "register"])
    p_write.add_argument("address", type=int)
    p_write.add_argument("value", type=int)
    p_write.add_argument("--yes", action="store_true", help="ne pas demander de confirmation (démo)")

    sub.add_parser("report", help="écrire un rapport Markdown à partir du journal")

    args = parser.parse_args()
    if args.cmd == "report":
        cmd_report(None, args)
        return

    check_target(args.host, args.allow)
    with ModbusTcpClient(args.host, port=args.port) as client:
        if not client.connected:
            sys.exit("Connexion impossible.")
        log(f"connexion a {args.host}:{args.port} (commande {args.cmd})")
        if args.cmd == "identify":
            cmd_identify(client, args)
        elif args.cmd == "read":
            try:
                cmd_read(client, args)
            except KeyboardInterrupt:
                pass
        elif args.cmd == "write":
            cmd_write(client, args)


if __name__ == "__main__":
    main()
