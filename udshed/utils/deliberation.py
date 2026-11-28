"""Délibération du jury de fin d'année (DocType « Deliberation Jury »).

Le jury ne modifie JAMAIS une note. Il ajuste la VALIDATION :
  - points de jury : bonus au plus égal à `points_jury_max` (sur 20) ajouté
	à la moyenne d'une unité pour atteindre le seuil ;
  - seuil abaissé : unité validée à partir de `seuil_abaisse` (sur 20) ;
  - décision individuelle motivée : validation d'une unité (ou d'une matière
	hors unité) ou admission au niveau supérieur pour un étudiant ;
  - passage conditionnel : `pourcentage_credits_min` / `dette_max_credits`
	remplacent 50 % / 30 crédits dans la règle de passage standard.

Barème de délibération (tableau « regles », entièrement paramétrable) :
  chaque cas porte une condition sur le nombre d'UE non validées AVANT
  délibération — dans la classe et au niveau précédent (dettes), avec un total
  maximal — les UE délibérées (classe, niveau précédent ou toutes) et le seuil
  (%) à partir duquel elles sont validées. Le premier cas qui correspond à
  l'étudiant s'applique. Les UE « non bloquantes » ne comptent ni dans les cas
  ni dans la décision de passage (elles restent à reprendre).
  Le barème d'une délibération s'applique aux étudiants de SA classe, y compris
  sur leurs UE du niveau précédent (dettes reprises cette année).

Seule une délibération « Appliquée » produit des effets ; « Simuler » montre
l'effet d'un brouillon (même non enregistré) sans rien écrire. Les ajustements
sont recalculés à chaque calcul d'unité (ils survivent donc à une nouvelle
saisie de notes) et chaque unité validée par le jury en garde la trace.
"""

import re

import frappe

from udshed.utils.etablissement import nom_etudiant
from frappe import _
from frappe.utils import flt, now_datetime

DOCTYPE = "Deliberation Jury"
VALIDATION_UNITE = "Validation d'unité"
ADMISSION = "Admission au niveau supérieur"


def _niveau_id(filiere, niveau):
	if not niveau:
		return None
	if frappe.db.exists("Field of study Level", niveau):
		return niveau
	return frappe.db.get_value("Field of study Level", {"parent": filiere, "level": niveau}, "name")


PORTEE_CLASSE, PORTEE_GROUPE = "Une classe", "Groupe de classes"


def est_groupe(delib):
	return (delib.get("portee") or PORTEE_CLASSE) == PORTEE_GROUPE


def filieres_du_groupe(delib):
	"""Filières d'une délibération de groupe : la liste choisie, sinon toutes (de la faculté si précisée)."""
	choisies = [r.filiere for r in delib.get("filieres_groupe") or [] if r.filiere]
	if choisies:
		return choisies
	filtres = {"faculte": delib.faculte} if delib.get("faculte") else {}
	return frappe.get_all("Field of study", filters=filtres, pluck="name", order_by="name asc")


def classes_de(delib):
	"""Classes (filière, niveau) couvertes par la délibération : une classe, ou toutes les classes du
	niveau choisi (« Licence 1 »…) dans les filières du groupe."""
	if not est_groupe(delib):
		return [(delib.filiere, delib.niveau)] if delib.get("filiere") and delib.get("niveau") else []
	if not delib.get("niveau_libelle"):
		return []
	filieres = filieres_du_groupe(delib)
	return [(r.parent, r.name) for r in frappe.get_all(
		"Field of study Level", filters={"parenttype": "Field of study", "level": delib.niveau_libelle,
										 "parent": ["in", filieres or ["∅"]]},
		fields=["parent", "name"], order_by="parent asc")]


def couvre(delib, filiere, niveau_id):
	if not est_groupe(delib):
		return (delib.get("filiere"), delib.get("niveau")) == (filiere, niveau_id)
	if frappe.db.get_value("Field of study Level", niveau_id, "level") != delib.get("niveau_libelle"):
		return False
	return filiere in filieres_du_groupe(delib)


