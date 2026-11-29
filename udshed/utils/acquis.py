"""Acquis LMD d'un étudiant : unités validées, crédits, dettes, équivalences.

Règles (validées avec l'établissement) :
  - La validation se fait par UNITÉ (Teaching Unit Value) : moyenne des
	matières pondérée par les crédits ≥ seuil du cycle → l'unité est acquise
	avec toutes ses matières (compensation entre matières de l'unité).
	Une matière qui n'appartient à aucune unité forme une unité à elle seule.
  - Une unité non validée est une dette : l'étudiant reprend TOUTE l'unité.
  - Les acquis se cumulent d'une année à l'autre : une matière déjà acquise
	(dans une unité validée) l'est aussi dans la grille d'une autre année via
	son équivalent — même cours (Course) dans la même filière, ou équivalence
	déclarée (DocType « Equivalence UE ») quand la grille change.
  - Le jury (udshed/utils/deliberation.py) peut valider une unité.
"""

import frappe
from frappe.utils import flt

from udshed.utils.deliberation import ajuster_validation


# ---------------------------------------------------------------------- #
#  Grille : unités d'un niveau
# ---------------------------------------------------------------------- #
def _niveau_id(filiere, niveau):
	if not niveau:
		return None
	if frappe.db.exists("Field of study Level", niveau):
		return niveau
	return frappe.db.get_value("Field of study Level", {"parent": filiere, "level": niveau}, "name")


def unites_du_niveau(filiere, niveau, academic_year):
	"""Unités de la classe pour l'année, chacune avec ses matières et crédits."""
	from udshed.api.reregistration import _credit_from_grid, _teaching_units_niveau_year

	niveau_id = _niveau_id(filiere, niveau)
	if not niveau_id:
		return []
	unites = {}
	for tu in _teaching_units_niveau_year(filiere, niveau_id, academic_year):
		info = frappe.db.get_value("Teaching Unit", tu, ["unite_de_valeur", "semestre", "intitule_cours", "course",
														 "optionnelle"], as_dict=True) or frappe._dict()
		cle = info.unite_de_valeur or f"TU:{tu}"
		u = unites.setdefault(cle, {
			"cle": cle, "unite": info.unite_de_valeur, "semestre": info.semestre or "",
			"intitule": (frappe.db.get_value("Teaching Unit Value", info.unite_de_valeur, "intitule")
						 if info.unite_de_valeur else info.intitule_cours) or tu,
			"matieres": [], "credits": 0.0,
			# UE optionnelle (ou matière optionnelle hors UE) : pas exigée pour valider le niveau.
			"optionnelle": bool(frappe.db.get_value("Teaching Unit Value", info.unite_de_valeur, "optionnelle")
								if info.unite_de_valeur else info.optionnelle),
		})
		credits = flt(_credit_from_grid(filiere, niveau_id, tu))
		u["matieres"].append({"teaching_unit": tu, "credits": credits, "semestre": info.semestre or "",
							  "intitule": info.intitule_cours or tu, "course": info.course})
		u["credits"] += credits
		if not u["semestre"]:
			u["semestre"] = info.semestre or ""
	return list(unites.values())


# ---------------------------------------------------------------------- #
#  Équivalences entre grilles
# ---------------------------------------------------------------------- #
def _filieres_de(tu):
	return set(frappe.get_all("Course Field of study level item", filters={"parent": tu}, pluck="filiere"))


def equivalents(tu):
	"""Matières équivalentes à `tu` (toutes années) : même cours dans une filière
	commune, plus les équivalences déclarées dans les deux sens."""
	if not tu:
		return set()
	res = set()
	course = frappe.db.get_value("Teaching Unit", tu, "course")
	filieres = _filieres_de(tu)
	if course and filieres:
		for autre in frappe.get_all("Teaching Unit", filters={"course": course, "name": ["!=", tu]}, pluck="name"):
			if _filieres_de(autre) & filieres:
				res.add(autre)
	for row in frappe.get_all("Equivalence UE", filters={"ancienne_matiere": tu}, pluck="nouvelle_matiere"):
		res.add(row)
	for row in frappe.get_all("Equivalence UE", filters={"nouvelle_matiere": tu}, pluck="ancienne_matiere"):
		res.add(row)
	return res - {None, ""}


def equivalent_annee(tu, academic_year, filiere, niveau=None):
	"""Matière de l'année `academic_year` équivalente à `tu` (dette reportée sur la
	nouvelle grille), ou None si la grille ne la propose plus."""
	if frappe.db.get_value("Teaching Unit", tu, "academic_year") == academic_year:
		return tu
	declarees = frappe.get_all("Equivalence UE", filters={"ancienne_matiere": tu, "annee_cible": academic_year,
														  "nouvelle_matiere": ["is", "set"]}, pluck="nouvelle_matiere")
	if declarees:
		return declarees[0]
	course = frappe.db.get_value("Teaching Unit", tu, "course")
	if not course:
		return None
	niveau_id = _niveau_id(filiere, niveau) if niveau else None
	candidats = []
	for autre in frappe.get_all("Teaching Unit", filters={"course": course, "academic_year": academic_year}, pluck="name"):
		lignes = frappe.get_all("Course Field of study level item", filters={"parent": autre, "filiere": filiere},
								pluck="niveau")
		if lignes:
			candidats.append((0 if niveau_id in lignes else 1, autre))
	return sorted(candidats)[0][1] if candidats else None


