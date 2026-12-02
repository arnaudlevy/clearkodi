#!/usr/bin/env python3
"""Outils de développement du skin Clear Kodi (Python 3.8+, bibliothèque standard seulement).

    python3 tools/clearkodi.py check     vérifie le skin sans lancer Kodi
    python3 tools/clearkodi.py link      branche src/ dans Kodi (lien symbolique)
    python3 tools/clearkodi.py unlink    retire le lien
    python3 tools/clearkodi.py run       lance Kodi avec le journal en mode debug
    python3 tools/clearkodi.py log       suit kodi.log (erreurs et messages du skin)
    python3 tools/clearkodi.py setup     demande à Kodi de détecter et d'activer le skin
    python3 tools/clearkodi.py reload    recharge le skin dans Kodi
    python3 tools/clearkodi.py watch     recharge le skin à chaque modification de src/
    python3 tools/clearkodi.py debug     affiche/masque le calque de debug du skin
    python3 tools/clearkodi.py send CMD  envoie n'importe quelle commande Kodi (ex. "ActivateWindow(music)")
    python3 tools/clearkodi.py version [x.y.z|patch|minor|major]
                                         affiche ou change la version (addon.xml et LISEZMOI.md)
    python3 tools/clearkodi.py dist      vérifie puis crée dist/<id>-<version>.zip

Variables d'environnement :
    KODI_DIR   dossier du profil Kodi (défaut : ~/Library/Application Support/Kodi sur macOS, ~/.kodi ailleurs)
    KODI_BIN   exécutable Kodi (défaut : /Applications/Kodi.app/Contents/MacOS/Kodi sur macOS, kodi ailleurs)
    KODI_LOG   fichier journal (défaut : ~/Library/Logs/kodi.log sur macOS, $KODI_DIR/temp/kodi.log ailleurs)
    KODI_HOST  machine où tourne Kodi pour reload/send/watch (défaut : 127.0.0.1)
"""

import copy
import hashlib
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from xml.parsers import expat

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
DIST = ROOT / "dist"

# Fichiers jamais copiés dans le zip de diffusion
EXCLUS = {".DS_Store", "Thumbs.db", "desktop.ini", "__pycache__"}


# ============================================================================
#  Arbre XML minimal avec numéros de ligne
# ============================================================================

class Noeud:
    __slots__ = ("tag", "attrib", "enfants", "texte", "fichier", "ligne", "via")

    def __init__(self, tag, attrib, fichier, ligne):
        self.tag = tag
        self.attrib = dict(attrib)
        self.enfants = []
        self.texte = ""
        self.fichier = fichier
        self.ligne = ligne
        self.via = ""  # nom de l'include d'où vient le nœud, le cas échéant

    def find(self, tag):
        for e in self.enfants:
            if e.tag == tag:
                return e
        return None

    def findall(self, tag):
        return [e for e in self.enfants if e.tag == tag]

    def iter(self):
        yield self
        for e in self.enfants:
            yield from e.iter()

    def ou(self):
        s = f"{self.fichier}:{self.ligne}"
        return f"{s} (via include « {self.via} »)" if self.via else s


def lire_xml(chemin):
    """Parse un fichier XML ; lève ValueError avec la ligne en cas d'erreur."""
    p = expat.ParserCreate("UTF-8")
    pile, racine = [], [None]
    nom = str(chemin.relative_to(SRC)) if SRC in chemin.parents else chemin.name

    def debut(tag, attrs):
        n = Noeud(tag, attrs, nom, p.CurrentLineNumber)
        if pile:
            pile[-1].enfants.append(n)
        else:
            racine[0] = n
        pile.append(n)

    def fin(_tag):
        n = pile.pop()
        n.texte = n.texte.strip()

    def texte(data):
        if pile:
            pile[-1].texte += data

    p.StartElementHandler = debut
    p.EndElementHandler = fin
    p.CharacterDataHandler = texte
    try:
        p.Parse(chemin.read_bytes(), True)
    except expat.ExpatError as e:
        raise ValueError(f"{nom}:{e.lineno}: XML invalide : {expat.ErrorString(e.code)}") from None
    return racine[0]


# ============================================================================
#  Vérification
# ============================================================================

