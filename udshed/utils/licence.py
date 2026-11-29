# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Licence d'udshed : marque « Udshed » sur les documents imprimés.

Tous les documents générés à partir d'un modèle portent :
  - le logo d'Udshed en filigrane ;
  - en bas de page, la mention « Document généré par Udshed — contact@ndewa360.com ».

Ces marques ne se retirent qu'avec une clé d'activation payée (chantier à venir : la vérification
de la clé remplacera `filigrane_retire()`). En attendant, elles sont toujours présentes et ne se
règlent pas depuis les modèles.
"""

import frappe

MENTION = "Document généré par Udshed — contact@ndewa360.com"
LOGO_UDSHED = ("udshed", "public", "images", "logo1.png")


def filigrane_retire():
	"""Vrai seulement avec une clé d'activation valide (non disponible pour l'instant)."""
	return False


def logo_udshed():
	"""Logo d'Udshed (data-URI), embarqué dans le PDF."""
	import base64

	chemin = frappe.get_app_path(*LOGO_UDSHED)
	try:
		with open(chemin, "rb") as f:
			return "data:image/png;base64," + base64.b64encode(f.read()).decode()
	except OSError:
		return ""


def marques_html():
	"""Filigrane (répété sur chaque page) ; chaîne vide si une licence l'a retiré."""
	if filigrane_retire():
		return ""
	logo = logo_udshed()
	return f"<img class='filigrane-udshed' src='{logo}' alt=''>" if logo else ""


def css(une_page=False):
	"""Style des marques, placé APRÈS le style du modèle : le filigrane est dessiné au-dessus du contenu, en
	transparence, pour qu'aucun fond (cellules colorées, hachures, cadres) ni aucun style ajouté dans un modèle
	ne le cache (!important)."""
	position, largeur = ("absolute", "45%") if une_page else ("fixed", "110mm")
	return f"""
.filigrane-udshed {{ display: block !important; visibility: visible !important; position: {position} !important;
	left: 50% !important; top: 50% !important; width: {largeur} !important; height: auto !important;
	transform: translate(-50%, -50%) !important; opacity: 0.08 !important; z-index: 1000 !important;
	pointer-events: none; }}
.mention-udshed {{ display: block !important; visibility: visible !important; position: absolute; left: 0; right: 0;
	bottom: 2mm; text-align: center; font-size: 6.5pt !important; color: #667085 !important; opacity: 1 !important;
	z-index: 1000 !important; font-family: "DejaVu Sans", Arial, sans-serif; }}
"""


CSS = css()
