#!/usr/bin/env python3
"""Tableau de bord maison : sert le site et garde les données dans data/maison.json.

Aucune dépendance : Python 3.9 ou plus récent suffit.
    python3 server.py --port 8080
"""
import argparse
import ipaddress
import json
import os
import queue
import re
import shutil
import sys
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ICI = Path(__file__).resolve().parent
COLLECTIONS = ("people", "chores", "tasks", "meals", "shop", "trips", "items")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
TAILLE_MAX = 1_000_000  # octets par envoi
SAUVEGARDES = 14  # nombre de copies quotidiennes gardées
RESEAUX = [ipaddress.ip_network(r) for r in (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
    "::1/128", "fc00::/7", "fe80::/10")]


def adresse_locale(texte):
    try:
        ip = ipaddress.ip_address(texte.split("%")[0])
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return any(ip in r for r in RESEAUX if r.version == ip.version)


def corvees_de_base():
    """Listes par jour, semaine et mois, décrites dans le bloc « corvees » de index.html."""
    page = (ICI / "public" / "index.html").read_text(encoding="utf-8")
    groupes = json.loads(re.search(r'id="corvees">(.*?)</script>', page, re.S).group(1))
    corvees = {}
    for _, liste in groupes:
        for rang, (nom, piece, tous_les, *jour) in enumerate(liste):
            decalage = rang * 2 + 1 if tous_les == 30 else 0  # celles du mois sont étalées
            corvees[f"base-{len(corvees)}"] = {
                "name": nom, "room": piece, "every": tous_les, "who": "", "last": "", "days": jour,
                "from": (date.today() + timedelta(days=decalage)).isoformat()}
    return corvees


def ajouter_chat_et_robot(corvees):
    """Complète une liste créée avant l'ajout du chat et de l'aspirateur robot."""
    presents = {c.get("name") for c in corvees.values()}
    for ident, nom in (("base-2", "Passer un coup de balai"), ("base-11", "Passer l'aspirateur")):
        c = corvees.get(ident, {})
        if c.get("name") == nom and not c.get("last") and not c.get("who"):  # jamais utilisée
            del corvees[ident]
    for ident, c in corvees_de_base().items():
        nouveau = c["room"] in ("Chat", "Aspirateur robot") or "robot" in c["name"] or "poils" in c["name"] or "coins" in c["name"]
        if nouveau and c["name"] not in presents:
            corvees["v2-" + ident] = c


def alleger(corvees):
    """Retire deux corvées jugées inutiles et passe les gamelles à une fois par semaine."""
    for ident, c in list(corvees.items()):
        if c.get("name") in ("Aérer les pièces", "Brosser le chat"):
            del corvees[ident]
        elif c.get("name") == "Laver les gamelles et changer l'eau" and c.get("every") == 1:
            corvees[ident] = {**c, "every": 7, "days": [6], "from": date.today().isoformat(), "doneFor": ""}


class Donnees:
    """Données en mémoire, écrites sur le disque à chaque changement."""

    def __init__(self, dossier):
        self.dossier = Path(dossier)
        self.dossier.mkdir(parents=True, exist_ok=True)
        self.fichier = self.dossier / "maison.json"
        self.verrou = threading.Lock()
        self.abonnes = set()
        lu = {}
        if self.fichier.exists():
            # Un fichier illisible arrête le démarrage : on ne l'écrase jamais.
            lu = json.loads(self.fichier.read_text(encoding="utf-8"))
        self.tout = {c: dict(lu.get(c, {})) for c in COLLECTIONS}
        if not lu.get("corvees_creees"):  # une seule fois : ce qui est supprimé ensuite ne revient pas
            if not self.tout["chores"]:
                self.tout["chores"] = corvees_de_base()
            self._ecrire(self.tout)
        elif not lu.get("litiere_surtout"):
            if not lu.get("chat_et_robot"):
                ajouter_chat_et_robot(self.tout["chores"])
            alleger(self.tout["chores"])
            self._ecrire(self.tout)

    def _ecrire(self, tout):
        copies = self.dossier / "sauvegardes"
        copie = copies / f"maison-{date.today().isoformat()}.json"
        if self.fichier.exists() and not copie.exists():
            copies.mkdir(exist_ok=True)
            shutil.copyfile(self.fichier, copie)
            for vieux in sorted(copies.glob("maison-*.json"))[:-SAUVEGARDES]:
                vieux.unlink()
        temp = self.dossier / "maison.json.tmp"
        with open(temp, "w", encoding="utf-8") as f:
            json.dump({**tout, "corvees_creees": True, "chat_et_robot": True, "litiere_surtout": True}, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, self.fichier)

    def changer(self, collection, ident, valeur):
        with self.verrou:
            contenu = dict(self.tout[collection])
            if valeur is None:
                contenu.pop(ident, None)
            else:
                contenu[ident] = valeur
            nouveau = {**self.tout, collection: contenu}
            self._ecrire(nouveau)
            self.tout = nouveau
            self._diffuser("edit", [collection, ident, valeur])

    def _diffuser(self, nom, contenu):
        for file in list(self.abonnes):
            try:
                file.put_nowait((nom, contenu))
            except queue.Full:  # appareil endormi : il recevra tout en se reconnectant
                self.abonnes.discard(file)

    def abonner(self):
        file = queue.Queue(maxsize=500)
        with self.verrou:
            file.put(("state", self.tout))
            self.abonnes.add(file)
        return file

    def desabonner(self, file):
        with self.verrou:
            self.abonnes.discard(file)