class Rapport:
    def __init__(self):
        self.erreurs, self.avertissements, self.infos = [], [], []

    def erreur(self, msg):
        if msg not in self.erreurs:
            self.erreurs.append(msg)

    def avert(self, msg):
        if msg not in self.avertissements:
            self.avertissements.append(msg)

    def info(self, msg):
        if msg not in self.infos:
            self.infos.append(msg)

    def afficher(self):
        couleur = sys.stdout.isatty()
        def c(code, s):
            return f"\033[{code}m{s}\033[0m" if couleur else s
        for m in self.erreurs:
            print(c("31", "ERREUR  ") + m)
        for m in self.avertissements:
            print(c("33", "ATTENTION ") + m)
        for m in self.infos:
            print(c("36", "info    ") + m)
        bilan = f"{len(self.erreurs)} erreur(s), {len(self.avertissements)} avertissement(s)"
        print(c("31" if self.erreurs else "32", bilan))


RE_HEX = re.compile(r"^[0-9A-Fa-f]{8}$")
RE_PARAM = re.compile(r"\$PARAM\[([^\]]+)\]")
RE_VAR = re.compile(r"\$VAR\[([^\],]+)")
RE_EXP = re.compile(r"\$EXP\[([^\]]+)\]")
RE_LOCALIZE = re.compile(r"\$(?:LOCALIZE|ADDON\[[^ ]+)\[(\d+)\]")
DYNAMIQUE = ("$INFO", "$VAR", "$ESCINFO", "$ESCVAR", "$PARAM", "$EXP", "$LOCALIZE", "$NUMBER", "special://", "http")

ATTR_COULEUR = ("colordiffuse",)
TAG_COULEUR = {"textcolor", "focusedcolor", "disabledcolor", "selectedcolor", "shadowcolor",
               "invalidcolor", "colordiffuse", "backgroundcolor", "highlightcolor", "headlinecolor",
               "titlecolor", "focusedcolor2", "textcolor2"}
TAG_NAV = ("onup", "ondown", "onleft", "onright", "onnext", "onprev", "onback")
TAG_CONDITIONS = {"visible", "enable", "onclick", "onfocus", "onunfocus", "onload", "onunload",
                  "selected", "usealttexture", "onup", "ondown", "onleft", "onright", "onback",
                  "onnext", "onprev", "label", "label2", "info", "texture"}
# conditions booléennes (pas les actions ni les libellés)
TAG_BOOLEENS = {"visible", "enable", "selected", "usealttexture", "expression"}
# « ( » en début de condition ou après un opérateur : regroupement, interdit par Kodi
RE_SETFOCUS = re.compile(r"SetFocus\((-?\d+)", re.I)
RE_PAREN_GROUPE = re.compile(r"(?:^|[\s+|!\[])\(")
CONTENEURS = {"list", "panel", "wraplist", "fixedlist", "epggrid"}
# Kodi fait « pulser » en boucle le fond de ces contrôles quand ils ont le focus,
# sauf <pulseonselect>false</pulseonselect>
PULSANTS = {"button", "radiobutton", "togglebutton", "edit", "spincontrolex", "sliderex", "colorbutton"}
# Fichiers qui ne sont pas des fenêtres
NON_FENETRES = {"Font.xml", "Includes.xml", "Variables.xml", "Defaults.xml"}
# Fenêtres utiles à un skin musical, absentes ou non
FENETRES_CONSEILLEES = {
    "MusicOSD.xml": "menu pendant la lecture (touche M / Menu sur l'écran pochette)",
    "DialogSeekBar.xml": "barre de recherche dans le morceau",
    "DialogMusicInfo.xml": "fiche d'information (touche I)",
    "MyPlaylist.xml": "liste de lecture",
    "DialogTextViewer.xml": "journal des modifications, textes longs",
    "DialogNumeric.xml": "saisie de code PIN / heure",
    "DialogButtonMenu.xml": "menu Éteindre (touche S) — sans lui, impossible de quitter Kodi depuis l'interface",
    "FileBrowser.xml": "choix d'un dossier (ajout de source)",
    "DialogMediaSource.xml": "ajout de source",
    "AddonBrowser.xml": "gestionnaire d'extensions",
    "DialogAddonInfo.xml": "fiche d'une extension (activer, mettre à jour)",
    "Pointer.xml": "pointeur de souris",
}


def balance(s):
    return s.count("(") == s.count(")") and s.count("[") == s.count("]")