def deliberation_appliquee(academic_year, filiere, niveau):
	"""Délibération appliquée d'une classe (filière + niveau, nom ou libellé), sinon None.
	Une délibération propre à la classe l'emporte sur une délibération de groupe (ex. toutes les L1)."""
	niveau_id = _niveau_id(filiere, niveau)
	if not (academic_year and filiere and niveau_id):
		return None
	force = getattr(frappe.local, "udshed_delib_force", None)
	if force and force.academic_year == academic_year and couvre(force, filiere, niveau_id):
		return force  # simulation d'un brouillon
	cle = ("udshed_delib", academic_year, filiere, niveau_id)
	cache = getattr(frappe.local, "udshed_delib_cache", None)
	if cache is None:
		cache = frappe.local.udshed_delib_cache = {}
	if cle not in cache:
		nom = frappe.db.get_value(DOCTYPE, {"academic_year": academic_year, "filiere": filiere,
											"niveau": niveau_id, "statut": "Appliquée"}, "name")
		if not nom:
			label = frappe.db.get_value("Field of study Level", niveau_id, "level")
			for g in frappe.get_all(DOCTYPE, filters={"academic_year": academic_year, "statut": "Appliquée",
													  "portee": PORTEE_GROUPE, "niveau_libelle": label},
									pluck="name", order_by="creation asc"):
				if couvre(frappe.get_doc(DOCTYPE, g), filiere, niveau_id):
					nom = g
					break
		cache[cle] = frappe.get_doc(DOCTYPE, nom) if nom else None
	return cache[cle]


def vider_cache():
	frappe.local.udshed_delib_cache = {}
	frappe.local.udshed_bareme_cache = {}


# ---------------------------------------------------------------------- #
#  Barème : cas conditionnels
# ---------------------------------------------------------------------- #
CIBLE_CLASSE, CIBLE_PRECEDENT, CIBLE_TOUTES = "UE de la classe", "UE du niveau précédent", "Toutes les UE non validées"
_RE_NOMBRE = re.compile(r"^\s*(\*|\d+\s*\+|\d+\s*-\s*\d+|\d+)\s*$")


def plage(texte):
	"""« 1 » → (1, 1) ; « 1-2 » → (1, 2) ; « 2+ » → (2, ∞) ; « * » ou vide → (0, ∞)."""
	t = (texte or "*").strip()
	if not _RE_NOMBRE.match(t):
		raise ValueError(texte)
	if t == "*":
		return 0, None
	if t.endswith("+"):
		return int(t[:-1]), None
	if "-" in t:
		a, b = (int(x) for x in t.split("-"))
		return min(a, b), max(a, b)
	return int(t), int(t)


def _dans(n, texte):
	bas, haut = plage(texte)
	return n >= bas and (haut is None or n <= haut)


def _sans_jury():
	return bool(getattr(frappe.local, "udshed_delib_brut", False))


class brut:
	"""Calcul « avant délibération » : aucun ajustement du jury n'est appliqué."""

	def __enter__(self):
		self.avant = _sans_jury()
		frappe.local.udshed_delib_brut = True

	def __exit__(self, *exc):
		frappe.local.udshed_delib_brut = self.avant


def niveau_etudiant(student, academic_year, filiere):
	"""Classe (Field of study Level) de l'étudiant pour l'année : réinscription, sinon inscription initiale."""
	label = frappe.db.get_value("Academic Reregistration", {"student": student, "academic_year": academic_year},
								"niveau", order_by="creation desc")
	if not label:
		matricule = frappe.db.get_value("Student", student, "matricule") or student
		label = frappe.db.get_value("Inscription Academique", {"matricule": matricule, "annee_academique": academic_year},
									"classe")
	return _niveau_id(filiere, label) if label else None


def niveau_precedent_id(filiere, niveau_id):
	from udshed.utils.niveaux import niveau_precedent

	label = frappe.db.get_value("Field of study Level", niveau_id, "level")
	prec = niveau_precedent(filiere, label) if label else None
	return _niveau_id(filiere, prec) if prec else None


