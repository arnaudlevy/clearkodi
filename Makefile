# Clear Kodi — raccourcis vers tools/clearkodi.py (détails : python3 tools/clearkodi.py)
PY ?= python3
OUTIL = $(PY) tools/clearkodi.py

.PHONY: help check link unlink run log setup reload watch debug version textures dist clean

help:
	@$(OUTIL)

check:   ## vérifie XML, includes, polices, couleurs, textures et navigation
	@$(OUTIL) check

link:    ## branche src/ dans le dossier addons de Kodi (lien symbolique)
	@$(OUTIL) link

unlink:
	@$(OUTIL) unlink

run:     ## lance Kodi avec le journal en mode debug
	@$(OUTIL) run

log:     ## suit kodi.log (erreurs et messages utiles au skin)
	@$(OUTIL) log

setup:   ## demande à Kodi (déjà lancé) de détecter et d'activer le skin
	@$(OUTIL) setup

reload:  ## recharge le skin dans Kodi
	@$(OUTIL) reload

watch:   ## vérifie et recharge le skin à chaque enregistrement
	@$(OUTIL) watch

debug:   ## affiche/masque le calque de debug (fenêtre, contrôle sous le pointeur)
	@$(OUTIL) debug

version: ## affiche la version ; make version V=0.2.0 (ou V=patch|minor|major) la change
	@$(OUTIL) version $(V)

textures: ## régénère les textures calculées de media/ (ombres de focus, soulignement)
	@$(PY) tools/textures.py

dist:    ## vérifie puis crée dist/skin.clearkodi-<version>.zip
	@$(OUTIL) dist

clean:
	rm -rf dist
