#!/usr/bin/env python3
"""Copie data/maison.json vers un autre tableau de bord déjà lancé, par exemple celui du serveur.

    python copier.py http://192.168.1.20:8080

Le site visé devient identique à celui-ci : ce qu'il contenait d'autre est retiré. S'il a déjà servi, une confirmation est demandée.
"""
import json
import sys
import urllib.request
from pathlib import Path

from server import COLLECTIONS

SOURCE = Path(__file__).resolve().parent / "data" / "maison.json"


def lire(site):
    """L'état complet, envoyé en premier par api/events."""
    with urllib.request.urlopen(site + "/api/events", timeout=10) as r:
        evenement = ""
        for ligne in r:
            ligne = ligne.decode().rstrip("\n")
            if ligne.startswith("event: "):
                evenement = ligne[7:]
            elif ligne.startswith("data: ") and evenement == "state":
                return json.loads(ligne[6:])
    raise OSError("le site n'a pas envoyé ses données")


def envoyer(site, *changement):
    demande = urllib.request.Request(site + "/api/change", json.dumps(changement).encode(), {"Content-Type": "application/json"})
    urllib.request.urlopen(demande, timeout=10).read()


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    site = sys.argv[1].rstrip("/").removesuffix("/#salon")
    lu = json.loads(SOURCE.read_text(encoding="utf-8"))
    ici = {c: lu.get(c, {}) for c in COLLECTIONS}
    try:
        with urllib.request.urlopen(site + "/api/health", timeout=10) as r:
            if json.load(r).get("app") != "maison":
                sys.exit("Ce n'est pas le tableau de bord de la maison.")
        la_bas = lire(site)
        en_trop = [(c, i) for c in COLLECTIONS for i in la_bas.get(c, {}) if i not in ici[c]]
        servi = any(la_bas.get(c) for c in COLLECTIONS if c != "chores") or any(x.get("last") for x in la_bas["chores"].values())
        if servi and la_bas != ici and "--remplacer" not in sys.argv:
            sys.exit(f"Ce site contient déjà des données ({len(en_trop)} éléments seraient retirés). Rien n'a été changé.\n"
                     "Pour les remplacer par celles d'ici, relance avec --remplacer à la fin.")
        for c, i in en_trop:
            envoyer(site, c, i, None)
        for c in COLLECTIONS:
            for i, valeur in ici[c].items():
                if la_bas.get(c, {}).get(i) != valeur:
                    envoyer(site, c, i, valeur)
        if lire(site) != ici:
            sys.exit("La copie est incomplète, relance la commande avec --remplacer.")
    except (OSError, ValueError) as e:
        sys.exit(f"Copie impossible vers {site} : {e}")
    print("Copie terminée et vérifiée :", ", ".join(f"{len(ici[c])} {c}" for c in COLLECTIONS if ici[c]))


if __name__ == "__main__":
    main()