# ---------------------------------------------------------------------- #
#  Équivalences entre UE (une UE remplacée par une autre d'une année à l'autre)
# ---------------------------------------------------------------------- #
def _code_ue(ue):
	return (frappe.db.get_value("Teaching Unit Value", ue, "code") or "").strip().upper() if ue else ""


def _ue_dans_filiere(ue, filiere, niveau_id=None):
	"""Vrai si l'UE a au moins une matière dans la filière (et le niveau, si précisé)."""
	tus = frappe.get_all("Teaching Unit", filters={"unite_de_valeur": ue}, pluck="name")
	if not tus:
		return False
	filtres = {"parent": ["in", tus], "parenttype": "Teaching Unit", "filiere": filiere}
	if niveau_id:
		filtres["niveau"] = niveau_id
	return bool(frappe.get_all("Course Field of study level item", filters=filtres, limit=1))


def ue_equivalente(ue, academic_year, filiere, niveau=None, _vus=None):
	"""UE de l'année `academic_year` qui reprend l'UE `ue` (dette reportée sur la nouvelle grille), ou None.

	Ordre : l'UE elle-même (même année) ; UE de remplacement déclarée (Equivalence UE, type UE), en suivant
	les remplacements successifs d'année en année ; à défaut, UE de même code dans la filière."""
	if not ue:
		return None
	if frappe.db.get_value("Teaching Unit Value", ue, "academic_year") == academic_year:
		return ue
	_vus = (_vus or set()) | {ue}
	niveau_id = _niveau_id(filiere, niveau) if niveau else None
	for remplacante in frappe.get_all("Equivalence UE", filters={"ancienne_ue": ue, "filiere": filiere},
									  pluck="nouvelle_ue", order_by="annee_cible asc"):
		if remplacante in _vus:
			continue
		trouvee = ue_equivalente(remplacante, academic_year, filiere, niveau, _vus)
		if trouvee:
			return trouvee
	code = _code_ue(ue)
	if code:
		candidats = []
		for autre in frappe.get_all("Teaching Unit Value", filters={"code": code, "academic_year": academic_year},
									pluck="name"):
			if _ue_dans_filiere(autre, filiere):
				candidats.append((0 if niveau_id and _ue_dans_filiere(autre, filiere, niveau_id) else 1, autre))
		if candidats:
			return sorted(candidats)[0][1]
	return None


def ues_equivalentes(ue):
	"""Toutes les UE équivalentes à `ue` (toutes années) : remplacements déclarés dans les deux sens,
	de proche en proche, et UE de même code."""
	if not ue:
		return set()
	res, a_voir = set(), [ue]
	while a_voir:
		u = a_voir.pop()
		if u in res:
			continue
		res.add(u)
		a_voir += frappe.get_all("Equivalence UE", filters={"ancienne_ue": u}, pluck="nouvelle_ue")
		a_voir += frappe.get_all("Equivalence UE", filters={"nouvelle_ue": u}, pluck="ancienne_ue")
		code = _code_ue(u)
		if code:
			a_voir += frappe.get_all("Teaching Unit Value", filters={"code": code}, pluck="name")
	return {u for u in res if u}


def ue_acquise_par_equivalence(student, ue):
	"""Vrai si l'étudiant a validé (résultat enregistré) une UE équivalente à `ue`, quelle que soit l'année."""
	autres = ues_equivalentes(ue) - {ue}
	if not autres:
		return False
	return bool(frappe.db.exists("Resultat UE", {"student": student, "teaching_unit_value": ["in", list(autres)],
												 "statut": "Validé"}))


# ---------------------------------------------------------------------- #
#  Validation d'une unité
# ---------------------------------------------------------------------- #
def _seuil(student):
	from udshed.grade_calculation import get_seuil_validation, get_student_cycle

	return get_seuil_validation(get_student_cycle(student))


def _matiere_seule(student, tu, academic_year, filiere, niveau_id):
	"""Matière hors unité : son résultat académique, ajusté par le jury."""
	r = frappe.db.get_value("Resultat Academique", {"student": student, "teaching_unit": tu,
													"academic_year": academic_year},
							["note_finale", "note_pct", "statut"], as_dict=True, order_by="modified desc")
	if not r:
		return {"valide": False, "par_jury": False, "note_20": None}
	note_pct = r.note_pct if r.note_pct else (flt(r.note_finale) * 5 if r.note_finale is not None else None)
	if r.statut == "Validé":
		return {"valide": True, "par_jury": False, "note_20": flt(r.note_finale)}
	adj = ajuster_validation(student, note_pct, _seuil(student), academic_year, filiere, niveau_id, matiere=tu)
	return {"valide": adj["valide"], "par_jury": adj["par_jury"], "note_20": flt(r.note_finale)}


