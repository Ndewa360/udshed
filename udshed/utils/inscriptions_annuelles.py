# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Étudiants et inscriptions annuelles.

- L'ÉTUDIANT (Student) est permanent : matricule, identité, compte.
- Chaque année académique, il est inscrit dans UNE classe par une inscription annuelle (« Réinscription »,
  DocType Academic Reregistration) : la 1re année par l'inscription (candidature, saisie, import), les années
  suivantes par la réinscription (portail de l'étudiant, scolarité, import annuel).
- La fiche étudiant reflète toujours sa dernière inscription annuelle (filière, niveau, cycle).

Adoption : l'import annuel de la liste des inscrits réinscrit d'office un étudiant déjà connu dans la classe
du fichier ; une inscription de la même année dans une autre classe est remplacée (l'étudiant est désinscrit
de l'ancienne classe, l'historique est gardé). Les informations liées à l'année précédente qui manquent
(classe, résultats) sont signalées « À compléter ».
"""

import frappe
from frappe import _
from frappe.utils import cint, now_datetime
from udshed.modules import si_module

ROLES_GESTION = {"System Manager", "Registration Manager", "Agent de scolarité"}
INSCRIPTION, REINSCRIPTION, IMPORT, SCOLARITE = ("Inscription", "Réinscription", "Import annuel",
												 "Réinscription par la scolarité")


def _exiger_gestion():
	if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & ROLES_GESTION):
		frappe.throw(_("Réservé à la scolarité."), frappe.PermissionError)


def cycle_de(niveau_label):
	n = (niveau_label or "").upper()
	return "BTS" if "BTS" in n else "Master" if "MASTER" in n else "Licence"


def inscription_de_l_annee(student, annee):
	return frappe.db.get_value("Academic Reregistration", {"student": student, "academic_year": annee},
							   ["name", "filiere", "niveau", "origine_inscription", "a_completer"], as_dict=True)


def ues_de_la_classe(filiere, niveau_label, annee):
	"""UE (Teaching Unit) de la classe pour l'année (même règle que l'inscription automatique)."""
	from udshed.api.inscription import _resolve_niveau_grid

	niveau = _resolve_niveau_grid(filiere, niveau_label)
	if not niveau:
		return []
	return frappe.db.sql("""
		select distinct tu.name, tu.optionnelle from `tabTeaching Unit` tu
		inner join `tabCourse Field of study level item` c on c.parent = tu.name
		where tu.academic_year = %s and c.filiere = %s and c.niveau = %s""", (annee, filiere, niveau), as_dict=True)


def _lignes_cours(ues):
	# Source explicite : matière de la classe (une dette porte « dette » et est verrouillée).
	return [{"teaching_unit": u.name, "inscrire": 1, "est_obligatoire": 0 if cint(u.optionnelle) else 1,
			 "source": "niveau_actuel"} for u in ues]


@si_module("finances")
def _ajuster_frais(student, annee, filiere, niveau_label):
	"""Changement de classe : les échéances non entamées qui ne concernent plus la classe sont retirées, celles
	de la nouvelle classe sont créées (sans doublon). Ce qui est payé n'est jamais touché."""
	from udshed.utils import frais

	for e in frappe.get_all("Echeance Etudiant", filters={"student": student, "academic_year": annee,
														   "frais": ["is", "set"], "montant_paye": 0, "exoneree": 0},
							fields=["name", "frais"]):
		f = frappe.db.get_value("Frais Scolarite", e.frais, ["filiere", "niveau"], as_dict=True) or {}
		hors_classe = (f.get("filiere") and f.get("filiere") != filiere) or (
			f.get("niveau") and (f.get("niveau") or "").strip().lower() != (niveau_label or "").strip().lower())
		if hors_classe and not frappe.db.exists("Paiement Etudiant", {"echeance": e.name}):
			frappe.delete_doc("Echeance Etudiant", e.name, ignore_permissions=True, force=True)
	frais.generer_echeances(student, annee, filiere, niveau_label)


