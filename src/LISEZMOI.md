# Clear Kodi — skin musical pour Kodi

Version 0.1.11, pour Kodi 21 « Omega » et suivants (API de skin 5.17). XML vérifié, pas encore essayé dans Kodi : signale ce qui coince.

## Ce qu'il contient

| Écran Figma | Fenêtre Kodi | Fichier |
|---|---|---|
| M1 · Artistes | Bibliothèque musicale, vue 50 | xml/MyMusicNav.xml |
| M2 · Artiste | Bibliothèque musicale, vue 54 | xml/MyMusicNav.xml |
| M3 · Albums | Bibliothèque musicale, vue 51 | xml/MyMusicNav.xml |
| M4 · Album | Bibliothèque musicale, vue 52 | xml/MyMusicNav.xml |
| M5 · En cours de lecture | Visualisation | xml/MusicVisualisation.xml |
| M6 · Paramètres | Paramètres (Lecture, Bibliothèque, Interface, Système) | xml/SettingsCategory.xml |

Plus les dialogues indispensables : choix dans une liste, confirmation, menu contextuel,
clavier, réglages d'extensions, notifications, chargement, volume, progression du scan.

Il n'y a pas d'accueil : Kodi s'ouvre directement sur les albums.

## Installation

1. Avant de changer de skin, configure ta bibliothèque musicale avec Estuary
   (ajout de la source, scan). Ces écrans d'administration ne sont pas encore
   dessinés dans Clear Kodi.
2. Add-ons › Installer depuis un fichier zip › `skin.clearkodi-0.1.11.zip`
   (il faut avoir autorisé les sources inconnues).
3. Accepte de garder le skin quand Kodi le propose.

## Mettre à jour

Onglet Paramètres › « Installer depuis un zip… » (en bas à gauche) › choisis le nouveau zip.
Kodi remplace le skin et le recharge, sans redémarrer ni repasser par Estuary.
Le numéro de version du zip doit être plus grand que celui installé.

## Revenir à Estuary

Onglet Paramètres › Interface › catégorie Skin › Skin › Estuary.

## Navigation

- Haut / bas / gauche / droite : déplacement ; OK : ouvrir ou lire.
- Retour : revient à l'écran précédent.
- Sur un album, « Lire » lance l'album entier et ouvre l'écran pochette.
- Pendant la lecture, la touche plein écran (Tab au clavier) affiche la pochette.

## Pas encore dessiné

Ajout de sources, gestionnaire d'extensions, fiche
d'information d'album, barre de recherche dans le morceau, liste de lecture.

## Police

Inclusive Sans, © The Inclusive Sans Project Authors, licence SIL OFL 1.1
(fonts/OFL.txt). Les fichiers sont des instances fixes (300, 400, 500, 700)
de la police variable, car Kodi ne lit pas les axes variables.
