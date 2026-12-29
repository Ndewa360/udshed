# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Tarifs des vacations : configuration générale, puis faculté, filière et niveau (cascade).

Où se règlent les tarifs :
  - configuration générale (Paramètres) : taux horaire par grade et montant de chaque prestation ;
  - fiche de la faculté : « Configuration générale » (par défaut) ou « Spécifier certains tarifs » ;
  - fiche de la filière : « Configuration de la faculté » (par défaut) ou « Spécifier certains tarifs » ; une
    ligne avec un niveau ne vaut que pour ce niveau (le niveau dépend de la filière qui le contient).

Taux horaire d'une séance, grade par grade (la règle la plus précise l'emporte) :
  1. taux négocié de la convention de l'enseignant (insight/moteur.py) ;
  2. niveau (lignes de la filière portant ce niveau) ;
  3. filière (lignes sans niveau) ;
  4. faculté ;
  5. configuration générale.
À chaque étape, la ligne du type exact (CM, TD, TP) l'emporte sur la ligne « Tous » ; une ligne « Tous » et la
configuration générale sont multipliées par le coefficient du type (Paramètres). Un grade non spécifié à une
étape suit l'étape suivante. Prestations : même cascade, prestation par prestation.

La classe d'une séance est celle du cours sur lequel elle est planifiée (cours porteur) : pour un tronc commun,
c'est la filière du cours porteur qui fixe le taux. Les états de vacation figent les montants : changer un tarif
ne modifie pas les états déjà générés.
"""

import frappe
from frappe import _
from frappe.utils import flt

TYPES = ("CM", "TD", "TP")
SPECIFIER = "Spécifier certains tarifs"
GENERAL = "Configuration générale"
DE_LA_FACULTE = "Configuration de la faculté"


def coefficients():
	s = frappe.get_cached_doc("Udshed Setting")
	return {"CM": flt(s.get("coef_vacation_cm")) or 1.0, "TD": flt(s.get("coef_vacation_td")) or 1.0,
			"TP": flt(s.get("coef_vacation_tp")) or 1.0}


def _actif():
	return frappe.db.has_column("Faculty", "tarifs_vacation") and frappe.db.has_column("Field of study", "tarifs_vacation")


def _lignes(doctype, parents, parenttype):
	"""{parent: {"taux": [...], "prestations": [...]}} des parents donnés."""
	res = {p: {"taux": [], "prestations": []} for p in parents}
	if not parents:
		return res
	for cle, enfant, champs in (("taux", "Tarif Vacation", ["parent", "niveau", "grade", "type_seance", "prix_heure"]),
								("prestations", "Tarif Prestation Vacation", ["parent", "niveau", "prestation", "montant"])):
		for r in frappe.get_all(enfant, filters={"parenttype": parenttype, "parent": ["in", list(parents)],
												  "parentfield": "taux_vacation" if cle == "taux" else "prestations_vacation"},
								fields=champs, order_by="idx asc"):
			res[r.parent][cle].append(r)
	return res


class Bareme:
	"""Tarifs chargés une fois (moteur Insight, génération d'un lot). `academic_year` : gardé pour compatibilité,
	les tarifs ne dépendent pas de l'année (les états figent les montants)."""

	def __init__(self, academic_year=None):
		self.academic_year = academic_year
		self.coef = coefficients()
		s = frappe.get_cached_doc("Udshed Setting")
		self.general = {}
		for ligne in s.get("configuration_des_paiements_par_grade") or []:
			if ligne.grade and ligne.grade not in self.general:
				self.general[ligne.grade] = flt(ligne.prix_heure)
		self.prestations_generales = {}
		for p in s.get("prestations_vacation") or []:
			if p.prestation and p.prestation not in self.prestations_generales:
				self.prestations_generales[p.prestation] = flt(p.montant)
		self.facultes, self.filieres = {}, {}
		if _actif():
			facs = frappe.get_all("Faculty", filters={"tarifs_vacation": SPECIFIER}, fields=["name", "faculty_name"])
			lignes = _lignes("Faculty", [f.name for f in facs], "Faculty")
			for f in facs:
				self.facultes[f.name] = {"libelle": _("Faculté {0}").format(f.faculty_name or f.name), **lignes[f.name]}
			fils = frappe.get_all("Field of study", filters={"tarifs_vacation": SPECIFIER},
								  fields=["name", "name_of_field"])
			lignes = _lignes("Field of study", [f.name for f in fils], "Field of study")
			for f in fils:
				self.filieres[f.name] = {"nom": f.name_of_field or f.name, **lignes[f.name]}
			# Les lignes portent le libellé du niveau (« Licence 1 », unique dans la filière).
			self.libelles_niveaux = {n.name: n.level for n in frappe.get_all(
				"Field of study Level", filters={"parenttype": "Field of study", "parent": ["in", list(self.filieres) or [""]]},
				fields=["name", "level"])}
		else:
			self.libelles_niveaux = {}
		self._cache = {}

	def _etapes(self, classe):
		"""[(libellé, lignes de taux, lignes de prestation)] de la plus précise à la plus générale."""
		etapes = []
		fil = self.filieres.get(classe.get("filiere"))
		niveau = self.libelles_niveaux.get(classe.get("niveau")) or classe.get("niveau_libelle")
		if fil:
			if niveau:
				etapes.append((_("Filière {0} — {1}").format(fil["nom"], niveau),
							   [r for r in fil["taux"] if r.niveau == niveau],
							   [r for r in fil["prestations"] if r.niveau == niveau]))
			etapes.append((_("Filière {0}").format(fil["nom"]),
						   [r for r in fil["taux"] if not r.niveau], [r for r in fil["prestations"] if not r.niveau]))
		fac = self.facultes.get(classe.get("faculte"))
		if fac:
			etapes.append((fac["libelle"], fac["taux"], fac["prestations"]))
		return etapes

	def taux(self, grade, type_code, classe=None):
		"""(taux effectif, libellé de la règle) ; (0, None) si aucune règle ne couvre ce grade.

		`classe` : dict avec faculte, filiere, niveau (None = configuration générale seule)."""
		classe = classe or {}
		cle = (grade, type_code, classe.get("filiere"), classe.get("niveau"), classe.get("faculte"))
		if cle in self._cache:
			return self._cache[cle]
		resultat = (0.0, None)
		for libelle, lignes, _p in self._etapes(classe):
			exacte = next((r for r in lignes if r.grade == grade and r.type_seance == type_code), None)
			tous = next((r for r in lignes if r.grade == grade and (r.type_seance or "Tous") == "Tous"), None)
			if exacte:
				resultat = (flt(exacte.prix_heure), libelle)
				break
			if tous:
				resultat = (flt(tous.prix_heure) * self.coef.get(type_code, 1.0), libelle)
				break
		else:
			if grade in self.general:
				resultat = (self.general[grade] * self.coef.get(type_code, 1.0), _("Configuration générale"))
		self._cache[cle] = resultat
		return resultat

	def prestation(self, prestation, classe=None):
		"""(montant par unité, libellé de la règle) d'une prestation pour une classe (ou en général)."""
		for libelle, _t, lignes in self._etapes(classe or {}):
			r = next((r for r in lignes if r.prestation == prestation), None)
			if r:
				return flt(r.montant), libelle
		return self.prestations_generales.get(prestation, 0.0), _("Configuration générale")


def _grades_options():
	return [g for g in (frappe.get_meta("Tarif Vacation").get_field("grade").options or "").split("\n") if g]


def classe_de(filiere, niveau=None):
	"""Dict classe (faculte, filiere, niveau) pour résoudre un tarif hors moteur Insight."""
	if not filiere:
		return {}
	return {"filiere": filiere, "niveau": niveau, "faculte": frappe.db.get_value("Field of study", filiere, "faculte")}


# ---------------------------------------------------------------------- #
#  Contrôles des tableaux (hook validate : Faculty, Field of study, Udshed Setting)
# ---------------------------------------------------------------------- #
def _controler(doc, champ_taux, champ_prestations, niveaux=None):
	"""Pas de ligne en double ; niveaux de la filière seulement (`niveaux` : libellés, None = sans niveau)."""
	for champ, cle, libelle in ((champ_taux, lambda r: (r.niveau or "", r.grade, r.type_seance or "Tous"),
								 lambda r: f"{r.grade} — {r.type_seance or 'Tous'}"),
								(champ_prestations, lambda r: (r.niveau or "", r.prestation), lambda r: r.prestation)):
		if not champ:
			continue
		vus = set()
		for r in doc.get(champ) or []:
			if niveaux is None:
				r.niveau, r.niveau_libelle = None, None
			elif r.niveau:
				if r.niveau not in niveaux:
					frappe.throw(_("Ligne {0} : ce niveau n'appartient pas à la filière.").format(r.idx))
				r.niveau_libelle = r.niveau
			else:
				r.niveau_libelle = None
			if champ == champ_taux:
				r.type_seance = r.type_seance or "Tous"
				if flt(r.prix_heure) < 0:
					frappe.throw(_("Un taux horaire ne peut pas être négatif."))
			elif flt(r.montant) < 0:
				frappe.throw(_("Un montant de prestation ne peut pas être négatif."))
			k = cle(r)
			if k in vus:
				suffixe = f" ({r.niveau_libelle})" if r.get("niveau_libelle") else ""
				frappe.throw(_("Ligne en double : {0}{1}.").format(libelle(r), suffixe))
			vus.add(k)


def valider_faculte(doc, method=None):
	if doc.meta.has_field("tarifs_vacation"):
		doc.tarifs_vacation = doc.tarifs_vacation or GENERAL
		_controler(doc, "taux_vacation", "prestations_vacation")


def valider_filiere(doc, method=None):
	if doc.meta.has_field("tarifs_vacation"):
		doc.tarifs_vacation = doc.tarifs_vacation or DE_LA_FACULTE
		niveaux = {r.level for r in doc.get("field_of_study_level") or [] if r.level}
		_controler(doc, "taux_vacation", "prestations_vacation", niveaux)


def valider_reglages(doc, method=None):
	if doc.meta.has_field("prestations_vacation"):
		_controler(doc, None, "prestations_vacation")


PRESTATIONS_DEFAUT = [
	{"libelle": "Surveillance d'examen", "source": "Surveillance d'examen", "unite": "surveillance"},
	{"libelle": "Jury de soutenance", "source": "Jury de soutenance", "unite": "soutenance"},
	{"libelle": "Encadrement de stage ou de mémoire", "source": "Encadrement de stage", "unite": "étudiant encadré"},
	{"libelle": "Correction de copies", "source": "Saisie manuelle", "unite": "copie"},
]


def creer_prestations_defaut():
	"""Prestations de base créées si absentes (installation, migration), chacune avec sa ligne dans la
	configuration générale (montant à fixer, 0 par défaut)."""
	if not frappe.db.table_exists("Prestation Vacation"):
		return
	for p in PRESTATIONS_DEFAUT:
		if not frappe.db.exists("Prestation Vacation", p["libelle"]):
			frappe.get_doc({"doctype": "Prestation Vacation", "actif": 1, **p}).insert(ignore_permissions=True)
	if not frappe.get_meta("Udshed Setting").has_field("prestations_vacation"):
		return
	s = frappe.get_single("Udshed Setting")
	presentes = {r.prestation for r in s.get("prestations_vacation") or []}
	manquantes = [p["libelle"] for p in PRESTATIONS_DEFAUT if p["libelle"] not in presentes]
	if manquantes:
		for libelle in manquantes:
			s.append("prestations_vacation", {"prestation": libelle, "montant": 0})
		s.flags.ignore_mandatory = True
		s.save(ignore_permissions=True)
