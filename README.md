# Clear Kodi — développement

Le skin est dans `src/` (sa notice utilisateur : [src/LISEZMOI.md](src/LISEZMOI.md)).
Les outils sont dans [tools/clearkodi.py](tools/clearkodi.py) : Python 3.8+, rien à installer.
Le `Makefile` en donne des raccourcis.

![Accueil](docs/M1 · Accueil.jpg)

![Artistes](docs/M2 · Artistes.jpg)

![Artiste](docs/M3 · Artiste.jpg)

![Albums](docs/M4 · Albums.jpg)

![Album](docs/M5 · Album.jpg)

![En cours de lecture](docs/M6 · En cours de lecture.jpg)

![Paramètres](docs/M7 · Paramètres.jpg)


## Vérifier sans lancer Kodi

```bash
make check
```

Contrôle, fenêtre par fenêtre et après développement des includes :

- XML bien formé (avec le numéro de ligne en cas d'erreur) ;
- includes connus, paramètres déclarés et fournis, aucun `$PARAM[…]` orphelin ;
- polices présentes dans `Font.xml` et fichiers `.ttf` présents ;
- couleurs au format `AARRGGBB` ou définies dans `colors/defaults.xml` ;
- textures présentes dans `media/` ;
- navigation (`onup`, `ondown`, `defaultcontrol`, `views`…) vers des id qui existent, id en double ;
- parenthèses et crochets équilibrés dans les conditions et les actions ;
- `addon.xml` : id, version, icône, dossier `xml`.

Il liste aussi, pour information, les fenêtres que Kodi demandera mais que le skin
ne dessine pas encore, et les images de `media/` jamais utilisées.

## Essayer dans Kodi

Une seule fois :

```bash
make link
```

Crée un lien `…/Kodi/addons/skin.clearkodi → src/`. Kodi lit donc directement les
fichiers du dépôt : pas besoin de reconstruire un zip à chaque essai.

```bash
make run
```

Lance Kodi avec `--debug` (journal détaillé). Au premier lancement, Kodi place le skin
dans la liste mais le laisse désactivé. Dans un autre terminal :

```bash
make setup
```

Kodi active le skin et ouvre Paramètres › Interface : choisis « Clear Kodi » dans Skin.

### Boucle de travail

Dans un terminal :

```bash
make watch
```

À chaque enregistrement dans `src/`, il relance la vérification puis demande à Kodi de
recharger le skin. S'il trouve une erreur, il l'affiche et ne recharge pas.
Une modification de `addon.xml` demande de redémarrer Kodi.

Dans un autre terminal :

```bash
make log
```

Suit `kodi.log` en ne gardant que les erreurs, les avertissements et ce qui touche au skin
(fenêtre XML manquante, include inconnu, texture introuvable…). `python3 tools/clearkodi.py log --all`
affiche tout.

Autres commandes :

| Commande | Effet |
|---|---|
| `make reload` | recharge le skin une fois |
| `make debug` | affiche ou masque le calque de debug de Kodi : nom de la fenêtre XML et contrôle sous le pointeur |
| `python3 tools/clearkodi.py send "ActivateWindow(visualisation)"` | envoie n'importe quelle commande Kodi, pour ouvrir directement l'écran sur lequel tu travailles |
| `make unlink` | retire le lien (et remet la version zip si `link --force` l'avait mise de côté) |

`reload`, `watch`, `debug`, `setup` et `send` passent par le serveur d'événements de Kodi
(UDP 9777, le même que `kodi-send`). Il est actif par défaut ; sinon, active
Paramètres › Services › Contrôle › « Autoriser le contrôle à distance par des applications sur ce système ».

Pour piloter Kodi sur une autre machine (Raspberry Pi, box…), mets `KODI_HOST=192.168.x.x`
et active « … par des applications sur d'autres systèmes ».

### Chemins

Par défaut, pour macOS : profil `~/Library/Application Support/Kodi`, journal `~/Library/Logs/kodi.log`,
application `/Applications/Kodi.app`. Sur Linux : `~/.kodi`, `~/.kodi/temp/kodi.log`, `kodi`.
Pour changer : `KODI_DIR`, `KODI_LOG`, `KODI_BIN`.

## Version

La version n'est écrite qu'à un endroit qui compte : l'attribut `version` de `src/addon.xml`.
Kodi la compare à celle du skin installé : un zip n'est proposé comme mise à jour que si
sa version est plus grande. Il faut donc la monter à chaque zip diffusé.

```bash
make version
```

affiche la version actuelle.

```bash
make version V=patch
```

la change dans `addon.xml` et dans `src/LISEZMOI.md` (titre et nom du zip). `V` accepte
`patch` (0.1.1 → 0.1.2, corrections), `minor` (→ 0.2.0, nouveaux écrans), `major`
(→ 1.0.0, rupture) ou un numéro précis. `make check` signale si la notice et `addon.xml`
ne disent plus la même chose.

Une fois le zip construit, marque le commit : `git tag v0.1.2`.

## Construire le zip à diffuser

```bash
make dist
```

Il relance la vérification et s'arrête sur toute erreur, ou si `addon.xml` a encore
`debugging="true"`. Sinon il crée `dist/skin.clearkodi-<version>.zip` :

- un seul dossier `skin.clearkodi/` à la racine du zip, comme Kodi l'exige ;
- sans `.DS_Store` ni fichiers cachés ;
- dates figées : le même source donne le même zip, octet pour octet (empreinte sha256 affichée).

Il s'installe par Extensions › Installer depuis un fichier zip.

## Ombres de focus

`src/media/ombre-carre.png` et `ombre-cercle.png` sont générées par [tools/textures.py](tools/textures.py)
à partir de l'effet Figma (noir 28 %, décalage 0 / 22, flou 48). Si l'effet change dans Figma,
modifie les constantes en tête du script puis `make textures`.

Kodi coupe tout ce qui dépasse d'un conteneur (liste, grille). Les grilles sont donc
agrandies de la place de l'ombre (72 px à gauche et à droite, 26 en haut) et le contenu
de chaque case décalé d'autant : voir le commentaire de `CartePochette` dans `Includes.xml`.