def inscrire_annee(student, annee, filiere, niveau_label, origine, elements_a_completer=None):
	"""Inscrit l'étudiant dans la classe pour l'année. Retourne (nom de l'inscription, action) où action vaut
	« creee », « deplacee » (une inscription de l'année dans une autre classe est remplacée) ou « inchangee »."""
	if not (filiere and niveau_label):
		frappe.throw(_("Filière et niveau sont requis pour inscrire l'étudiant."))
	from udshed.api.inscription import _resolve_niveau_grid

	if not _resolve_niveau_grid(filiere, niveau_label):
		frappe.throw(_("Niveau « {0} » inconnu pour la filière {1}.").format(niveau_label, filiere))
	ues = ues_de_la_classe(filiere, niveau_label, annee)
	a_completer = 1 if elements_a_completer else 0
	texte_manques = "\n".join(elements_a_completer or [])
	existant = inscription_de_l_annee(student, annee)
	if existant:
		doc = frappe.get_doc("Academic Reregistration", existant.name)
		if doc.filiere == filiere and (doc.niveau or "").lower() == niveau_label.lower():
			if elements_a_completer is not None and origine == IMPORT and cint(doc.a_completer) != a_completer:
				doc.db_set({"a_completer": a_completer, "elements_a_completer": texte_manques})
			return doc.name, "inchangee"
		ligne = _("{0} — {1} {2} → {3} {4} ({5})").format(
			frappe.utils.format_datetime(now_datetime(), "dd/MM/yyyy"), doc.filiere, doc.niveau, filiere, niveau_label,
			origine)
		doc.filiere, doc.niveau = filiere, niveau_label
		doc.set("cours_inscrits", _lignes_cours(ues))
		doc.historique_classes = "\n".join(x for x in [doc.historique_classes, ligne] if x)
		doc.origine_inscription = doc.origine_inscription if doc.origine_inscription == INSCRIPTION else origine
		if elements_a_completer is not None:
			doc.a_completer, doc.elements_a_completer = a_completer, texte_manques
		doc.flags.ignore_validate = True  # inscription administrative : hors règles du portail de réinscription
		doc.flags.ignore_mandatory = True
		doc.save(ignore_permissions=True)
		_ajuster_frais(student, annee, filiere, niveau_label)
		action = "deplacee"
	else:
		s = frappe.db.get_value("Student", student, ["nom", "prenom", "email", "birth_date", "birth_place", "phone"],
								as_dict=True) or {}
		doc = frappe.get_doc({
			"doctype": "Academic Reregistration", "student": student, "academic_year": annee, "filiere": filiere,
			"niveau": niveau_label, "semestre": "Les deux", "statut": "Validée", "origine_inscription": origine,
			"reinscription_session": frappe.db.get_value("Session Reinscription",
														 {"statut": "Ouverte", "academic_year": annee}, "name"),
			"nom_prenom": " ".join(x for x in [s.get("nom"), s.get("prenom")] if x), "email": s.get("email"),
			"date_naissance": s.get("birth_date"), "lieu_naissance": s.get("birth_place"), "telephone": s.get("phone"),
			"a_completer": a_completer, "elements_a_completer": texte_manques,
			"cours_inscrits": _lignes_cours(ues),
		})
		doc.flags.ignore_validate = True
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True)  # after_insert : échéances de l'année
		action = "creee"
	synchroniser_etudiant(student)
	return doc.name, action


# ---------------------------------------------------------------------- #
#  Fiche étudiant = dernière inscription annuelle
# ---------------------------------------------------------------------- #
def derniere_classe(student):
	r = frappe.db.sql("""select filiere, niveau from `tabAcademic Reregistration` where student = %s
		order by academic_year desc, creation desc limit 1""", student, as_dict=True)
	if r:
		return r[0].filiere, r[0].niveau
	matricule = frappe.db.get_value("Student", student, "matricule")
	ia = frappe.db.sql("""select filiere, classe from `tabInscription Academique` where matricule = %s
		order by annee_academique desc, creation desc limit 1""", matricule, as_dict=True) if matricule else []
	return (ia[0].filiere, ia[0].classe) if ia else (None, None)