def codes_non_bloquants(delib):
	if not delib:
		return set()
	codes = set()
	for r in delib.get("ue_non_bloquantes") or []:
		code = frappe.db.get_value("Teaching Unit Value", r.unite, "code") if r.unite else None
		if code:
			codes.add(code.strip().upper())
	return codes


def _code_unite(u):
	if u.get("unite"):
		return (frappe.db.get_value("Teaching Unit Value", u["unite"], "code") or "").strip().upper()
	return ""


def _note_unite(student, u, academic_year, filiere, niveau_id):
	"""Moyenne (%) d'une unité, avant délibération."""
	from udshed.api.resultat_ue import calculer_ue_etudiant

	if u.get("unite"):
		r = calculer_ue_etudiant(student, u["unite"], academic_year, u["semestre"], filiere, niveau_id)
		return r.get("note_ue_pct") if r else None
	tu = u["matieres"][0]["teaching_unit"]
	r = frappe.db.get_value("Resultat Academique", {"student": student, "teaching_unit": tu, "academic_year": academic_year},
							["note_pct", "note_finale"], as_dict=True, order_by="modified desc")
	if not r:
		return None
	return flt(r.note_pct) if r.note_pct else (flt(r.note_finale) * 5 if r.note_finale is not None else None)


def situation_bareme(delib, student, filiere=None, niveau=None):
	"""Application du barème à un étudiant d'une classe couverte par la délibération (sans rien écrire).
	`filiere` / `niveau` : sa classe (par défaut celle d'une délibération de classe).

	Returns:
		dict: ue_classe, ue_precedent (UE non validées avant délibération, hors non bloquantes),
		      cas (libellé ou None), seuil, repechees {clé d'unité: note %}, non_retenues [intitulés]
	"""
	filiere = filiere or delib.get("filiere")
	niveau = niveau or delib.get("niveau")
	cache = getattr(frappe.local, "udshed_bareme_cache", None)
	if cache is None:
		cache = frappe.local.udshed_bareme_cache = {}
	cle = (delib.name or "brouillon", id(delib), student, filiere, niveau)
	if cle in cache:
		return cache[cle]
	from udshed.utils.acquis import bilan_niveau

	res = {"ue_classe": [], "ue_precedent": [], "cas": None, "seuil": None, "repechees": {}, "non_retenues": []}
	regles = [r for r in (delib.get("regles") or []) if r.get("actif", 1)]
	if regles and filiere and niveau:
		non_bloq = codes_non_bloquants(delib)
		prec = niveau_precedent_id(filiere, niveau)
		with brut():
			def manquantes(niveau_id):
				if not niveau_id:
					return []
				b = bilan_niveau(student, filiere, niveau_id, delib.academic_year)
				return [{**u, "niveau": niveau_id} for u in b["unites"]
						if not u["valide"] and not u.get("optionnelle") and _code_unite(u) not in non_bloq]

			res["ue_classe"] = manquantes(niveau)
			res["ue_precedent"] = manquantes(prec)
			n_c, n_p = len(res["ue_classe"]), len(res["ue_precedent"])
			for r in regles:
				if not (_dans(n_c, r.ue_classe) and _dans(n_p, r.ue_precedent)):
					continue
				if r.ue_total_max and n_c + n_p > int(r.ue_total_max):
					continue
				cibles = (res["ue_classe"] if r.ue_concernees == CIBLE_CLASSE else
						  res["ue_precedent"] if r.ue_concernees == CIBLE_PRECEDENT else
						  res["ue_classe"] + res["ue_precedent"])
				notes = {u["cle"]: _note_unite(student, u, delib.academic_year, filiere, u["niveau"]) for u in cibles}
				ok = {k: n for k, n in notes.items() if n is not None and flt(n) >= flt(r.seuil_pct)}
				if r.toutes_requises and len(ok) < len(cibles):
					ok = {}
				res.update(cas=r.libelle, seuil=flt(r.seuil_pct), repechees=ok,
						   non_retenues=[u["intitule"] for u in cibles if u["cle"] not in ok])
				break
	cache[cle] = res
	return res