class Requete(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Maison"
    sys_version = ""
    timeout = 60

    def log_message(self, *_):
        pass

    def repondre(self, code, corps=b"", genre="application/json; charset=utf-8", **entetes):
        if not isinstance(corps, bytes):
            corps = json.dumps(corps, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", genre)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for nom, valeur in entetes.items():
            self.send_header(nom.replace("_", "-"), valeur)
        if code >= 400:
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corps)

    def autorise(self):
        """Réseau local seulement, et sous un nom d'hôte local (contre le DNS rebinding)."""
        if not adresse_locale(self.client_address[0]):
            self.repondre(403, {"erreur": "Réservé au réseau local."})
            return False
        hote = (urlsplit("//" + self.headers.get("Host", "")).hostname or "").lower()
        local = (adresse_locale(hote) or (hote and "." not in hote and ":" not in hote)
                 or hote.endswith((".local", ".lan", ".home", ".home.arpa", ".internal", ".localhost"))
                 or hote in self.server.noms)
        if not local:
            self.repondre(403, {"erreur": f"Nom d'hôte non autorisé : {hote}. Ajoute-le avec --nom ou MAISON_NOMS."})
            return False
        return True

    def do_GET(self):
        if not self.autorise():
            return
        chemin = urlsplit(self.path).path
        if chemin in ("/", "/index.html"):
            self.repondre(200, (ICI / "public" / "index.html").read_bytes(), "text/html; charset=utf-8",
                          Content_Security_Policy="default-src 'none'; script-src 'unsafe-inline'; "
                          "style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
                          "img-src data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        elif chemin == "/api/health":
            self.repondre(200, {"app": "maison"})
        elif chemin == "/api/events" and self.command == "GET":
            self.evenements()
        elif chemin == "/salon":  # adresse courte à taper sur l'écran du salon
            self.repondre(302, Location="/#salon")
        elif chemin == "/favicon.ico":
            self.repondre(204)
        else:
            self.repondre(404, {"erreur": "Introuvable."})

    do_HEAD = do_GET

    def evenements(self):
        file = self.server.donnees.abonner()
        self.close_connection = True
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                try:
                    nom, contenu = file.get(timeout=20)
                    texte = f"event: {nom}\ndata: {json.dumps(contenu, ensure_ascii=False)}\n\n"
                except queue.Empty:
                    if file not in self.server.donnees.abonnes:
                        return
                    texte = ": toujours là\n\n"
                self.wfile.write(texte.encode())
                self.wfile.flush()
        except OSError:
            pass  # appareil parti
        finally:
            self.server.donnees.desabonner(file)

    def do_POST(self):
        if not self.autorise():
            return
        if urlsplit(self.path).path != "/api/change":
            return self.repondre(404, {"erreur": "Introuvable."})
        # Un autre site ouvert dans le navigateur ne doit pas pouvoir écrire ici.
        origine = self.headers.get("Origin")
        if origine and urlsplit(origine).netloc != self.headers.get("Host"):
            return self.repondre(403, {"erreur": "Origine refusée."})
        if self.headers.get_content_type() != "application/json":
            return self.repondre(415, {"erreur": "JSON attendu."})
        try:
            taille = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self.repondre(411, {"erreur": "Taille manquante."})
        if not 0 <= taille <= TAILLE_MAX:
            return self.repondre(413, {"erreur": "Envoi trop gros."})
        try:
            collection, ident, valeur = json.loads(self.rfile.read(taille))
            valide = (collection in COLLECTIONS and isinstance(ident, str) and ID.fullmatch(ident)
                      and (valeur is None or isinstance(valeur, dict)))
        except (ValueError, TypeError):
            valide = False
        if not valide:
            return self.repondre(400, {"erreur": "Changement invalide."})
        try:
            self.server.donnees.changer(collection, ident, valeur)
        except OSError as e:
            print("Écriture impossible :", e, file=sys.stderr, flush=True)
            return self.repondre(500, {"erreur": "Écriture impossible."})
        self.repondre(200, {"ok": True})


class Serveur(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, client_address)


def main():
    env = os.environ.get
    a = argparse.ArgumentParser(description="Tableau de bord maison")
    a.add_argument("--port", type=int, default=int(env("MAISON_PORT", "8080")))
    a.add_argument("--hote", default=env("MAISON_HOTE", "0.0.0.0"), help="adresse d'écoute")
    a.add_argument("--donnees", default=env("MAISON_DONNEES", str(ICI / "data")), help="dossier des données")
    a.add_argument("--nom", action="append", default=[n for n in env("MAISON_NOMS", "").split(",") if n],
                   help="nom de domaine interne à accepter, ex. maison.exemple.fr")
    o = a.parse_args()
    try:
        donnees = Donnees(o.donnees)
    except ValueError as e:
        sys.exit(f"{o.donnees}/maison.json est illisible ({e}). Remets une copie du dossier sauvegardes.")
    except OSError as e:
        sys.exit(f"Impossible de lire ou d'écrire dans {o.donnees} : {e}")
    s = Serveur((o.hote, o.port), Requete)
    s.donnees, s.noms = donnees, {n.strip().lower() for n in o.nom}
    print(f"Tableau de bord maison : http://localhost:{o.port}", flush=True)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