class Skin:
    def __init__(self, rapport):
        self.r = rapport
        self.includes = {}      # nom -> Noeud <include>
        self.constantes = set()
        self.variables = set()
        self.expressions = set()
        self.polices = set()
        self.couleurs = set()
        self.medias = set()
        self.id_addon = None
        self.version = None
        self.dossier_xml = SRC / "xml"

    # ---------- chargement ----------

    def charger_addon(self):
        chemin = SRC / "addon.xml"
        if not chemin.exists():
            self.r.erreur("src/addon.xml introuvable")
            return False
        try:
            a = lire_xml(chemin)
        except ValueError as e:
            self.r.erreur(str(e))
            return False
        self.id_addon = a.attrib.get("id")
        self.version = a.attrib.get("version")
        if not self.id_addon:
            self.r.erreur("addon.xml : attribut id manquant")
        if not self.version or not re.match(r"^\d+\.\d+\.\d+([.~+-][0-9A-Za-z.~+-]*)?$", self.version):
            self.r.erreur(f"addon.xml : version « {self.version} » invalide (attendu x.y.z)")
        req = a.find("requires")
        gui = [i for i in (req.findall("import") if req else []) if i.attrib.get("addon") == "xbmc.gui"]
        if not gui:
            self.r.erreur("addon.xml : <import addon=\"xbmc.gui\"> manquant")
        for ext in a.findall("extension"):
            point = ext.attrib.get("point")
            if point == "xbmc.gui.skin":
                if ext.attrib.get("debugging", "false") == "true":
                    self.r.avert("addon.xml : debugging=\"true\" (à repasser à false avant diffusion)")
                for res in ext.findall("res"):
                    d = SRC / res.attrib.get("folder", "")
                    if not d.is_dir():
                        self.r.erreur(f"addon.xml : dossier de résolution « {res.attrib.get('folder')} » absent")
                    elif res.attrib.get("default") == "true":
                        self.dossier_xml = d
            elif point == "xbmc.addon.metadata":
                assets = ext.find("assets")
                for asset in (assets.enfants if assets else []):
                    if asset.texte and not (SRC / asset.texte).exists():
                        self.r.erreur(f"addon.xml : <{asset.tag}> {asset.texte} introuvable")
                if not ext.find("license"):
                    self.r.avert("addon.xml : <license> manquante")
        return True

    def charger_ressources(self):
        media = SRC / "media"
        if media.is_dir():
            self.medias = {p.relative_to(media).as_posix().lower() for p in media.rglob("*") if p.is_file()}
        # couleurs
        for f in sorted((SRC / "colors").glob("*.xml")):
            try:
                for c in lire_xml(f).findall("color"):
                    self.couleurs.add(c.attrib.get("name", "").lower())
            except ValueError as e:
                self.r.erreur(str(e))
        # polices
        font = self.dossier_xml / "Font.xml"
        if not font.exists():
            self.r.erreur("Font.xml manquant")
        else:
            try:
                racine = lire_xml(font)
                jeux = racine.findall("fontset")
                if not jeux:
                    self.r.erreur("Font.xml : aucun <fontset>")
                for jeu in jeux:
                    noms = set()
                    for f in jeu.findall("font"):
                        n = f.find("name")
                        fichier = f.find("filename")
                        if n is None or not n.texte:
                            self.r.erreur(f"{f.ou()} : police sans <name>")
                            continue
                        noms.add(n.texte)
                        if fichier is None or not (SRC / "fonts" / fichier.texte).exists():
                            nomf = fichier.texte if fichier is not None else "?"
                            self.r.erreur(f"{f.ou()} : fichier de police fonts/{nomf} introuvable")
                    if "font13" not in noms:
                        self.r.erreur(f"Font.xml : le jeu « {jeu.attrib.get('id')} » doit définir font13 (police de secours de Kodi)")
                    self.polices |= noms
            except ValueError as e:
                self.r.erreur(str(e))
        # includes (Includes.xml et fichiers référencés par <include file="…"/>)
        a_lire = [self.dossier_xml / "Includes.xml"]
        vus = set()
        while a_lire:
            f = a_lire.pop()
            if f in vus or not f.exists():
                continue
            vus.add(f)
            try:
                racine = lire_xml(f)
            except ValueError as e:
                self.r.erreur(str(e))
                continue
            for n in racine.enfants:
                if n.tag == "include" and "file" in n.attrib:
                    a_lire.append(self.dossier_xml / n.attrib["file"])
                elif n.tag == "include" and "name" in n.attrib:
                    if n.attrib["name"] in self.includes:
                        self.r.avert(f"{n.ou()} : include « {n.attrib['name']} » défini deux fois")
                    self.includes[n.attrib["name"]] = n
                elif n.tag == "constant":
                    self.constantes.add(n.attrib.get("name"))
                elif n.tag == "variable":
                    self.variables.add(n.attrib.get("name"))
                elif n.tag == "expression":
                    self.expressions.add(n.attrib.get("name"))
                    if RE_PAREN_GROUPE.search(n.texte):
                        self.r.erreur(f"{n.ou()} : regroupement par ( ) dans l'expression « {n.attrib.get('name')} » : "
                                      "Kodi attend [ ]")
                    if not balance(n.texte):
                        self.r.erreur(f"{n.ou()} : parenthèses ou crochets déséquilibrés dans l'expression « {n.attrib.get('name')} »")

    # ---------- includes ----------

    def _cloner(self, n, params, via):
        c = copy.copy(n)
        c.attrib = {k: self._subst(v, params) for k, v in n.attrib.items()}
        c.texte = self._subst(n.texte, params)
        c.enfants = [self._cloner(e, params, via) for e in n.enfants]
        c.via = n.via or via
        return c

    @staticmethod
    def _subst(s, params):
        if params is None or "$PARAM[" not in s:
            return s
        return RE_PARAM.sub(lambda m: params.get(m.group(1), m.group(0)), s)

    def developper(self, n, pile=()):
        """Remplace récursivement les <include> d'un nœud par leur contenu."""
        nouveaux = []
        for e in n.enfants:
            if e.tag != "include":
                self.developper(e, pile)
                nouveaux.append(e)
                continue
            nom = e.attrib.get("content") or e.texte
            defn = self.includes.get(nom)
            if defn is None:
                self.r.erreur(f"{e.ou()} : include « {nom} » inconnu")
                continue
            if nom in pile:
                self.r.erreur(f"{e.ou()} : include « {nom} » récursif")
                continue
            # paramètres déclarés (valeurs par défaut) puis passés
            declares = {p.attrib["name"]: p.texte for p in defn.findall("param") if "name" in p.attrib}
            passes = {}
            for p in e.findall("param"):
                nomp = p.attrib.get("name")
                if nomp not in declares:
                    self.r.avert(f"{p.ou()} : paramètre « {nomp} » non déclaré par l'include « {nom} »")
                passes[nomp] = p.attrib.get("value", p.texte)
            for nomp, defaut in declares.items():
                if not defaut and nomp not in passes:
                    self.r.avert(f"{e.ou()} : include « {nom} » appelé sans le paramètre « {nomp} » (vide par défaut)")
            params = dict(declares)
            params.update(passes)
            corps = defn.find("definition")
            enfants = corps.enfants if corps is not None else [x for x in defn.enfants if x.tag != "param"]
            for x in enfants:
                clone = self._cloner(x, params, nom)
                tmp = Noeud("_", {}, clone.fichier, clone.ligne)
                tmp.enfants = [clone]
                self.developper(tmp, pile + (nom,))
                nouveaux.extend(tmp.enfants)
        n.enfants = nouveaux

    # ---------- contrôles d'une fenêtre ----------

    def verifier_fenetre(self, chemin):
        try:
            racine = lire_xml(chemin)
        except ValueError as e:
            self.r.erreur(str(e))
            return
        if racine.tag != "window":
            self.r.erreur(f"{chemin.name} : la racine doit être <window>, pas <{racine.tag}>")
            return
        self.developper(racine)

        ids = {}
        types = {}

        def collecter(n, dans_gabarit=False):
            for e in n.enfants:
                gabarit = dans_gabarit or e.tag in ("itemlayout", "focusedlayout", "content")
                if e.tag == "control" and not gabarit:
                    i = e.attrib.get("id", "")
                    if i.lstrip("-").isdigit():
                        if i in ids:
                            self.r.avert(f"{e.ou()} : id {i} déjà utilisé ({ids[i].ou()})")
                        else:
                            ids[i] = e
                            types[i] = e.attrib.get("type")
                    elif i:
                        self.r.erreur(f"{e.ou()} : id « {i} » non numérique")
                    if not e.attrib.get("type"):
                        self.r.erreur(f"{e.ou()} : <control> sans attribut type")
                collecter(e, gabarit)

        collecter(racine)

        for n in racine.iter():
            ou = n.ou()
            # paramètres non résolus
            for s in [n.texte, *n.attrib.values()]:
                for m in RE_PARAM.finditer(s):
                    self.r.erreur(f"{ou} : $PARAM[{m.group(1)}] non résolu (hors include ou paramètre manquant)")
                for m in RE_VAR.finditer(s):
                    if m.group(1) not in self.variables:
                        self.r.erreur(f"{ou} : variable $VAR[{m.group(1)}] non définie")
                for m in RE_EXP.finditer(s):
                    if m.group(1) not in self.expressions:
                        self.r.erreur(f"{ou} : expression $EXP[{m.group(1)}] non définie")
                for m in RE_LOCALIZE.finditer(s):
                    if 31000 <= int(m.group(1)) <= 33999 and not (SRC / "language").is_dir():
                        self.r.erreur(f"{ou} : $LOCALIZE[{m.group(1)}] est une chaîne du skin mais src/language/ n'existe pas")
            conds = [n.texte] if n.tag in TAG_CONDITIONS else []
            conds += [v for k, v in n.attrib.items() if k == "condition"]
            booleens = ([n.texte] if n.tag in TAG_BOOLEENS else []) + [v for k, v in n.attrib.items() if k == "condition"]
            for s in booleens:
                if RE_PAREN_GROUPE.search(s):
                    self.r.erreur(f"{ou} : regroupement par ( ) dans une condition : Kodi attend [ ] — {s}")
            for s in conds:
                if not balance(s):
                    self.r.erreur(f"{ou} : parenthèses ou crochets déséquilibrés dans <{n.tag}> : {s}")
            # navigation
            if n.tag in TAG_NAV or n.tag in ("defaultcontrol", "menucontrol"):
                cible = n.texte
                if cible.isdigit() and cible not in ids:
                    self.r.erreur(f"{ou} : <{n.tag}> vise l'id {cible}, absent de la fenêtre")
            # SetFocus(id) dans une action : l'id doit exister (0 sert de valeur neutre aux includes)
            if n.tag in TAG_NAV or n.tag in ("onclick", "onfocus", "onunfocus", "onload", "onback"):
                for cible in RE_SETFOCUS.findall(n.texte):
                    if cible != "0" and cible not in ids:
                        self.r.erreur(f"{ou} : SetFocus({cible}) vise un id absent de la fenêtre")
            if n.tag == "views":
                for v in [x.strip() for x in n.texte.split(",") if x.strip()]:
                    # Kodi n'exécute pas le <onclick> des vues d'une fenêtre média (un clic ouvre le dossier)
                    if v in ids and ids[v].find("onclick") is not None:
                        self.r.erreur(f"{ids[v].ou()} : la vue {v} a un <onclick>, que Kodi ignore dans une "
                                      "fenêtre média — passer par un conteneur à <content> (voir MyMusicNav.xml)")
                    if v not in ids:
                        self.r.erreur(f"{ou} : la vue {v} n'existe pas")
                    elif types[v] not in CONTENEURS:
                        self.r.erreur(f"{ou} : la vue {v} est un {types[v]}, pas un conteneur")
            # pulsation du focus
            if n.tag == "control" and n.attrib.get("type") in PULSANTS:
                pulse = n.find("pulseonselect")
                if pulse is None or pulse.texte != "false":
                    self.r.avert(f"{ou} : {n.attrib['type']} sans <pulseonselect>false</pulseonselect> "
                                 "(le focus clignoterait en boucle)")
            # polices
            if n.tag == "font" and n.texte and "$" not in n.texte and n.texte not in self.polices:
                self.r.erreur(f"{ou} : police « {n.texte} » absente de Font.xml")
            # couleurs
            valeurs = [n.texte] if n.tag in TAG_COULEUR else []
            valeurs += [v for k, v in n.attrib.items() if k in ATTR_COULEUR]
            for v in valeurs:
                if v and not v.startswith("$") and not RE_HEX.match(v) and v.lower() not in self.couleurs:
                    self.r.erreur(f"{ou} : couleur « {v} » inconnue (ni AARRGGBB ni définie dans colors/)")
            # textures
            fichiers = []
            if (n.tag.startswith("texture") or n.tag in ("midtexture", "lefttexture", "righttexture",
                                                           "overlaytexture", "bordertexture", "imagepath")) and n.texte:
                fichiers.append(n.texte)
            if "diffuse" in n.attrib:
                fichiers.append(n.attrib["diffuse"])
            for f in fichiers:
                if any(d in f for d in DYNAMIQUE) or f.startswith(("/", "DefaultFolder", "Default")):
                    continue
                if f.lower() not in self.medias:
                    self.r.erreur(f"{ou} : texture « {f} » introuvable dans media/")

    def verifier(self):
        if not self.charger_addon():
            return
        self.charger_ressources()
        fenetres = sorted(p for p in self.dossier_xml.glob("*.xml") if p.name not in NON_FENETRES)
        for f in fenetres:
            self.verifier_fenetre(f)
        presents = {p.name for p in self.dossier_xml.glob("*.xml")}
        for obligatoire in ("Home.xml", "Startup.xml", "Font.xml"):
            if obligatoire not in presents:
                self.r.erreur(f"{obligatoire} manquant : Kodi ne peut pas charger le skin")
        manquants = [f"{f[:-4]} ({pourquoi})" for f, pourquoi in FENETRES_CONSEILLEES.items() if f not in presents]
        if manquants:
            self.r.info("fenêtres non dessinées (Kodi n'affichera rien et notera une erreur dans le journal) :\n"
                        + "\n".join(f"          - {m}" for m in manquants))
        # la notice doit annoncer la même version que addon.xml
        for v in versions_notice():
            if v != self.version:
                self.r.avert(f"LISEZMOI.md annonce la version {v}, addon.xml dit {self.version} "
                             f"(`make version V={self.version}` pour aligner)")
                break
        # médias jamais utilisés
        utilises = set()
        for f in self.dossier_xml.glob("*.xml"):
            texte = f.read_text("utf-8").lower()
            utilises |= {m for m in self.medias if m in texte}
        inutiles = sorted(self.medias - utilises)
        if inutiles:
            self.r.info("médias jamais référencés : " + ", ".join(inutiles))


