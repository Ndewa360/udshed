"""Procès-verbaux (matière, UE, récapitulatif) : mise en page et couleurs des PV d'origine (en-tête à
cases, statistiques et évaluations côte à côte, une colonne par UE avec code vertical et crédits dessous…).

Un modèle encore identique à son modèle par défaut précédent (empreinte de la disposition) reçoit la
nouvelle disposition et le nouveau style ; un modèle retouché garde sa disposition et ne reçoit le
nouveau style que si le sien est encore celui par défaut."""

import hashlib
import json

import frappe

# Dispositions par défaut précédentes : d'origine, puis première version reprise des PV d'origine.
DISPOSITIONS = {
	"Procès-verbal de matière": {"fbd332485747373ebb3b1bdea5f65bab", "c99ad33e798bf3e72c2414faadf96959"},
	"Procès-verbal d'UE": {"06b768b9213053ace99f6bf144a7a77b", "fd7e073e2ce7de347b3fc99c6821320b"},
	"Procès-verbal récapitulatif": {"63eeb33e5afb209b04c69a617cf06175", "ad12f3ddbba4371e2f22ad3f71d24bb7"},
}
STYLES = {"2982b8cdece24dbf7577db957b4423d5", "a472110df0dea1b7b4c82f2dd127a225", "25e13905d52b75363c296455e62ec4f8",
		  "1aff53d9509ade652089213a8ef7bcf9"}


def _md5(texte):
	return hashlib.md5((texte or "").encode("utf-8")).hexdigest()


def execute():
	from udshed.utils.documents_defauts import modeles

	defauts = {m["type_acte"]: m for m in modeles()}
	for type_acte, anciennes in DISPOSITIONS.items():
		m = defauts[type_acte]
		for nom, layout, css in frappe.db.sql("select name, layout, css from `tabModele Acte` where type_acte = %s",
											  type_acte):
			valeurs = {}
			if _md5(layout) in anciennes:
				valeurs["layout"] = json.dumps({"elements": m["elements"]}, ensure_ascii=False)
				valeurs["css"] = m["css"]
			elif _md5(css) in STYLES or not (css or "").strip():
				valeurs["css"] = m["css"]
			if valeurs:
				frappe.db.set_value("Modele Acte", nom, valeurs, update_modified=False)