def synchroniser_etudiant(student):
	"""Filière, niveau et cycle de la fiche étudiant = ceux de sa dernière inscription annuelle."""
	if not student or not frappe.db.exists("Student", student):
		return
	filiere, niveau = derniere_classe(student)
	if not (filiere and niveau):
		return
	actuel = frappe.db.get_value("Student", student, ["filiere", "niveau_actuel", "cycle"], as_dict=True)
	valeurs = {"filiere": filiere, "niveau_actuel": niveau, "cycle": cycle_de(niveau)}
	if any(actuel.get(k) != v for k, v in valeurs.items()):
		frappe.db.set_value("Student", student, valeurs, update_modified=False)


def reinscription_modifiee(doc, method=None):
	"""Hooks de l'inscription annuelle : la fiche étudiant suit sa dernière classe."""
	synchroniser_etudiant(doc.student)


# ---------------------------------------------------------------------- #
#  Classe proposée et informations à compléter
# ---------------------------------------------------------------------- #
def proposition(student, annee):
	"""{filiere, niveau, source, motif} : classe proposée pour l'année d'après les résultats de l'année
	précédente (progression), sinon la dernière classe connue."""
	from udshed.api.progression import STATUTS_AUTORISANT_REINSCRIPTION, evaluer_progression, inscription_source
	from udshed.api.progression import progression_pour_annee
	from udshed.api.reregistration import annee_precedente

	p = progression_pour_annee(student, annee)
	if p and p.statut in STATUTS_AUTORISANT_REINSCRIPTION and p.niveau_cible:
		return frappe._dict(filiere=p.filiere_cible, niveau=p.niveau_cible, source="progression", motif=p.statut)
	precedente = annee_precedente(annee)
	src = inscription_source(student, precedente) if precedente else None
	if src:
		valeurs = evaluer_progression(frappe.get_doc("Student", student), src["filiere"], src["niveau"], precedente)
		if valeurs.get("niveau_cible") and valeurs.get("statut") in STATUTS_AUTORISANT_REINSCRIPTION:
			return frappe._dict(filiere=valeurs["filiere_cible"], niveau=valeurs["niveau_cible"], source="progression",
								motif=valeurs.get("statut"))
		return frappe._dict(filiere=src["filiere"], niveau=src["niveau"], source="annee_precedente",
							motif=valeurs.get("motif") or "")
	filiere, niveau = derniere_classe(student)
	if not (filiere and niveau):  # aucune inscription : classe portée par la fiche étudiant
		filiere, niveau = frappe.db.get_value("Student", student, ["filiere", "niveau_actuel"]) or (None, None)
	return frappe._dict(filiere=filiere, niveau=niveau, source="fiche", motif="")


def elements_manquants(student, annee, filiere, niveau_label):
	"""Ce qui manque pour qu'une inscription d'adoption (import, choix de la scolarité) soit complète."""
	from udshed.api.reregistration import annee_precedente

	manques = []
	precedente = annee_precedente(annee)
	if not precedente:
		return manques
	from udshed.api.progression import inscription_source

	if not inscription_source(student, precedente):
		manques.append(_("Classe de l'année {0} inconnue").format(precedente))
		return manques
	if not frappe.db.exists("Resultat Academique", {"student": student, "academic_year": precedente}):
		manques.append(_("Résultats de l'année {0} absents").format(precedente))
	p = proposition(student, annee)
	if p.source == "progression" and (p.filiere != filiere or (p.niveau or "").lower() != (niveau_label or "").lower()):
		manques.append(_("Classe différente de celle des résultats {0} : {1} {2}").format(precedente, p.filiere, p.niveau))
	return manques


# ---------------------------------------------------------------------- #
#  Étudiants actifs (dénominateur « a / b »)
# ---------------------------------------------------------------------- #
def etudiants_inactifs():
	"""Diplômés de leur cycle (diplôme délivré) et exclus définitivement (mesure active)."""
	diplomes = set(frappe.db.sql("""select d.student from `tabDiplome Etudiant` d
		inner join `tabStudent` s on s.name = d.student
		where d.statut = 'Délivré' and d.cycle = s.cycle""", pluck=True))
	exclus = set(frappe.get_all("Mesure Disciplinaire", filters={"type_mesure": "Exclusion définitive", "statut": "Active"},
								pluck="student")) if frappe.db.table_exists("Mesure Disciplinaire") else set()
	return diplomes | exclus