def cmd_check(_args=None):
    r = Rapport()
    Skin(r).verifier()
    r.afficher()
    return 1 if r.erreurs else 0


# ============================================================================
#  Kodi local
# ============================================================================

def kodi_dir():
    if os.environ.get("KODI_DIR"):
        return Path(os.environ["KODI_DIR"]).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Kodi"
    if sys.platform.startswith("win"):
        return Path(os.environ.get("APPDATA", "")) / "Kodi"
    return Path.home() / ".kodi"


def kodi_log():
    if os.environ.get("KODI_LOG"):
        return Path(os.environ["KODI_LOG"]).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library/Logs/kodi.log"
    if sys.platform.startswith("win"):
        return kodi_dir() / "kodi.log"
    return kodi_dir() / "temp/kodi.log"


def kodi_bin():
    if os.environ.get("KODI_BIN"):
        return os.environ["KODI_BIN"]
    if sys.platform == "darwin":
        return "/Applications/Kodi.app/Contents/MacOS/Kodi"
    return shutil.which("kodi") or "kodi"


def id_addon():
    r = Rapport()
    s = Skin(r)
    s.charger_addon()
    if not s.id_addon:
        r.afficher()
        sys.exit(1)
    return s.id_addon, s.version


def cmd_link(args):
    ident, _ = id_addon()
    cible = kodi_dir() / "addons" / ident
    cible.parent.mkdir(parents=True, exist_ok=True)
    if cible.is_symlink():
        cible.unlink()
    elif cible.exists():
        if "--force" not in args:
            print(f"{cible} existe déjà et n'est pas un lien (version installée depuis un zip ?).\n"
                  f"Relance avec --force pour la renommer en {cible.name}.bak et la remplacer par le lien.")
            return 1
        bak = cible.with_name(cible.name + ".bak")
        if bak.exists():
            shutil.rmtree(bak)
        cible.rename(bak)
        print(f"ancienne version déplacée dans {bak}")
    cible.symlink_to(SRC, target_is_directory=True)
    print(f"lien créé : {cible} -> {SRC}")
    print("Ensuite : lance Kodi (`make run`), puis `make setup` pour l'activer et le choisir.")
    return 0