def _par_bareme(student, academic_year, filiere, unite, matiere, niveau_unite=None):
	"""Validation par le barème de la délibération de la CLASSE DE L'ÉTUDIANT (dettes comprises) ;
	à défaut d'inscription connue pour l'année, celle de la classe de l'unité."""
	niveau = niveau_etudiant(student, academic_year, filiere) or _niveau_id(filiere, niveau_unite)
	delib = deliberation_appliquee(academic_year, filiere, niveau) if niveau else None
	if not delib or not delib.get("regles"):
		return None
	s = situation_bareme(delib, student, filiere, niveau)
	cle = unite or (f"TU:{matiere}" if matiere else None)
	if cle and cle in s["repechees"]:
		return delib, _("Barème du jury — {0} (validée à partir de {1} %)").format(s["cas"], flt(s["seuil"]))
	return None


def ajuster_validation(student, note_pct, seuil_pct, academic_year, filiere, niveau, unite=None, matiere=None):
	"""Validation d'une unité (ou d'une matière hors unité) après délibération.

	Args:
		note_pct: moyenne en % (None si incalculable) ; seuil_pct: seuil normal en %.
	Returns:
		dict: valide (bool), par_jury (bool), points (sur 20), motif, deliberation
	"""
	brut_ok = note_pct is not None and flt(note_pct) >= flt(seuil_pct)
	res = {"valide": brut_ok, "par_jury": False, "points": 0.0, "motif": "", "deliberation": None}
	if brut_ok or _sans_jury():
		return res
	delib = deliberation_appliquee(academic_year, filiere, niveau)

	for d in (delib.decisions if delib else None) or []:
		if d.student == student and d.type_decision == VALIDATION_UNITE and (
			(unite and d.unite == unite) or (matiere and d.matiere == matiere)
		):
			res.update(valide=True, par_jury=True, motif=_("Décision du jury : {0}").format(d.motif),
					   deliberation=delib.name)
			return res

	bareme = _par_bareme(student, academic_year, filiere, unite, matiere, niveau)
	if bareme:
		res.update(valide=True, par_jury=True, motif=bareme[1], deliberation=bareme[0].name)
		return res

	if not delib:
		return res
	res["deliberation"] = delib.name
	if note_pct is None:
		return res
	note_20 = flt(note_pct) / 5
	if delib.seuil_abaisse and note_20 >= flt(delib.seuil_abaisse):
		res.update(valide=True, par_jury=True,
				   motif=_("Validée par le jury (seuil abaissé à {0}/20)").format(flt(delib.seuil_abaisse)))
		return res
	if delib.points_jury_max:
		manque = round(flt(seuil_pct) / 5 - note_20, 2)
		if 0 < manque <= flt(delib.points_jury_max):
			res.update(valide=True, par_jury=True, points=manque,
					   motif=_("Validée par le jury (+{0} point(s) de jury)").format(manque))
	return res


def credits_non_bloquants(student, filiere, niveau, academic_year, delib):
	"""Crédits des UE non validées d'un niveau que la délibération déclare non bloquantes."""
	from udshed.utils.acquis import bilan_niveau

	codes = codes_non_bloquants(delib)
	if not codes or _sans_jury():
		return 0
	b = bilan_niveau(student, filiere, niveau, academic_year)
	return sum(flt(u["credits"]) for u in b["unites"]
			   if not u["valide"] and not u.get("optionnelle") and _code_unite(u) in codes)


def regle_de_passage(student, filiere, niveau_precedent, academic_year):
	"""Règle de passage pour un étudiant : (pourcentage minimum, dette maximale,
	admission individuelle motivée ou None)."""
	pct, dette, admission = 50, 30, None
	delib = None if _sans_jury() else deliberation_appliquee(academic_year, filiere, niveau_precedent)
	if delib:
		if delib.pourcentage_credits_min:
			pct = flt(delib.pourcentage_credits_min)
		if delib.dette_max_credits:
			dette = int(delib.dette_max_credits)
		for d in delib.decisions or []:
			if d.student == student and d.type_decision == ADMISSION:
				admission = d.motif
	return pct, dette, admission