def matieres_acquises(student, sauf_annee=None):
	"""Matières acquises par l'étudiant dans les unités validées (résultats
	enregistrés), toutes années sauf `sauf_annee`."""
	acquises = set()
	filtres = {"student": student, "statut": "Validé"}
	for r in frappe.get_all("Resultat UE", filters=filtres, fields=["teaching_unit_value", "academic_year", "name"]):
		if sauf_annee and r.academic_year == sauf_annee:
			continue
		acquises.update(frappe.get_all("Resultat UE Matiere", filters={"parent": r.name}, pluck="teaching_unit"))
	for r in frappe.get_all("Resultat Academique", filters=filtres, fields=["teaching_unit", "academic_year"]):
		if sauf_annee and r.academic_year == sauf_annee:
			continue
		if r.teaching_unit and not frappe.db.get_value("Teaching Unit", r.teaching_unit, "unite_de_valeur"):
			acquises.add(r.teaching_unit)
	return acquises


def est_acquise(tu, acquises):
	return tu in acquises or bool(equivalents(tu) & acquises)


def statut_unite(student, unite, academic_year, filiere, niveau, acquises=None):
	"""(validée, source) d'une unité pour un étudiant : « note », « jury »,
	« acquis » (antérieur, via équivalences) ou « » si non validée."""
	from udshed.api.resultat_ue import calculer_ue_etudiant

	niveau_id = _niveau_id(filiere, niveau)
	if unite["unite"]:
		r = calculer_ue_etudiant(student, unite["unite"], academic_year, unite["semestre"], filiere, niveau_id)
		if r and r["statut"] == "Validé":
			return True, "jury" if r.get("valide_par_jury") else "note"
	else:
		m = _matiere_seule(student, unite["matieres"][0]["teaching_unit"], academic_year, filiere, niveau_id)
		if m["valide"]:
			return True, "jury" if m["par_jury"] else "note"
	if acquises is None:
		acquises = matieres_acquises(student, sauf_annee=academic_year)
	if unite["matieres"] and all(est_acquise(m["teaching_unit"], acquises) for m in unite["matieres"]):
		return True, "acquis"
	# UE remplacée d'une année à l'autre : valider l'UE de remplacement solde l'ancienne (et inversement).
	if unite["unite"] and ue_acquise_par_equivalence(student, unite["unite"]):
		return True, "equivalence"
	return False, ""


def bilan_niveau(student, filiere, niveau, academic_year):
	"""Crédits et dettes d'un étudiant pour la grille d'un niveau et d'une année.

	Niveau reconnu au titre des acquis antérieurs (udshed/utils/acquis_anterieurs.py) : en entier, toutes
	ses unités sont validées (source « acquis_anterieur ») ; en partie, seules les UE reconnues le sont."""
	from udshed.utils.acquis_anterieurs import credits_reconnus, reconnaissance_niveau, ue_reconnue

	acquises = matieres_acquises(student, sauf_annee=academic_year)
	rec = reconnaissance_niveau(student, filiere, niveau)
	grille = unites_du_niveau(filiere, niveau, academic_year)
	if rec and rec.entiere and not grille:
		# Niveau reconnu sans grille saisie pour l'année : ses crédits reconnus (60 par défaut).
		c = credits_reconnus(student, filiere, niveau)
		return {"total": c, "valides": c, "dette": 0.0, "unites": [], "dettes": [], "tu_valides": [],
				"acquis_anterieur": True}
	total = valides = 0.0
	unites, dettes, tu_valides = [], [], []
	for u in grille:
		if rec and ue_reconnue(rec, u["unite"]):
			ok, source = True, "acquis_anterieur"
		else:
			ok, source = statut_unite(student, u, academic_year, filiere, niveau, acquises)
		if u.get("optionnelle") and not ok:
			# UE optionnelle non validée : ni exigée (hors total), ni dette.
			unites.append({**u, "valide": False, "source": "optionnelle"})
			continue
		total += u["credits"]
		if ok:
			valides += u["credits"]
			tu_valides.extend(m["teaching_unit"] for m in u["matieres"])
		else:
			for m in u["matieres"]:
				note = frappe.db.get_value("Resultat Academique", {"student": student, "teaching_unit": m["teaching_unit"],
																   "academic_year": academic_year}, "note_finale")
				dettes.append({**m, "unite": u["unite"], "unite_intitule": u["intitule"], "note": note or 0})
		unites.append({**u, "valide": ok, "source": source})
	return {"total": total, "valides": valides, "dette": total - valides, "unites": unites,
			"dettes": dettes, "tu_valides": tu_valides, "acquis_anterieur": bool(rec)}
