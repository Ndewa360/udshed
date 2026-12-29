# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Barèmes des vacations : taux horaires et frais spécifiques selon la faculté, la filière, le niveau.

Taux horaire d'une séance (la règle la plus précise l'emporte) :
  1. taux négocié de la convention de l'enseignant (case « Taux négocié ») ;
  2. barème de la filière : niveau précis, puis cycle, puis toute la filière ;
  3. barème de la faculté : cycle, puis toute la faculté ;
  4. barème général (document « Barème Vacation » de portée Générale) : cycle, puis tous ;
  5. tableau « taux horaire par grade » des réglages (barème général historique).
À chaque niveau, une règle de l'année l'emporte sur une règle sans année. Dans un barème, la ligne
du grade et du type de séance l'emporte sur « tous les grades » et sur « Tous » les types.
Une ligne « Tous » (et le tableau des réglages) est multipliée par le coefficient du type (réglages) ;
une ligne CM, TD ou TP est appliquée telle quelle.

La classe d'une séance est celle du cours sur lequel elle est planifiée (cours porteur) : pour un
tronc commun, c'est donc la filière du cours porteur qui fixe le taux.

Frais spécifiques (prestations : surveillance, correction, jury, encadrement…) : montant du barème
de la filière (niveau, cycle), de la faculté, du barème général, sinon montant général de la prestation.
"""

import frappe
from frappe import _
from frappe.utils import flt

TYPES = ("CM", "TD", "TP")


def coefficients():
	s = frappe.get_cached_doc("Udshed Setting")
	return {"CM": flt(s.get("coef_vacation_cm")) or 1.0, "TD": flt(s.get("coef_vacation_td")) or 1.0,
			"TP": flt(s.get("coef_vacation_tp")) or 1.0}


class Bareme:
	"""Barèmes actifs d'une année, chargés une fois."""

	def __init__(self, academic_year):
		self.academic_year = academic_year
		self.coef = coefficients()
		self.regles = []
		if frappe.db.table_exists("Bareme Vacation"):
			for b in frappe.get_all("Bareme Vacation", filters={"actif": 1},
									fields=["name", "libelle", "portee", "academic_year", "faculte", "filiere", "niveau",
											"cycle"]):
				if b.academic_year and b.academic_year != academic_year:
					continue
				b.taux = frappe.get_all("Bareme Vacation Taux", filters={"parent": b.name, "parenttype": "Bareme Vacation"},
										fields=["grade", "type_seance", "prix_heure"])
				b.prestations = {p.prestation: flt(p.montant) for p in frappe.get_all(
					"Bareme Vacation Prestation", filters={"parent": b.name, "parenttype": "Bareme Vacation"},
					fields=["prestation", "montant"])}
				self.regles.append(b)
		self.historique = {}
		s = frappe.get_cached_doc("Udshed Setting")
		for ligne in s.get("configuration_des_paiements_par_grade") or []:
			if ligne.grade and ligne.grade not in self.historique:
				self.historique[ligne.grade] = flt(ligne.prix_heure)
		self.montants_prestations = {}
		if frappe.db.table_exists("Prestation Vacation"):
			self.montants_prestations = {p.name: flt(p.montant_defaut) for p in frappe.get_all(
				"Prestation Vacation", fields=["name", "montant_defaut"])}
		self._cache = {}

	# -- portées, de la plus précise à la plus générale ---------------------------
	def _candidates(self, faculte, filiere, niveau, cycle):
		def rang(b):
			# (précision de la portée, précision du critère, règle de l'année)
			if b.portee == "Filière":
				if b.filiere != filiere:
					return None
				if b.niveau:
					return (0, 0) if b.niveau == niveau else None
				if b.cycle:
					return (0, 1) if b.cycle == cycle else None
				return (0, 2)
			if b.portee == "Faculté":
				if not faculte or b.faculte != faculte:
					return None
				if b.cycle:
					return (1, 0) if b.cycle == cycle else None
				return (1, 1)
			if b.cycle:
				return (2, 0) if b.cycle == cycle else None
			return (2, 1)

		res = []
		for b in self.regles:
			r = rang(b)
			if r is not None:
				res.append((r + (0 if b.academic_year else 1,), b))
		res.sort(key=lambda x: x[0])
		return [b for _r, b in res]

	def taux(self, grade, type_code, classe=None):
		"""(taux effectif, libellé de la règle) ; (0, None) si aucune règle ne couvre ce grade.

		`classe` : dict avec faculte, filiere, niveau, cycle (None = barème général seul)."""
		classe = classe or {}
		cle = (grade, type_code, classe.get("filiere"), classe.get("niveau"), classe.get("faculte"), classe.get("cycle"))
		if cle in self._cache:
			return self._cache[cle]
		resultat = (0.0, None)
		for b in self._candidates(classe.get("faculte"), classe.get("filiere"), classe.get("niveau"), classe.get("cycle")):
			meilleure = None
			for ligne in b.taux:
				if ligne.grade and ligne.grade != grade:
					continue
				if ligne.type_seance not in ("Tous", type_code):
					continue
				precision = (0 if ligne.grade else 1, 0 if ligne.type_seance == type_code else 1)
				if meilleure is None or precision < meilleure[0]:
					meilleure = (precision, ligne)
			if meilleure:
				ligne = meilleure[1]
				coef = 1.0 if ligne.type_seance in TYPES else self.coef.get(type_code, 1.0)
				resultat = (flt(ligne.prix_heure) * coef, b.libelle or b.name)
				break
		else:
			if grade in self.historique:
				resultat = (self.historique[grade] * self.coef.get(type_code, 1.0), _("Barème général (réglages)"))
		self._cache[cle] = resultat
		return resultat

	def prestation(self, prestation, classe=None):
		"""(montant par unité, libellé de la règle) d'une prestation pour une classe (ou en général)."""
		classe = classe or {}
		for b in self._candidates(classe.get("faculte"), classe.get("filiere"), classe.get("niveau"), classe.get("cycle")):
			if prestation in b.prestations:
				return b.prestations[prestation], b.libelle or b.name
		return self.montants_prestations.get(prestation, 0.0), _("Montant général de la prestation")