# ---------------------------------------------------------------------- #
#  Simulation et application (une classe ou un groupe de classes)
# ---------------------------------------------------------------------- #
def _etudiants_classe(delib, filiere=None, niveau=None):
	"""Étudiants d'une classe pour l'année : réinscriptions validées et inscriptions initiales."""
	filiere = filiere or delib.get("filiere")
	niveau = niveau or delib.get("niveau")
	label = frappe.db.get_value("Field of study Level", niveau, "level")
	etudiants = set(frappe.get_all(
		"Academic Reregistration",
		filters={"academic_year": delib.academic_year, "filiere": filiere, "niveau": label, "statut": "Validée"},
		pluck="student",
	))
	matricules = frappe.get_all("Inscription Academique", filters={"annee_academique": delib.academic_year,
																   "filiere": filiere, "classe": label,
																   "matricule": ["is", "set"]}, pluck="matricule")
	if matricules:
		etudiants |= set(frappe.get_all("Student", filters={"matricule": ["in", matricules]}, pluck="name"))
	return sorted(etudiants)


def _unites_classe(delib, filiere=None, niveau=None, avec_precedent=False):
	"""Unités d'une classe (et, si demandé, du niveau précédent : dettes reprises cette année)."""
	from udshed.utils.acquis import unites_du_niveau

	filiere = filiere or delib.get("filiere")
	niveau = niveau or delib.get("niveau")
	niveaux = [niveau]
	if avec_precedent:
		prec = niveau_precedent_id(filiere, niveau)
		if prec:
			niveaux.append(prec)
	res = []
	for niv in niveaux:
		res += [{**u, "niveau": niv} for u in unites_du_niveau(filiere, niv, delib.academic_year) if u["unite"]]
	return res


def _cibles_precedent(delib):
	return any(r.get("actif", 1) and r.ue_concernees in (CIBLE_PRECEDENT, CIBLE_TOUTES) for r in delib.get("regles") or [])


def _intitules(unites):
	return [u.get("intitule") or u.get("cle") for u in unites]


def _libelle_classe(filiere, niveau):
	nom = frappe.db.get_value("Field of study", filiere, "name_of_field") or filiere
	return "{0} — {1}".format(nom, frappe.db.get_value("Field of study Level", niveau, "level") or niveau)


def simuler(delib):
	"""Effet de la délibération (même un brouillon non enregistré) sur toutes ses classes, sans rien
	écrire : pour chaque étudiant, UE non validées avant délibération, cas du barème retenu, UE
	validées par le jury et décision de passage avant / après."""
	from udshed.api.reregistration import _admission_decision
	from udshed.api.resultat_ue import calculer_ue_etudiant
	from udshed.utils.niveaux import prochain_niveau

	classes = classes_de(delib)
	if not classes:
		frappe.throw(_("Aucune classe n'est couverte par cette délibération : vérifiez la classe ou le groupe."))
	vider_cache()
	frappe.local.udshed_delib_force = delib  # la simulation applique le brouillon
	lignes = []
	stats = {"classes": len(classes), "etudiants": 0, "admis_avant": 0, "admis_apres": 0, "unites_jury": 0,
			 "etudiants_repeches": 0}
	suivants = set()
	try:
		for filiere, niveau in classes:
			label = frappe.db.get_value("Field of study Level", niveau, "level")
			cible = prochain_niveau(filiere, label)
			if cible:
				suivants.add(cible)
			unites = _unites_classe(delib, filiere, niveau, avec_precedent=_cibles_precedent(delib))
			libelles = {u["niveau"]: frappe.db.get_value("Field of study Level", u["niveau"], "level") for u in unites}
			nom_classe = _libelle_classe(filiere, niveau)

			def passage(student):
				return _admission_decision(student, filiere, label, cible, delib.academic_year) if cible else {}

			for student in _etudiants_classe(delib, filiere, niveau):
				with brut():
					avant = passage(student)
				situation = situation_bareme(delib, student, filiere, niveau) if delib.get("regles") else {}
				repechees = []
				for u in unites:
					r = calculer_ue_etudiant(student, u["unite"], delib.academic_year, u["semestre"], filiere, u["niveau"])
					if r and r.get("valide_par_jury"):
						repechees.append({"unite": u["unite"], "intitule": u["intitule"], "niveau": libelles.get(u["niveau"]),
										  "note_20": r.get("note_ue_20"), "motif": r.get("motif_jury")})
				apres = passage(student)
				stats["etudiants"] += 1
				stats["admis_avant"] += avant.get("decision") == "Admis"
				stats["admis_apres"] += apres.get("decision") == "Admis"
				stats["unites_jury"] += len(repechees)
				stats["etudiants_repeches"] += bool(repechees)
				lignes.append({
					"student": student,
					"nom": nom_etudiant(student),
					"classe": nom_classe,
					"ue_classe": _intitules(situation.get("ue_classe") or []),
					"ue_precedent": _intitules(situation.get("ue_precedent") or []),
					"cas": situation.get("cas"),
					"non_retenues": situation.get("non_retenues") or [],
					"unites_repechees": repechees,
					"decision_avant": avant.get("decision"),
					"decision": apres.get("decision"),
					"motif": apres.get("motif"),
					"credits": "{0}/{1}".format(apres.get("credits_validated", 0), apres.get("total_credits", 0))
					if apres else "",
				})
	finally:
		frappe.local.udshed_delib_force = None
		vider_cache()
	return {"etudiants": lignes, "niveau_suivant": ", ".join(sorted(suivants)), "stats": stats,
			"classes": [_libelle_classe(f, n) for f, n in classes]}


