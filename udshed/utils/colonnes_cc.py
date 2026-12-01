"""Colonnes de contrôle continu d'une matière (CC1, CC2…) et leur coefficient.

Chaque matière peut avoir plusieurs contrôles continus. Leur liste (libellé, coefficient, ordre) est portée
par le DocType « Colonne CC » et se règle depuis l'écran de saisie. Sans réglage, la matière a une seule
colonne « CC » (ou les libellés déjà présents sur les notes : données antérieures).

La moyenne CC suit la méthode des Paramètres (Udshed Setting › Saisie et contrôle continu), sauf si la
formule du cycle en fixe une : moyenne arithmétique, N meilleures notes ou moyenne pondérée par les
coefficients des colonnes. Un absent (ABS) à un contrôle compte 0.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

DOCTYPE = "Colonne CC"
LIBELLE_DEFAUT = "CC"


def colonnes(teaching_unit):
	"""Colonnes réglées pour la matière : [{libelle, coefficient}], dans l'ordre ([] sans réglage)."""
	if not teaching_unit:
		return []
	return [
		frappe._dict(libelle=r.libelle, coefficient=flt(r.coefficient) if r.coefficient is not None else 1.0)
		for r in frappe.get_all(DOCTYPE, filters={"teaching_unit": teaching_unit},
								fields=["libelle", "coefficient", "ordre"], order_by="ordre asc, creation asc")
	]


def colonnes_affichees(teaching_unit, libelles_existants=()):
	"""Colonnes à afficher : le réglage de la matière, sinon les libellés déjà saisis, sinon « CC »."""
	cols = colonnes(teaching_unit)
	if cols:
		return cols
	libelles = []
	for l in libelles_existants:
		if l and l not in libelles:
			libelles.append(l)
	return [frappe._dict(libelle=l, coefficient=1.0) for l in (libelles or [LIBELLE_DEFAUT])]


def definir(teaching_unit, nouvelles):
	"""Remplace les colonnes CC de la matière (et des matières liées à elle).

	`nouvelles` : [{libelle, coefficient, ancien_libelle?}]. Un renommage (ancien_libelle) est reporté sur
	les notes déjà saisies ; une colonne supprimée qui porte des notes est refusée. Les notes concernées sont
	recalculées (moyenne CC, note finale).
	"""
	from udshed.utils.planning_conflits import groupe_du_cours

	propres = []
	vus = set()
	for i, c in enumerate(nouvelles or []):
		libelle = (c.get("libelle") or "").strip()
		if not libelle:
			continue
		if libelle.lower() in vus:
			frappe.throw(_("La colonne « {0} » apparaît deux fois.").format(libelle))
		vus.add(libelle.lower())
		coef = flt(c.get("coefficient") if c.get("coefficient") not in (None, "") else 1)
		if coef < 0:
			frappe.throw(_("Le coefficient de « {0} » ne peut pas être négatif.").format(libelle))
		propres.append(frappe._dict(libelle=libelle, coefficient=coef, ordre=i + 1,
									ancien=(c.get("ancien_libelle") or "").strip() or None))
	if not propres:
		frappe.throw(_("Indiquez au moins une colonne de contrôle continu."))

	matieres = sorted(groupe_du_cours(teaching_unit)) or [teaching_unit]
	renommages = {c.ancien: c.libelle for c in propres if c.ancien and c.ancien != c.libelle}
	gardes = {c.libelle for c in propres} | set(renommages)
	for tu in matieres:
		anciennes = [c.libelle for c in colonnes_affichees(tu, _libelles_saisis(tu))]
		for libelle in anciennes:
			if libelle in gardes:
				continue
			n = frappe.db.sql("""select count(*) from `tabNote CC Item` i
				join `tabSession Examen Note` n on n.name = i.parent
				where n.teaching_unit = %s and i.cc_label = %s""", (tu, libelle))[0][0]
			if n:
				frappe.throw(_("La colonne « {0} » porte déjà {1} note(s) : videz-les avant de la supprimer, "
							   "ou renommez-la.").format(libelle, n))

	for tu in matieres:
		frappe.db.delete(DOCTYPE, {"teaching_unit": tu})
		for c in propres:
			frappe.get_doc({"doctype": DOCTYPE, "teaching_unit": tu, "libelle": c.libelle,
							"coefficient": c.coefficient, "ordre": c.ordre}).insert(ignore_permissions=True)
		_reporter_sur_notes(tu, renommages, {c.libelle: c.coefficient for c in propres})
	return colonnes(teaching_unit)


def _libelles_saisis(teaching_unit):
	return frappe.db.sql_list("""select distinct i.cc_label from `tabNote CC Item` i
		join `tabSession Examen Note` n on n.name = i.parent where n.teaching_unit = %s order by i.idx""", teaching_unit)


def _reporter_sur_notes(teaching_unit, renommages, coefficients):
	"""Renomme les contrôles saisis, met à jour leur coefficient puis recalcule les notes."""
	noms = frappe.get_all("Session Examen Note", filters={"teaching_unit": teaching_unit}, pluck="name")
	for nom in noms:
		doc = frappe.get_doc("Session Examen Note", nom)
		for row in doc.notes_cc:
			row.cc_label = renommages.get(row.cc_label, row.cc_label)
			row.cc_weight = coefficients.get(row.cc_label, row.cc_weight)
		# Recalcul systématique : la méthode pondérée et la complétude dépendent des colonnes.
		frappe.flags.correction_note_autorisee = True
		try:
			doc.save(ignore_permissions=True)
		finally:
			frappe.flags.correction_note_autorisee = False


def coefficient(teaching_unit, libelle, defaut=1.0):
	for c in colonnes(teaching_unit):
		if c.libelle == libelle:
			return c.coefficient
	return defaut


def nb_colonnes(teaching_unit):
	return cint(frappe.db.count(DOCTYPE, {"teaching_unit": teaching_unit}))