# ---------------------------------------------------------------------- #
#  API de la scolarité
# ---------------------------------------------------------------------- #
@frappe.whitelist()
def proposition_reinscription(student, academic_year):
	_exiger_gestion()
	from udshed.utils import perimetre

	perimetre.exiger_etudiant(student)
	p = proposition(student, academic_year)
	niveaux = frappe.get_all("Field of study Level", filters={"parent": p.filiere, "parenttype": "Field of study"},
							 pluck="level", order_by="idx") if p.filiere else []
	return {**p, "niveaux": niveaux, "inscription": inscription_de_l_annee(student, academic_year)}


@frappe.whitelist()
def niveaux_filiere(filiere):
	return frappe.get_all("Field of study Level", filters={"parent": filiere, "parenttype": "Field of study"},
						  pluck="level", order_by="idx")


@frappe.whitelist(methods=["POST"])
def reinscrire(student, academic_year, filiere=None, niveau=None):
	"""La scolarité réinscrit un étudiant. Classe proposée d'après ses résultats ; une autre classe choisie, ou
	une proposition sans résultats, est marquée « À compléter »."""
	_exiger_gestion()
	from udshed.utils import perimetre

	perimetre.exiger_etudiant(student)
	p = proposition(student, academic_year)
	filiere, niveau = filiere or p.filiere, niveau or p.niveau
	perimetre.exiger_filiere(filiere)
	manques = elements_manquants(student, academic_year, filiere, niveau)
	nom, action = inscrire_annee(student, academic_year, filiere, niveau, SCOLARITE, manques)
	return {"name": nom, "action": action, "a_completer": manques}


@frappe.whitelist(methods=["POST"])
def reinscrire_selection(students, academic_year):
	"""Réinscription en masse : chaque étudiant dans la classe proposée par ses résultats (sinon sa dernière classe,
	marquée « À compléter »). Une erreur n'arrête pas les autres."""
	_exiger_gestion()
	from udshed.utils import perimetre

	students = frappe.parse_json(students) if isinstance(students, str) else students
	bilan = {"reinscrits": 0, "inchanges": 0, "a_completer": 0, "erreurs": []}
	for student in students or []:
		frappe.db.savepoint("reinscription_selection")
		try:
			perimetre.exiger_etudiant(student)
			p = proposition(student, academic_year)
			if not (p.filiere and p.niveau):
				frappe.throw(_("aucune classe connue : réinscrivez-le individuellement en choisissant sa classe"))
			perimetre.exiger_filiere(p.filiere)
			manques = elements_manquants(student, academic_year, p.filiere, p.niveau)
			_nom, action = inscrire_annee(student, academic_year, p.filiere, p.niveau, SCOLARITE, manques)
			bilan["inchanges" if action == "inchangee" else "reinscrits"] += 1
			bilan["a_completer"] += 1 if manques and action != "inchangee" else 0
		except Exception as e:
			frappe.db.rollback(save_point="reinscription_selection")
			frappe.clear_messages()
			bilan["erreurs"].append("{0} : {1}".format(student, frappe.utils.strip_html(str(e))))
	return bilan


def _reinscription_du_perimetre(reinscription):
	from udshed.utils import perimetre

	doc = frappe.get_doc("Academic Reregistration", reinscription)
	perimetre.exiger_etudiant(doc.student)
	return doc


@frappe.whitelist(methods=["POST"])
def reverifier(reinscription):
	"""Recalcule les informations à compléter (résultats ou classe de l'an dernier saisis depuis)."""
	_exiger_gestion()
	doc = _reinscription_du_perimetre(reinscription)
	manques = elements_manquants(doc.student, doc.academic_year, doc.filiere, doc.niveau)
	doc.db_set({"a_completer": 1 if manques else 0, "elements_a_completer": "\n".join(manques)})
	return manques


@frappe.whitelist(methods=["POST"])
def marquer_complete(reinscription):
	"""La scolarité confirme l'inscription malgré les informations manquantes (décision humaine, tracée)."""
	_exiger_gestion()
	doc = _reinscription_du_perimetre(reinscription)
	doc.db_set({"a_completer": 0})
	doc.add_comment("Comment", _("Inscription confirmée par {0} malgré : {1}").format(
		frappe.utils.get_fullname(), (doc.elements_a_completer or "").replace("\n", " ; ")))
	return True