def conflits(delib):
	"""Autres délibérations appliquées couvrant déjà une classe de celle-ci (même portée)."""
	res = set()
	vider_cache()
	for filiere, niveau in classes_de(delib):
		autre = deliberation_appliquee(delib.academic_year, filiere, niveau)
		if autre and autre.name != delib.name and est_groupe(autre) == est_groupe(delib):
			res.add(autre.name)
	vider_cache()
	return sorted(res)


def appliquer(delib):
	"""Applique la délibération : statut « Appliquée », unités recalculées et
	progression des étudiants de toutes ses classes recalculée."""
	from udshed.api.progression import calculer_progression
	from udshed.api.resultat_ue import calculer_resultat_ue

	if not classes_de(delib):
		frappe.throw(_("Aucune classe n'est couverte par cette délibération."))
	autres = conflits(delib)
	if autres:
		frappe.throw(_("Une délibération est déjà appliquée pour une partie de ces classes ({0}) : annulez-la d'abord.")
					 .format(", ".join(autres)))
	delib.db_set({"statut": "Appliquée", "appliquee_le": now_datetime(), "appliquee_par": frappe.session.user})
	vider_cache()
	return _recalculer_classe(delib, calculer_resultat_ue, calculer_progression)


def annuler(delib):
	from udshed.api.progression import calculer_progression
	from udshed.api.resultat_ue import calculer_resultat_ue

	delib.db_set({"statut": "Brouillon", "appliquee_le": None, "appliquee_par": None})
	vider_cache()
	return _recalculer_classe(delib, calculer_resultat_ue, calculer_progression)


def _recalculer_classe(delib, calculer_resultat_ue, calculer_progression):
	n_etudiants = par_jury = 0
	classes = classes_de(delib)
	for filiere, niveau in classes:
		# Les UE du niveau précédent sont recalculées aussi : le barème peut valider des dettes.
		unites = _unites_classe(delib, filiere, niveau, avec_precedent=True)
		for student in _etudiants_classe(delib, filiere, niveau):
			n_etudiants += 1
			for u in unites:
				doc = calculer_resultat_ue(student, u["unite"], delib.academic_year, u["semestre"], filiere, u["niveau"])
				if doc and doc.get("valide_par_jury"):
					par_jury += 1
			calculer_progression(student, delib.academic_year)
	bilan = _("{0} classe(s), {1} étudiant(s), {2} unité(s) validée(s) par le jury.").format(
		len(classes), n_etudiants, par_jury)
	delib.db_set("bilan", bilan)
	return {"classes": len(classes), "etudiants": n_etudiants, "unites_jury": par_jury, "bilan": bilan}