def cmd_unlink(_args):
    ident, _ = id_addon()
    cible = kodi_dir() / "addons" / ident
    if cible.is_symlink():
        cible.unlink()
        print(f"lien retiré : {cible}")
        bak = cible.with_name(cible.name + ".bak")
        if bak.exists():
            bak.rename(cible)
            print(f"version précédente restaurée depuis {bak}")
    else:
        print(f"aucun lien à {cible}")
    return 0


def cmd_run(args):
    binaire = kodi_bin()
    if not (Path(binaire).exists() or shutil.which(binaire)):
        print(f"Kodi introuvable ({binaire}). Installe-le ou indique son chemin dans KODI_BIN.")
        return 1
    options = ["--debug"] + (["--windowing=x11"] if "--x11" in args else [])
    if "--fenetre" in args or "--windowed" in args:
        options.append("--windowed")
    print(f"lancement : {binaire} {' '.join(options)}")
    print(f"journal   : {kodi_log()}  (`make log` dans un autre terminal)")
    return subprocess.call([binaire, *options])


FILTRE_LOG = re.compile(r"(error|warning|skin|\.xml|include|texture|font|unable|failed|"
                        r"<general>: (?:ADDON|CSkinInfo))", re.I)


def cmd_log(args):
    chemin = kodi_log()
    tout = "--all" in args
    print(f"suivi de {chemin}{'' if tout else ' (filtré ; --all pour tout voir)'} — Ctrl+C pour arrêter")
    while not chemin.exists():
        time.sleep(0.5)
    couleur = sys.stdout.isatty()
    with chemin.open("r", encoding="utf-8", errors="replace") as f:
        f.seek(0, os.SEEK_END)
        inode = os.stat(chemin).st_ino
        try:
            while True:
                ligne = f.readline()
                if not ligne:
                    time.sleep(0.2)
                    # Kodi recrée le fichier à chaque démarrage
                    try:
                        if os.stat(chemin).st_ino != inode:
                            print("--- nouveau journal (Kodi a redémarré) ---")
                            f.close()
                            f = chemin.open("r", encoding="utf-8", errors="replace")
                            inode = os.stat(chemin).st_ino
                    except FileNotFoundError:
                        pass
                    continue
                if tout or FILTRE_LOG.search(ligne):
                    if couleur and "error" in ligne.lower():
                        ligne = f"\033[31m{ligne.rstrip()}\033[0m\n"
                    elif couleur and "warning" in ligne.lower():
                        ligne = f"\033[33m{ligne.rstrip()}\033[0m\n"
                    sys.stdout.write(ligne)
                    sys.stdout.flush()
        except KeyboardInterrupt:
            return 0


