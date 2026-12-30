# Tableau de bord maison

Ménage, repas, tâches et départs, partagés en direct entre les appareils de la maison.

- `public/index.html` : le site
- `server.py` : le serveur, sans dépendance (Python 3.9 ou plus récent)
- `data/maison.json` : vos données, avec une copie par jour dans `data/sauvegardes` (14 gardées)

## Installer

Copie ce dossier sur le serveur, puis choisis une des deux méthodes.

**Avec Docker**

    docker compose up -d --build

**Avec Portainer**

Stacks > Add stack > Repository, avec l'adresse de ce dépôt, la référence `refs/heads/main` et `docker-compose.portainer.yml` comme
« Compose path ». Pour un autre port que 8080, ajoute la variable `MAISON_PORT`. Les données sont dans le volume `maison-data`.

**Reprendre des données existantes**

Depuis le PC qui les a dans `data/maison.json`, une fois le nouveau site lancé : `python copier.py http://ADRESSE-DU-SERVEUR:8080`

**Sans Docker (Linux)**

    sudo useradd --system maison
    sudo cp -r . /opt/maison
    sudo chown -R maison /opt/maison/data
    sudo cp maison.service /etc/systemd/system/
    sudo systemctl enable --now maison

Pour un simple essai, sur n'importe quel système : `python3 server.py` (`python server.py` sous Windows).

Ouvre ensuite `http://ADRESSE-DU-SERVEUR:8080` depuis un appareil du réseau, par exemple `http://192.168.1.20:8080`.
Donne une adresse IP fixe au serveur dans ta box pour que le lien ne change pas.

## Écran du salon

Sur l'écran, ouvre `http://ADRESSE-DU-SERVEUR:8080/salon` puis touche « Plein écran ». L'affichage se met à jour tout seul, se
tamise de 22 h à 7 h et permet de cocher si l'écran est tactile. Règle l'appareil pour qu'il ne se mette pas en veille.
Une tablette, un mini PC ou un Raspberry Pi conviennent mieux que le navigateur intégré d'une télé, souvent trop ancien.
Touche le nom d'un plat pour ouvrir sa recette en grand : ingrédients et étapes saisis dans Repas, et lien vers la recette d'origine.
Celle-ci s'ouvre dans une fenêtre qui laisse visible un bouton « Fermer la recette ». Sur une tablette, c'est un onglet : reviens avec le
bouton Retour.

Sur un Raspberry Pi ou un PC avec Chromium : `chromium --kiosk http://ADRESSE-DU-SERVEUR:8080/salon`.

## Corvées de départ

Au premier démarrage, le serveur crée des corvées par jour, semaine et mois (chat et aspirateur robot compris), si la liste est vide. Elles se modifient et se
suppriment ensuite dans le site. Pour changer la liste de départ, édite le bloc `corvees` de `public/index.html` avant.

## Rester privé

- Ne redirige pas le port 8080 dans la box ou le routeur : c'est ce qui garde le site hors d'Internet.
- Le serveur refuse aussi les adresses qui ne sont pas locales. Derrière un proxy (Nginx, Traefik, Cloudflare Tunnel),
  il ne voit que l'adresse du proxy : c'est alors au proxy de limiter l'accès.
- Il n'y a pas de mot de passe : toute personne connectée au réseau, Wi-Fi invité compris s'il n'est pas isolé, peut lire et modifier.
- La connexion est en HTTP, non chiffrée. N'y note rien de secret.
- Seul appel extérieur : la police de caractères vient de Google Fonts. Pour l'éviter, supprime la ligne
  `fonts.googleapis.com` de `public/index.html` ; le site utilisera une police du système.

## Régler

| Option | Variable | Défaut |
|---|---|---|
| `--port` | `MAISON_PORT` | 8080 |
| `--hote` | `MAISON_HOTE` | 0.0.0.0 |
| `--donnees` | `MAISON_DONNEES` | `data` |
| `--nom` | `MAISON_NOMS` | aucun |

`--nom` autorise un nom de domaine interne. Les adresses IP locales, les noms courts et ceux en `.local`, `.lan`, `.home`
ou `.internal` marchent déjà.

## Sauvegarder, restaurer, mettre à jour

- **Sauvegarder** : copie le dossier `data`.
- **Restaurer** : arrête le serveur, remplace `data/maison.json` par une copie de `data/sauvegardes`, relance.
- **Mettre à jour** : remplace `server.py` et `public`, garde `data`, puis relance (`docker compose up -d --build`).
