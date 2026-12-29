# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""UE liées et matières liées entre les grilles de classes différentes.

Règle (validée avec l'établissement) : un code est partagé par plusieurs classes, mais CHAQUE CLASSE GARDE SON
INTITULÉ.
- Même code ET même intitulé (casse, accents et espaces ignorés) : un seul enregistrement commun (tronc commun).
- Même code, intitulé différent : un enregistrement par classe, et une LIAISON :
    * UE (Teaching Unit Value) : même groupe « groupe_ue_commune » ;
    * matières (Teaching Unit) : « cours liés » (groupe_cours_commun) — même enseignement : planifier l'une occupe
      toutes les classes, l'enseignant gère les notes de toutes.
- Deux UE liées impliquent une BIJECTION entre leurs matières : chaque matière de l'une est liée à exactement une
  matière de l'autre. La correspondance est proposée (même code, sinon même intitulé, sinon ordre de la grille) et
  se corrige à la main (« Matières liées » dans la grille). Aucun intitulé n'est jamais renommé.
- Une matière commune appartient à une seule UE : une classe qui a sa propre UE a donc ses propres matières (liées).
"""

import re
import unicodedata

import frappe
from frappe import _

CHAMP_UE = "groupe_ue_commune"
CHAMP_COURS = "groupe_cours_commun"
SANS_UE = "UNKNOW"


def norm(texte):
	"""Intitulé comparable : sans accents, casse ni ponctuation superflue."""
	texte = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode().lower()
	return " ".join(re.sub(r"[^a-z0-9]+", " ", texte).split())


def _nouveau_groupe(prefixe):
	return f"{prefixe}-{frappe.generate_hash(length=10).upper()}"


def _actif():
	return frappe.db.has_column("Teaching Unit Value", CHAMP_UE) and frappe.db.has_column("Teaching Unit", CHAMP_COURS)


# ---------------------------------------------------------------------- #
#  Classes d'une UE, UE d'une classe
# ---------------------------------------------------------------------- #
def classes_ue(ue):
	if not ue:
		return set()
	return {(r.filiere, str(r.niveau)) for r in frappe.db.sql("""
		select l.filiere, l.niveau from `tabCourse Field of study level item` l
		inner join `tabTeaching Unit` tu on tu.name = l.parent and l.parenttype = 'Teaching Unit'
		where tu.unite_de_valeur = %s""", ue, as_dict=True)}


def ues_du_code(code, annee):
	return frappe.get_all("Teaching Unit Value", filters={"code": code, "academic_year": annee},
						  fields=["name", "code", "intitule", "semestre", CHAMP_UE] if _actif() else
						  ["name", "code", "intitule", "semestre"], order_by="creation asc")


def ue_de_la_classe(code, annee, filiere, niveau):
	"""UE de ce code utilisée par la classe (une classe n'a qu'une UE par code), ou None."""
	for u in ues_du_code(code, annee):
		if (filiere, str(niveau)) in classes_ue(u.name):
			return u.name
	return None


def cours_de_la_classe(code, annee, filiere, niveau):
	"""Matière de ce code dans la grille de la classe, ou None."""
	for tu in frappe.get_all("Teaching Unit", filters={"course": code, "academic_year": annee}, pluck="name",
							 order_by="creation asc"):
		if frappe.db.exists("Course Field of study level item", {"parent": tu, "parenttype": "Teaching Unit",
																 "filiere": filiere, "niveau": niveau}):
			return tu
	return None


def autres_cours_du_code(code, annee, filiere, niveau):
	return [tu for tu in frappe.get_all("Teaching Unit", filters={"course": code, "academic_year": annee},
									  fields=["name", "intitule_cours", "unite_de_valeur", "semestre"],
									  order_by="creation asc")
			if not frappe.db.exists("Course Field of study level item", {"parent": tu.name, "parenttype": "Teaching Unit",
																		  "filiere": filiere, "niveau": niveau})]


# ---------------------------------------------------------------------- #
#  Résolution (sans écriture) : utilisée par la prévisualisation ET par l'import
# ---------------------------------------------------------------------- #
def resoudre_ue(code, intitule, annee, filiere, niveau):
	"""Sort de l'UE `code` / `intitule` pour la classe.

	statut : « nouvelle » (créée) ; « existante » (UE de la classe, à elle seule : son intitulé suit le fichier) ;
	« partagee » (UE commune de même intitulé) ; « liee » (UE distincte de même code créée pour la classe, liée) ;
	« separee » (la classe quitte une UE commune d'un autre intitulé : UE propre, liée) ; « conservee » (séparation
	impossible : des données de la classe en dépendent ; l'UE commune et son intitulé sont gardés).
	"""
	classe = (filiere, str(niveau))
	propre = ue_de_la_classe(code, annee, filiere, niveau)
	res = {"ue": propre, "liee_a": [], "bloquants": []}
	if propre:
		u = frappe.db.get_value("Teaching Unit Value", propre, ["intitule"], as_dict=True)
		autres = classes_ue(propre) - {classe}
		if not autres or code == SANS_UE:
			return {**res, "statut": "existante"}
		if not intitule or norm(u.intitule) == norm(intitule):
			return {**res, "statut": "partagee", "liee_a": sorted(autres)}
		bloquants = _cours_communs_bloques(propre, filiere, niveau)
		if bloquants:
			return {**res, "statut": "conservee", "bloquants": bloquants, "liee_a": sorted(autres)}
		return {**res, "statut": "separee", "liee_a": sorted(autres)}
	existantes = ues_du_code(code, annee)
	meme = next((u for u in existantes if norm(u.intitule) == norm(intitule)), None)
	if meme:
		return {**res, "ue": meme.name, "statut": "partagee", "liee_a": sorted(classes_ue(meme.name))}
	if existantes:
		return {**res, "statut": "liee", "lier_avec": existantes[0].name,
				"liee_a": sorted(set().union(*(classes_ue(u.name) for u in existantes)))}
	return {**res, "statut": "nouvelle"}


def _cours_communs_bloques(ue, filiere, niveau):
	"""Matières communes de l'UE qui ne peuvent pas être séparées pour la classe (données existantes)."""
	from udshed.utils import grille

	bloques = []
	for tu in frappe.get_all("Teaching Unit", filters={"unite_de_valeur": ue}, pluck="name"):
		classes = grille.classes_du_cours(tu)
		if (filiere, str(niveau)) in classes and len(classes) > 1:
			deps = grille.dependances_cours_classe(tu, filiere, niveau)
			if deps:
				bloques.append(_("{0} ({1})").format(frappe.db.get_value("Teaching Unit", tu, "intitule_cours") or tu,
													 grille.decrire_dependances(deps)))
	return bloques


def resoudre_cours(code, intitule, annee, filiere, niveau, ue_statut, ue_cible):
	"""Sort de la matière `code` / `intitule` pour la classe, dans l'UE résolue (`ue_cible` : nom ou None).

	statut : « nouveau » ; « mis_a_jour » (matière de la classe) ; « ajout_classe » (matière commune de même intitulé
	et de même UE : rattachée) ; « lie » (matière distincte créée pour la classe, liée à celle de même code) ;
	« separe » (la classe quitte une matière commune : matière propre, liée) ; « conserve » (séparation impossible).
	"""
	from udshed.utils import grille

	classe = (filiere, str(niveau))
	propre = cours_de_la_classe(code, annee, filiere, niveau)
	ue_propre = ue_statut in ("nouvelle", "liee", "separee", "existante")
	if propre:
		tu = frappe.db.get_value("Teaching Unit", propre, ["intitule_cours", "unite_de_valeur"], as_dict=True)
		autres = grille.classes_du_cours(propre) - {classe}
		if not autres:
			return {"statut": "mis_a_jour", "teaching_unit": propre}
		meme_ue = (not ue_propre) and (ue_cible == tu.unite_de_valeur)
		if norm(tu.intitule_cours) == norm(intitule) and (meme_ue or ue_statut in ("partagee", "conservee")):
			return {"statut": "mis_a_jour", "teaching_unit": propre, "partage": sorted(autres)}
		deps = grille.dependances_cours_classe(propre, filiere, niveau)
		if deps:
			return {"statut": "conserve", "teaching_unit": propre, "partage": sorted(autres),
					"bloquants": grille.decrire_dependances(deps)}
		return {"statut": "separe", "teaching_unit": propre, "partage": sorted(autres)}
	autres_tu = autres_cours_du_code(code, annee, filiere, niveau)
	if not ue_propre:
		meme = next((t for t in autres_tu if norm(t.intitule_cours) == norm(intitule) and t.unite_de_valeur == ue_cible),
					None)
		if meme:
			return {"statut": "ajout_classe", "teaching_unit": meme.name}
	if autres_tu:
		return {"statut": "lie", "teaching_unit": None, "lier_avec": autres_tu[0].name}
	return {"statut": "nouveau", "teaching_unit": None}


# ---------------------------------------------------------------------- #
#  Écritures : UE liée, séparation d'une classe
# ---------------------------------------------------------------------- #
def creer_ue_liee(code, intitule, annee, semestre, lier_avec):
	doc = frappe.get_doc({"doctype": "Teaching Unit Value", "code": code, "intitule": intitule, "semestre": semestre,
						  "academic_year": annee}).insert(ignore_permissions=True)
	lier_ues([lier_avec, doc.name], appairer=False)
	return doc.name


def lier_ues(ues, appairer=True):
	"""Place les UE dans un même groupe (fusionne les groupes) ; les matières sont appairées (bijection)."""
	ues = [u for u in dict.fromkeys(ues) if u]
	if len(ues) < 2:
		return None
	groupes = {frappe.db.get_value("Teaching Unit Value", u, CHAMP_UE) for u in ues} - {None, ""}
	groupe = sorted(groupes)[0] if groupes else _nouveau_groupe("GUE")
	membres = set(ues)
	if groupes:
		membres |= set(frappe.get_all("Teaching Unit Value", filters={CHAMP_UE: ["in", list(groupes)]}, pluck="name"))
	for u in membres:
		frappe.db.set_value("Teaching Unit Value", u, CHAMP_UE, groupe, update_modified=False)
	if appairer:
		appairer_groupe(groupe)
	return groupe


def delier_ue(ue):
	groupe = frappe.db.get_value("Teaching Unit Value", ue, CHAMP_UE)
	if not groupe:
		return
	frappe.db.set_value("Teaching Unit Value", ue, CHAMP_UE, None, update_modified=False)
	restantes = frappe.get_all("Teaching Unit Value", filters={CHAMP_UE: groupe}, pluck="name")
	if len(restantes) == 1:
		frappe.db.set_value("Teaching Unit Value", restantes[0], CHAMP_UE, None, update_modified=False)
	# Les matières de l'UE ne sont plus liées à celles des UE restantes.
	for tu in matieres_ue(ue):
		_retirer_du_groupe(tu)


def separer_cours(teaching_unit, filiere, niveau, ue=None, valeurs=None):
	"""La classe quitte la matière commune : une matière propre (même code, ses valeurs) est créée, liée à
	l'ancienne. Retourne le nom de la nouvelle matière."""
	from udshed.utils import grille

	src = frappe.get_doc("Teaching Unit", teaching_unit)
	ligne = next((r for r in src.course_levels if r.filiere == filiere and str(r.niveau) == str(niveau)), None)
	if not ligne:
		frappe.throw(_("Cette matière n'appartient pas à la classe."))
	deps = grille.dependances_cours_classe(teaching_unit, filiere, niveau)
	if deps:
		frappe.throw(_("« {0} » ne peut pas être séparée pour cette classe : {1}.").format(
			src.intitule_cours or src.name, grille.decrire_dependances(deps)), title=_("Données existantes"))
	valeurs = valeurs or {}
	nouveau = frappe.get_doc({
		"doctype": "Teaching Unit", "course": src.course, "academic_year": src.academic_year,
		"intitule_cours": valeurs.get("intitule_cours") or src.intitule_cours,
		"unite_de_valeur": ue or src.unite_de_valeur, "semestre": valeurs.get("semestre") or src.semestre,
		"credits": int(round(frappe.utils.flt(ligne.course_poid))), "type_ue": src.type_ue, "mode": src.mode,
		**{c: valeurs.get(c, src.get(c)) for c in grille.CHAMPS_HEURES},
		"table_enseignant": valeurs.get("table_enseignant") or [
			{"enseignant": t.enseignant, "type_de_cours": t.type_de_cours} for t in src.table_enseignant],
		"course_levels": [{"filiere": filiere, "niveau": niveau, "course_poid": ligne.course_poid}],
	}).insert(ignore_permissions=True)
	src.set("course_levels", [r for r in src.course_levels if r is not ligne])
	src.save(ignore_permissions=True)
	lier_cours([teaching_unit, nouveau.name])
	return nouveau.name


def separer_ue(ue, filiere, niveau, intitule):
	"""La classe quitte l'UE commune : une UE propre (même code, son intitulé) est créée et liée ; ses matières y
	passent (les matières communes sont séparées pour la classe et liées aux anciennes)."""
	from udshed.utils import grille

	src = frappe.get_doc("Teaching Unit Value", ue)
	bloques = _cours_communs_bloques(ue, filiere, niveau)
	if bloques:
		frappe.throw(_("L'UE {0} ne peut pas être séparée pour cette classe : {1}.").format(src.code, "; ".join(bloques)),
					 title=_("Données existantes"))
	nouvelle = creer_ue_liee(src.code, intitule, src.academic_year, src.semestre, ue)
	for tu in frappe.get_all("Teaching Unit", filters={"unite_de_valeur": ue}, pluck="name"):
		classes = grille.classes_du_cours(tu)
		if (filiere, str(niveau)) not in classes:
			continue
		if len(classes) == 1:
			frappe.db.set_value("Teaching Unit", tu, "unite_de_valeur", nouvelle)
		else:
			separer_cours(tu, filiere, niveau, ue=nouvelle)
	appairer_groupe(frappe.db.get_value("Teaching Unit Value", nouvelle, CHAMP_UE))
	return nouvelle


# ---------------------------------------------------------------------- #
#  Matières liées (groupe_cours_commun)
# ---------------------------------------------------------------------- #
def lier_cours(teaching_units):
	tus = [t for t in dict.fromkeys(teaching_units) if t]
	if len(tus) < 2:
		return None
	groupes = {frappe.db.get_value("Teaching Unit", t, CHAMP_COURS) for t in tus} - {None, ""}
	groupe = sorted(groupes)[0] if groupes else _nouveau_groupe("GCC")
	membres = set(tus)
	if groupes:
		membres |= set(frappe.get_all("Teaching Unit", filters={CHAMP_COURS: ["in", list(groupes)]}, pluck="name"))
	for t in membres:
		frappe.db.set_value("Teaching Unit", t, CHAMP_COURS, groupe, update_modified=False)
	harmoniser_enseignants(groupe, tus[0])
	return groupe


# ---------------------------------------------------------------------- #
#  Règles des matières liées : semestres, enseignants communs
# ---------------------------------------------------------------------- #
def niveaux_des_classes(classes):
	"""Libellés de niveau (« Licence 1 »…) d'un ensemble de classes (filière, niveau)."""
	from udshed.utils import grille

	return {grille.libelle_niveau(n) or str(n) for _f, n in classes}


def controler_semestres(teaching_units):
	"""Des matières liées peuvent être de semestres différents, à condition d'être toutes du même niveau
	(ex. Licence 1 au semestre 1 dans une filière, au semestre 2 dans une autre)."""
	from udshed.utils import grille

	semestres = {frappe.db.get_value("Teaching Unit", t, "semestre") for t in teaching_units} - {None, ""}
	if len(semestres) <= 1:
		return
	niveaux = niveaux_des_classes(set().union(*(grille.classes_du_cours(t) for t in teaching_units)))
	if len(niveaux) > 1:
		frappe.throw(_("Des matières de semestres différents ne peuvent être liées que si elles sont du même niveau "
					   "(ici : {0}).").format(", ".join(sorted(niveaux))), title=_("Niveaux différents"))


def _cles_enseignants(doc):
	return [(r.enseignant, r.type_de_cours) for r in doc.get("table_enseignant") or [] if r.enseignant]


def _imposer_enseignants(teaching_unit, cles):
	doc = frappe.get_doc("Teaching Unit", teaching_unit)
	if sorted(_cles_enseignants(doc)) == sorted(cles):
		return False
	doc.set("table_enseignant", [{"enseignant": e, "type_de_cours": t} for e, t in cles])
	doc.flags.synchro_enseignants = True
	doc.save(ignore_permissions=True)
	return True


def harmoniser_enseignants(groupe, reference=None):
	"""À la liaison, toutes les matières du groupe reçoivent les mêmes enseignants : la réunion de ceux de chacune
	(ceux de `reference` d'abord), pour ne retirer personne. Ils se corrigent ensuite sur n'importe laquelle."""
	if not groupe:
		return []
	membres = frappe.get_all("Teaching Unit", filters={CHAMP_COURS: groupe}, pluck="name", order_by="creation asc")
	if reference in membres:
		membres.remove(reference)
		membres.insert(0, reference)
	union = []
	for m in membres:
		for c in _cles_enseignants(frappe.get_doc("Teaching Unit", m)):
			if c not in union:
				union.append(c)
	return [m for m in membres if _imposer_enseignants(m, union)]


def propager_enseignants(doc, method=None):
	"""Hook on_update de Teaching Unit : les enseignants d'une matière liée valent pour toutes les matières de son
	groupe ; toute modification sur l'une est répercutée sur les autres."""
	if doc.flags.synchro_enseignants or not doc.get(CHAMP_COURS):
		return
	avant = doc.get_doc_before_save()
	cles = _cles_enseignants(doc)
	if not avant or sorted(_cles_enseignants(avant)) == sorted(cles):
		return
	for m in frappe.get_all("Teaching Unit", filters={CHAMP_COURS: doc.get(CHAMP_COURS), "name": ["!=", doc.name]},
							pluck="name"):
		_imposer_enseignants(m, cles)


def cours_lies(teaching_unit):
	"""Autres matières du groupe de la matière : [{teaching_unit, code, intitule, classes}]."""
	from udshed.utils import grille

	groupe = frappe.db.get_value("Teaching Unit", teaching_unit, CHAMP_COURS) if _actif() else None
	if not groupe:
		return []
	return [{"teaching_unit": m.name, "code": m.course, "intitule": m.intitule_cours,
			 "classes": [_libelle(f, n) for f, n in sorted(grille.classes_du_cours(m.name))]}
			for m in frappe.get_all("Teaching Unit", filters={CHAMP_COURS: groupe, "name": ["!=", teaching_unit]},
									fields=["name", "course", "intitule_cours"], order_by="creation asc")]


def _retirer_du_groupe(teaching_unit):
	groupe = frappe.db.get_value("Teaching Unit", teaching_unit, CHAMP_COURS)
	if not groupe:
		return
	frappe.db.set_value("Teaching Unit", teaching_unit, CHAMP_COURS, None, update_modified=False)
	restants = frappe.get_all("Teaching Unit", filters={CHAMP_COURS: groupe}, pluck="name")
	if len(restants) == 1:
		frappe.db.set_value("Teaching Unit", restants[0], CHAMP_COURS, None, update_modified=False)


def matieres_ue(ue):
	return frappe.get_all("Teaching Unit", filters={"unite_de_valeur": ue}, pluck="name", order_by="creation asc")


def ues_du_groupe(groupe):
	if not groupe:
		return []
	return frappe.get_all("Teaching Unit Value", filters={CHAMP_UE: groupe}, pluck="name", order_by="creation asc")


# ---------------------------------------------------------------------- #
#  Bijection entre les matières d'UE liées
# ---------------------------------------------------------------------- #
def _infos(tu):
	return frappe.db.get_value("Teaching Unit", tu, ["name", "course", "intitule_cours", CHAMP_COURS], as_dict=True)


def proposer_paires(groupe):
	"""[{ue: matière}] : une ligne par matière ; la correspondance existante est gardée, puis même code, même
	intitulé, enfin l'ordre (alphabétique des intitulés). Les matières sans correspondant forment une ligne seule."""
	ues = ues_du_groupe(groupe)
	if len(ues) < 2:
		return []
	par_ue = {u: [_infos(t) for t in matieres_ue(u)] for u in ues}
	ref, autres = ues[0], ues[1:]
	lignes = [{ref: m.name} for m in sorted(par_ue[ref], key=lambda m: norm(m.intitule_cours))]
	infos = {m.name: m for ms in par_ue.values() for m in ms}
	for ue in autres:
		libres = list(sorted(par_ue[ue], key=lambda m: norm(m.intitule_cours)))
		for critere in ("lien", "code", "intitule"):
			for ligne in lignes:
				if ue in ligne or not libres:
					continue
				r = infos[ligne[ref]] if ref in ligne else infos[next(iter(ligne.values()))]
				trouve = None
				for m in libres:
					if (critere == "lien" and m.get(CHAMP_COURS) and m.get(CHAMP_COURS) == r.get(CHAMP_COURS)) or \
							(critere == "code" and m.course == r.course) or \
							(critere == "intitule" and norm(m.intitule_cours) == norm(r.intitule_cours)):
						trouve = m
						break
				if trouve:
					ligne[ue] = trouve.name
					libres.remove(trouve)
		for ligne in lignes:  # ordre de la grille pour le reste
			if ue not in ligne and libres:
				ligne[ue] = libres.pop(0).name
		lignes.extend({ue: m.name} for m in libres)
	return lignes


def appliquer_paires(groupe, lignes):
	"""Applique une bijection : chaque ligne = matières liées entre elles (une par UE du groupe)."""
	ues = ues_du_groupe(groupe)
	if len(ues) < 2:
		frappe.throw(_("Ces UE ne sont plus liées."))
	toutes = {t for u in ues for t in matieres_ue(u)}
	vues = set()
	for ligne in lignes:
		for ue, tu in ligne.items():
			if ue not in ues:
				frappe.throw(_("UE inconnue dans la correspondance : {0}").format(ue))
			if tu not in toutes or frappe.db.get_value("Teaching Unit", tu, "unite_de_valeur") != ue:
				frappe.throw(_("La matière {0} n'appartient pas à l'UE {1}.").format(tu, ue))
			if tu in vues:
				frappe.throw(_("La matière « {0} » est liée deux fois.").format(_infos(tu).intitule_cours))
			vues.add(tu)
	# Liens externes (cours liés à des matières d'autres UE / classes, hors de ce groupe) conservés.
	externes = {}
	for tu in toutes:
		g = frappe.db.get_value("Teaching Unit", tu, CHAMP_COURS)
		if g:
			externes[tu] = [m for m in frappe.get_all("Teaching Unit", filters={CHAMP_COURS: g}, pluck="name")
							if m not in toutes]
		frappe.db.set_value("Teaching Unit", tu, CHAMP_COURS, None, update_modified=False)
	for ligne in lignes:
		membres = list(ligne.values())
		for tu in list(membres):
			membres += externes.get(tu, [])
		if len(set(membres)) >= 2:
			lier_cours(membres)
	return etat_groupe(groupe)


def appairer_groupe(groupe):
	"""Correspondance proposée appliquée d'office (import, séparation) ; corrigeable ensuite à la main."""
	if not groupe or len(ues_du_groupe(groupe)) < 2:
		return None
	return appliquer_paires(groupe, proposer_paires(groupe))


def etat_groupe(groupe):
	"""Pour l'écran : UE liées (classes, intitulés) et correspondance actuelle des matières ; complète si bijection."""
	from udshed.utils import grille

	ues = ues_du_groupe(groupe)
	desc = []
	for u in ues:
		d = frappe.db.get_value("Teaching Unit Value", u, ["name", "code", "intitule"], as_dict=True)
		desc.append({**d, "classes": [_libelle(f, n) for f, n in sorted(classes_ue(u))],
					 "matieres": [{"teaching_unit": m.name, "code": m.course, "intitule": m.intitule_cours}
								  for m in (_infos(t) for t in matieres_ue(u))]})
	lignes = []
	vus = set()
	for u in ues:
		for t in matieres_ue(u):
			if t in vus:
				continue
			groupe_c = frappe.db.get_value("Teaching Unit", t, CHAMP_COURS)
			ligne = {u: t}
			if groupe_c:
				for m in frappe.get_all("Teaching Unit", filters={CHAMP_COURS: groupe_c}, fields=["name", "unite_de_valeur"]):
					if m.unite_de_valeur in ues and m.unite_de_valeur not in ligne:
						ligne[m.unite_de_valeur] = m.name
			vus.update(ligne.values())
			lignes.append(ligne)
	nombres = {len(d["matieres"]) for d in desc}
	complete = len(nombres) == 1 and all(len(l) == len(ues) for l in lignes)
	return {"groupe": groupe, "ues": desc, "lignes": lignes, "complete": complete}


def _libelle(filiere, niveau):
	from udshed.utils import grille

	nom = frappe.db.get_value("Field of study", filiere, "name_of_field") or filiere
	return f"{nom} — {grille.libelle_niveau(niveau)}"