def classe_de(filiere, niveau=None):
	"""Dict classe (faculte, filiere, niveau, cycle) pour résoudre un barème hors moteur Insight."""
	if not filiere:
		return {}
	cycle = frappe.db.get_value("Field of study Level", niveau, "cycle") if niveau else None
	return {"filiere": filiere, "niveau": niveau, "cycle": cycle,
			"faculte": frappe.db.get_value("Field of study", filiere, "faculte")}


def libelle(doc):
	"""Libellé lisible d'un barème : « Filière INF — Licence 1 · 2026-2027 »."""
	if doc.portee == "Filière":
		nom = frappe.db.get_value("Field of study", doc.filiere, "name_of_field") or doc.filiere or ""
		base = _("Filière {0}").format(nom) + (f" — {doc.niveau_libelle}" if doc.niveau_libelle else "")
	elif doc.portee == "Faculté":
		base = _("Faculté {0}").format(frappe.db.get_value("Faculty", doc.faculte, "faculty_name") or doc.faculte or "")
	else:
		base = _("Barème général")
	if doc.cycle:
		base += f" ({doc.cycle})"
	return base + (f" · {doc.academic_year}" if doc.academic_year else "")


def valider(doc):
	if doc.portee != "Faculté":
		doc.faculte = None
	if doc.portee != "Filière":
		doc.filiere = None
		doc.niveau = None
	doc.niveau_libelle = ""
	if doc.niveau:
		ligne = frappe.db.get_value("Field of study Level", doc.niveau, ["parent", "level", "cycle"], as_dict=True)
		if not ligne or ligne.parent != doc.filiere:
			frappe.throw(_("Ce niveau n'appartient pas à la filière choisie."))
		doc.niveau_libelle = ligne.level or ""
	vus = set()
	for ligne in doc.taux or []:
		cle = (ligne.grade or "", ligne.type_seance or "Tous")
		if cle in vus:
			frappe.throw(_("Ligne en double : {0} — {1}.").format(ligne.grade or _("tous les grades"), ligne.type_seance))
		vus.add(cle)
		if flt(ligne.prix_heure) < 0:
			frappe.throw(_("Un taux horaire ne peut pas être négatif."))
	vus = set()
	for p in doc.prestations or []:
		if p.prestation in vus:
			frappe.throw(_("La prestation « {0} » figure deux fois.").format(p.prestation))
		vus.add(p.prestation)
	doc.libelle = libelle(doc)
	if doc.actif:
		filtres = {"portee": doc.portee, "actif": 1, "name": ["!=", doc.name or ""],
				   "academic_year": doc.academic_year or ["is", "not set"], "faculte": doc.faculte or ["is", "not set"],
				   "filiere": doc.filiere or ["is", "not set"], "niveau": doc.niveau or ["is", "not set"],
				   "cycle": doc.cycle or ["is", "not set"]}
		autre = frappe.db.get_value("Bareme Vacation", filtres, "name")
		if autre:
			frappe.throw(_("Un barème actif existe déjà pour cette portée : {0}.").format(autre))


@frappe.whitelist()
def niveaux(filiere):
	"""Niveaux (classes) d'une filière pour le formulaire du barème."""
	return frappe.get_all("Field of study Level", filters={"parent": filiere, "parenttype": "Field of study"},
						  fields=["name", "level", "cycle"], order_by="idx asc")


PRESTATIONS_DEFAUT = [
	{"libelle": "Surveillance d'examen", "source": "Surveillance d'examen", "unite": "surveillance"},
	{"libelle": "Jury de soutenance", "source": "Jury de soutenance", "unite": "soutenance"},
	{"libelle": "Encadrement de stage ou de mémoire", "source": "Encadrement de stage", "unite": "étudiant encadré"},
	{"libelle": "Correction de copies", "source": "Saisie manuelle", "unite": "copie"},
]


def creer_prestations_defaut():
	"""Prestations de base (montant à fixer), créées si absentes (installation, migration)."""
	if not frappe.db.table_exists("Prestation Vacation"):
		return
	for p in PRESTATIONS_DEFAUT:
		if not frappe.db.exists("Prestation Vacation", p["libelle"]):
			frappe.get_doc({"doctype": "Prestation Vacation", "actif": 1, "montant_defaut": 0, **p}).insert(
				ignore_permissions=True)
