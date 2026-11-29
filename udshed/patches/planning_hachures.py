"""Planning : cases sans cours hachurées (gris) et cases TPE hachurées (teal), coordonnateur aligné à gauche.

Le style du modèle « Planning hebdomadaire » est remplacé seulement s'il n'a pas été retouché dans l'éditeur
(empreinte identique au style par défaut précédent)."""

import hashlib

import frappe

ANCIENS_STYLES = {"a0e749f2445af01a7ac979941bd08d7e", "723b08bc922839c9a646f8b48c9464c8"}


def execute():
	maj_style(ANCIENS_STYLES)


def maj_style(anciens):
	"""Pose le style par défaut actuel du planning sur les modèles dont le style est vide ou l'un des `anciens`."""
	from udshed.utils.documents_themes import css

	for nom, style in frappe.get_all("Modele Acte", filters={"type_acte": "Planning hebdomadaire"}, fields=["name", "css"],
									 as_list=True):
		if hashlib.md5((style or "").encode("utf-8")).hexdigest() in anciens or not (style or "").strip():
			frappe.db.set_value("Modele Acte", nom, "css", css("Planning hebdomadaire"), update_modified=False)