# ----- EventServer de Kodi (UDP 9777), même protocole que kodi-send -----
# Il faut que « Autoriser le contrôle à distance par des applications sur cet appareil »
# soit activé (Paramètres › Services › Contrôle), ce qui est le cas par défaut.

def _paquet(type_paquet, charge, uid):
    entete = (b"XBMC" + bytes([2, 0]) + struct.pack("!H", type_paquet)
              + struct.pack("!II", 1, 1) + struct.pack("!H", len(charge))
              + struct.pack("!I", uid) + b"\0" * 10)
    return entete + charge


def envoyer(*commandes):
    hote = os.environ.get("KODI_HOST", "127.0.0.1")
    uid = int(time.time()) & 0xFFFFFFFF
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        helo = b"clearkodi-dev\0" + bytes([0]) + struct.pack("!HII", 0, 0, 0)
        s.sendto(_paquet(0x01, helo, uid), (hote, 9777))
        for cmd in commandes:
            s.sendto(_paquet(0x0A, bytes([0x01]) + cmd.encode() + b"\0", uid), (hote, 9777))
            time.sleep(0.05)
        s.sendto(_paquet(0x02, b"", uid), (hote, 9777))  # BYE
    finally:
        s.close()


def cmd_send(args):
    if not args:
        print('usage : clearkodi.py send "ActivateWindow(music)"')
        return 1
    envoyer(*args)
    print("envoyé : " + ", ".join(args))
    return 0


def cmd_reload(_args):
    envoyer("ReloadSkin()")
    print("ReloadSkin() envoyé à Kodi")
    return 0


def cmd_debug(_args):
    envoyer("Skin.ToggleDebug")
    print("Skin.ToggleDebug envoyé (affiche la fenêtre et le contrôle sous le pointeur)")
    return 0


def cmd_setup(_args):
    ident, _ = id_addon()
    envoyer("UpdateLocalAddons", f"EnableAddon({ident})")
    time.sleep(1.5)
    envoyer("ActivateWindow(interfacesettings)")
    print(f"Kodi a été invité à détecter et activer {ident}.\n"
          "Dans Interface › Skin › Skin, choisis « Clear Kodi » (une seule fois).")
    return 0


def cmd_watch(_args):
    def etat():
        return {p: p.stat().st_mtime for p in SRC.rglob("*") if p.is_file() and p.name not in EXCLUS}

    print(f"surveillance de {SRC} — chaque enregistrement vérifie le XML puis recharge le skin (Ctrl+C pour arrêter)")
    avant = etat()
    try:
        while True:
            time.sleep(0.5)
            maintenant = etat()
            if maintenant == avant:
                continue
            time.sleep(0.3)  # laisse l'éditeur finir d'écrire
            maintenant = etat()
            changes = [p.relative_to(SRC).as_posix() for p in maintenant if maintenant[p] != avant.get(p)]
            avant = maintenant
            print(time.strftime("%H:%M:%S"), "modifié :", ", ".join(changes) or "(suppression)")
            r = Rapport()
            Skin(r).verifier()
            if r.erreurs:
                r.infos = []
                r.afficher()
                print("rechargement annulé : corrige d'abord les erreurs")
                continue
            if "addon.xml" in changes:
                print("addon.xml modifié : il faut redémarrer Kodi pour qu'il soit relu")
            envoyer("ReloadSkin()")
            print("  -> skin rechargé")
    except KeyboardInterrupt:
        return 0


# ============================================================================
#  Version
# ============================================================================
# Une seule source : l'attribut version de src/addon.xml. Kodi le compare pour savoir
# si un zip est plus récent que le skin installé. La notice (LISEZMOI.md) le recopie.

RE_VERSION_ADDON = re.compile(r'(<addon\b[^>]*?\bversion=")([^"]+)(")', re.S)
RE_VERSION_NOTICE = re.compile(r"(^Version |skin\.clearkodi-)(\d+\.\d+\.\d+)", re.M)


def versions_notice():
    notice = SRC / "LISEZMOI.md"
    return [m.group(2) for m in RE_VERSION_NOTICE.finditer(notice.read_text("utf-8"))] if notice.exists() else []


def cmd_version(args):
    addon = SRC / "addon.xml"
    texte = addon.read_text("utf-8")
    m = RE_VERSION_ADDON.search(texte)
    actuelle = m.group(2)
    if not args:
        print(actuelle)
        autres = sorted(set(versions_notice()) - {actuelle})
        if autres:
            print(f"attention : LISEZMOI.md mentionne {', '.join(autres)}")
        return 0
    demande = args[0]
    parties = re.match(r"^(\d+)\.(\d+)\.(\d+)", actuelle)
    if demande in ("patch", "minor", "major"):
        if not parties:
            print(f"version actuelle « {actuelle} » illisible : donne la nouvelle en entier (x.y.z)")
            return 1
        ma, mi, pa = map(int, parties.groups())
        nouvelle = {"major": f"{ma + 1}.0.0", "minor": f"{ma}.{mi + 1}.0", "patch": f"{ma}.{mi}.{pa + 1}"}[demande]
    elif re.match(r"^\d+\.\d+\.\d+$", demande):
        nouvelle = demande
    else:
        print("usage : clearkodi.py version [x.y.z|patch|minor|major]")
        return 2
    addon.write_text(RE_VERSION_ADDON.sub(lambda x: x.group(1) + nouvelle + x.group(3), texte, count=1), "utf-8")
    notice = SRC / "LISEZMOI.md"
    if notice.exists():
        notice.write_text(RE_VERSION_NOTICE.sub(lambda x: x.group(1) + nouvelle, notice.read_text("utf-8")), "utf-8")
    print(f"{actuelle} -> {nouvelle} (addon.xml, LISEZMOI.md)")
    print("ensuite : make dist")
    return 0


# ============================================================================
#  Diffusion
# ============================================================================

def cmd_dist(_args):
    r = Rapport()
    skin = Skin(r)
    skin.verifier()
    # la diffusion exige debugging="false"
    r.avertissements, debug = [a for a in r.avertissements if "debugging" not in a], \
        [a for a in r.avertissements if "debugging" in a]
    r.erreurs += debug
    r.infos = []
    if r.erreurs:
        r.afficher()
        print("zip non créé.")
        return 1
    if r.avertissements:
        r.afficher()
    ident, version = skin.id_addon, skin.version
    DIST.mkdir(exist_ok=True)
    sortie = DIST / f"{ident}-{version}.zip"
    fichiers = sorted(p for p in SRC.rglob("*")
                      if p.is_file() and not any(part in EXCLUS or part.startswith(".")
                                                 for part in p.relative_to(SRC).parts))
    # Même structure que `zip -r` : une entrée par dossier, puis les fichiers,
    # avec les droits Unix complets (type + permissions). Date fixe : deux builds
    # du même source donnent le même zip.
    date = (2020, 1, 1, 0, 0, 0)
    dossiers = sorted({f"{ident}/"} | {f"{ident}/{d.as_posix()}/" for p in fichiers
                                        for d in p.relative_to(SRC).parents if d.as_posix() != "."})
    with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for d in dossiers:
            info = zipfile.ZipInfo(d, date_time=date)
            info.external_attr = (0o40755 << 16) | 0x10  # dossier Unix + attribut MS-DOS « répertoire »
            z.writestr(info, b"")
        for p in fichiers:
            info = zipfile.ZipInfo(f"{ident}/{p.relative_to(SRC).as_posix()}", date_time=date)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16  # fichier ordinaire, rw-r--r--
            z.writestr(info, p.read_bytes())
    somme = hashlib.sha256(sortie.read_bytes()).hexdigest()
    print(f"{sortie.relative_to(ROOT)}  ({len(fichiers)} fichiers, {sortie.stat().st_size // 1024} Ko)")
    print(f"sha256 {somme}")
    print("Installation : Kodi › Extensions › Installer depuis un fichier zip.")
    return 0


# ============================================================================

COMMANDES = {
    "check": cmd_check, "link": cmd_link, "unlink": cmd_unlink, "run": cmd_run, "log": cmd_log,
    "setup": cmd_setup, "reload": cmd_reload, "watch": cmd_watch, "debug": cmd_debug,
    "send": cmd_send, "version": cmd_version, "dist": cmd_dist,
}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDES:
        print(__doc__.strip())
        return 0 if len(sys.argv) < 2 else 2
    return COMMANDES[sys.argv[1]](sys.argv[2:]) or 0


if __name__ == "__main__":
    sys.exit(main())
