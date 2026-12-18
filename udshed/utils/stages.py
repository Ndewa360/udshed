# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Stages, mémoires et soutenances.

- Un sujet proposé attend la VALIDATION de la coordination (décision humaine) :
  il apparaît dans sa file « À faire », avec relances puis escalade au doyen.
- La décision est notifiée à l'étudiant et à l'encadrant.
- Une soutenance programmée est notifiée à l'étudiant et au jury, avec un rappel
  la veille ; une soutenance tenue fait passer le travail à « Soutenu ».

Organisation par année académique :
- chaque classe (filière + niveau) a un RESPONSABLE DES STAGES (fiche filière, niveaux) ;
  le Planning Manager a les mêmes droits si le réglage « planning_gere_stages » est coché ;
- la PÉRIODE DE STAGE d'une classe (Periode Stage) est explicite et propre à l'année ; elle
  apparaît dans le planning et y bloque les cours de la classe ;
- chaque ENTREPRISE PARTENAIRE a sa CONVENTION DE STAGE, valable entre deux dates (plusieurs
  années possibles) ; le stage de l'étudiant indique son entreprise et la convention en vigueur ;
- fiches (mise en stage, notation) : modèles de documents comme les autres actes. L'étudiant
  télécharge lui-même sa fiche (libre-service) puis la fait signer au service, OU la demande ;
  le responsable génère alors en masse les fiches de la classe (ou des seuls demandeurs), les
  imprime pour signature, puis les déclare prêtes : les demandeurs sont prévenus.
"""

import frappe
from frappe import _
from frappe.utils import format_datetime, get_datetime, now, now_datetime

from udshed.notifications import emettre
from udshed.notifications.attentes import _user_enseignant, coordination, utilisateur_etudiant
from udshed.modules import si_module

ROLES_DECISION = ("System Manager", "Coordonateur", "Responsable des stages", "Doyen", "Vice-Doyen")


def _etudiant(student):
	s = frappe.db.get_value("Student", student, ["utilisateur", "email", "phone"], as_dict=True) or {}
	return {"user": s.get("utilisateur"), "email": s.get("email"), "phone": s.get("phone")}


def _enseignant(teacher):
	if not teacher:
		return None
	return _user_enseignant(teacher) or frappe.db.get_value("Teacher", teacher, "email")


TYPES_FICHES = ("Fiche de mise en stage", "Fiche de notation de stage")
ROLES_GESTION = {"System Manager", "Responsable des stages", "Coordonateur"}


# ---------------------------------------------------------------------- #
#  Classes, responsables et droits
# ---------------------------------------------------------------------- #
def niveau_de(filiere, libelle):
	"""Niveau (Field of study Level) de la filière portant ce libellé (« Licence 3 »…)."""
	if not (filiere and libelle):
		return None
	nom = frappe.db.get_value("Field of study Level", {"parent": filiere, "parenttype": "Field of study",
														"level": libelle}, "name")
	return str(nom) if nom is not None else None


def libelle_niveau(niveau):
	return frappe.db.get_value("Field of study Level", niveau, "level") if niveau else ""


def responsables_stage(filiere, niveau=None):
	"""Utilisateurs à prévenir pour les stages d'une classe : responsable(s) des stages et, si le
	réglage est coché, gestionnaire(s) du planning de la classe."""
	from udshed.notifications.attentes import _user_enseignant
	from udshed.perimetre_hooks import planning_gere_stages

	if not filiere:
		return []
	filtres = {"parent": filiere, "parenttype": "Field of study"}
	if niveau:
		filtres["name"] = niveau
	lignes = frappe.get_all("Field of study Level", filters=filtres, fields=["responsable_stage", "gestionnaire_de_planning"])
	users = {l.responsable_stage for l in lignes if l.responsable_stage}
	if planning_gere_stages():
		users |= {_user_enseignant(l.gestionnaire_de_planning) for l in lignes if l.gestionnaire_de_planning}
	return sorted(u for u in users if u)


def gere_la_classe(filiere, niveau, user=None):
	"""Le responsable des stages de la classe, un coordonnateur, l'administrateur ou, si le réglage le
	permet, un responsable du planning."""
	from udshed.perimetre_hooks import exclu_des_stages, planning_gere_stages
	from udshed.utils import perimetre

	user = user or frappe.session.user
	if user == "Administrator":
		return True
	roles = set(frappe.get_roles(user))
	if "System Manager" in roles:
		return True
	if exclu_des_stages(user):
		return False
	if "Responsable des stages" in roles and (filiere, niveau) in set(perimetre.classes_stage(user)):
		return True
	if "Coordonateur" in roles or ("Planning Manager" in roles and planning_gere_stages()):
		return perimetre.autorisee(filiere, user)
	return False


def exiger_gestion(filiere, niveau):
	if not gere_la_classe(filiere, niveau):
		frappe.throw(_("Vous n'êtes pas responsable des stages de cette classe."), frappe.PermissionError)


def classes_gerees(user=None):
	"""Classes que l'utilisateur gère (écran « Stages de la classe »)."""
	from udshed.perimetre_hooks import exclu_des_stages, planning_gere_stages
	from udshed.utils import perimetre

	user = user or frappe.session.user
	roles = set(frappe.get_roles(user))
	if exclu_des_stages(user):
		return []
	if user == "Administrator" or "System Manager" in roles or "Coordonateur" in roles or (
			"Planning Manager" in roles and planning_gere_stages()):
		filieres = perimetre.filieres(user)
		filtres = {"parenttype": "Field of study"}
		if filieres is not None:
			filtres["parent"] = ["in", filieres or ["∅"]]
		paires = [(r.parent, r.name) for r in frappe.get_all("Field of study Level", filters=filtres,
															  fields=["parent", "name"], order_by="parent asc, idx asc")]
	else:
		paires = perimetre.classes_stage(user)
	res = []
	for filiere, niveau in paires:
		res.append({"filiere": filiere, "niveau": niveau, "niveau_libelle": libelle_niveau(niveau),
					"filiere_libelle": frappe.db.get_value("Field of study", filiere, "name_of_field") or filiere})
	return res


def etudiants_classe(academic_year, filiere, niveau):
	"""Étudiants inscrits dans la classe pour l'année (inscription initiale ou réinscription validée)."""
	libelle = libelle_niveau(niveau)
	students = set(frappe.get_all("Academic Reregistration", filters={"academic_year": academic_year, "filiere": filiere,
																	  "niveau": libelle}, pluck="student"))
	matricules = frappe.get_all("Inscription Academique", filters={"annee_academique": academic_year, "filiere": filiere,
																   "classe": libelle, "matricule": ["is", "set"]},
								pluck="matricule")
	if matricules:
		students |= set(frappe.get_all("Student", filters={"matricule": ["in", matricules]}, pluck="name"))
		students |= {m for m in matricules if frappe.db.exists("Student", m)}
	return sorted(s for s in students if s)


# ---------------------------------------------------------------------- #
#  Conventions et périodes
# ---------------------------------------------------------------------- #
def valider_convention(doc):
	if doc.date_fin and doc.date_debut and str(doc.date_fin) < str(doc.date_debut):
		frappe.throw(_("La fin de validité précède le début."))
	if doc.statut == "Signée" and not doc.signee_le:
		doc.signee_le = frappe.utils.today()


def convention_valide(entreprise, jour=None, filiere=None):
	"""Convention signée de l'entreprise en vigueur à cette date (et ouverte à la filière), sinon None."""
	if not entreprise:
		return None
	jour = str(jour or frappe.utils.today())
	for c in frappe.get_all("Convention Stage", filters={"entreprise": entreprise, "statut": "Signée",
														 "date_debut": ["<=", jour], "date_fin": [">=", jour]},
							pluck="name", order_by="date_fin desc"):
		filieres = frappe.get_all("Convention Stage Filiere", filters={"parent": c}, pluck="filiere")
		if not filieres or not filiere or filiere in filieres:
			return c
	return None


def valider_periode(doc):
	if str(doc.date_fin) < str(doc.date_debut):
		frappe.throw(_("La fin du stage précède son début."))
	if frappe.db.get_value("Field of study Level", doc.niveau, "parent") != doc.filiere:
		frappe.throw(_("Ce niveau n'appartient pas à la filière choisie."))
	if not doc.libelle:
		doc.libelle = _("{0} {1} {2}").format(doc.type_travail or _("Stage"), doc.filiere, libelle_niveau(doc.niveau))
	if not frappe.flags.in_test and frappe.session.user != "Administrator":
		exiger_gestion(doc.filiere, doc.niveau)


def periode_de(academic_year, filiere, niveau):
	if not (academic_year and filiere and niveau):
		return None
	return frappe.db.get_value("Periode Stage", {"academic_year": academic_year, "filiere": filiere, "niveau": niveau},
							   ["name", "date_debut", "date_fin"], as_dict=True, order_by="date_debut asc")


def valider_stage(doc):
	if not doc.niveau and doc.student:
		s = frappe.db.get_value("Student", doc.student, ["filiere", "niveau_actuel"], as_dict=True) or {}
		doc.niveau = niveau_de(doc.filiere or s.get("filiere"), s.get("niveau_actuel"))
	per = periode_de(doc.academic_year, doc.filiere, doc.niveau)
	if per and not doc.periode_stage:
		doc.periode_stage = per.name
	if per and not doc.date_debut:
		doc.date_debut, doc.date_fin = per.date_debut, per.date_fin
	if doc.entreprise_partenaire:
		doc.entreprise = frappe.db.get_value("Entreprise Partenaire", doc.entreprise_partenaire, "nom_entreprise")
		if not doc.convention_stage:
			doc.convention_stage = convention_valide(doc.entreprise_partenaire, doc.date_debut, doc.filiere)
	if doc.convention_stage:
		c = frappe.db.get_value("Convention Stage", doc.convention_stage, ["entreprise", "statut", "date_fin"], as_dict=True)
		if c and doc.entreprise_partenaire and c.entreprise != doc.entreprise_partenaire:
			frappe.throw(_("La convention {0} ne concerne pas cette entreprise.").format(doc.convention_stage))
		if c and c.statut == "Résiliée":
			frappe.throw(_("La convention {0} est résiliée.").format(doc.convention_stage))
	if doc.date_debut and doc.date_fin and doc.date_fin < doc.date_debut:
		frappe.throw(_("La date de fin précède la date de début."))
	avant = doc.get_doc_before_save()
	ancien = avant.statut if avant else None
	if doc.statut in ("Validé", "Refusé") and ancien != doc.statut:
		if frappe.session.user != "Administrator" and not set(frappe.get_roles()) & set(ROLES_DECISION):
			frappe.throw(_("La validation d'un sujet revient à la coordination ou au doyen."), frappe.PermissionError)
		doc.valide_par = frappe.session.user
		doc.valide_le = now()


def apres_stage(doc):
	avant = doc.get_doc_before_save()
	ancien = avant.statut if avant else None
	if ancien == doc.statut:
		return
	if doc.statut == "Proposé":
		emettre("stage_a_valider", coordination(doc.filiere) + responsables_stage(doc.filiere, doc.niveau),
				_("{0} à valider : {1}").format(doc.type_travail, doc.sujet),
				_("Proposé pour {0}.").format(doc.nom_etudiant or doc.student), reference=("Stage Etudiant", doc.name),
				cle=f"{doc.name}:propose")
	elif doc.statut in ("Validé", "Refusé"):
		message = (_("Votre sujet « {0} » est validé.").format(doc.sujet) if doc.statut == "Validé"
				   else _("Votre sujet « {0} » est refusé : {1}").format(doc.sujet, doc.commentaire or ""))
		emettre("stage_decision", [_etudiant(doc.student), _enseignant(doc.encadrant_academique)],
				_("{0} : {1}").format(doc.type_travail, doc.statut.lower()), message,
				reference=("Stage Etudiant", doc.name), lien="/app/mon-espace-etudiant", cle=f"{doc.name}:{doc.statut}")


def valider_soutenance(doc):
	statut_stage = frappe.db.get_value("Stage Etudiant", doc.stage, "statut")
	if statut_stage in ("Proposé", "Refusé"):
		frappe.throw(_("Le sujet doit être validé avant de programmer la soutenance."))
	if not doc.jury:
		frappe.throw(_("Composez le jury de soutenance."))
	if not any(m.role == "Président" for m in doc.jury):
		frappe.throw(_("Le jury doit avoir un président."))
	if doc.is_new() and doc.statut == "Programmée" and get_datetime(doc.date_soutenance) < now_datetime():
		frappe.throw(_("La date de soutenance est passée."))
	if doc.statut == "Tenue" and doc.note is None:
		frappe.throw(_("Indiquez la note de la soutenance."))


def apres_soutenance(doc):
	avant = doc.get_doc_before_save()
	if doc.statut == "Tenue" and (not avant or avant.statut != "Tenue"):
		frappe.db.set_value("Stage Etudiant", doc.stage, "statut", "Soutenu")
		return
	if doc.statut != "Programmée":
		return
	if avant and get_datetime(avant.date_soutenance) == get_datetime(doc.date_soutenance) and avant.salle == doc.salle:
		return
	quand = format_datetime(doc.date_soutenance, "dd/MM/yyyy HH:mm")
	dest = [_etudiant(doc.student)] + [_enseignant(m.enseignant) for m in doc.jury]
	emettre("soutenance_programmee", dest, _("Soutenance le {0}").format(quand),
			_("« {0} »{1}.").format(doc.sujet or "", _(", salle {0}").format(doc.salle) if doc.salle else ""),
			reference=("Soutenance", doc.name), cle=f"{doc.name}:{doc.date_soutenance}")


@si_module("stages")
def rappel_soutenances(jour=None):
	from frappe.utils import add_days, getdate, nowdate

	demain = add_days(getdate(jour or nowdate()), 1)
	n = 0
	for s in frappe.get_all("Soutenance", filters={"statut": "Programmée", "date_soutenance": [
			"between", [f"{demain} 00:00:00", f"{demain} 23:59:59"]]}, pluck="name"):
		doc = frappe.get_doc("Soutenance", s)
		dest = [_etudiant(doc.student)] + [_enseignant(m.enseignant) for m in doc.jury]
		n += emettre("soutenance_programmee", dest, _("Rappel : soutenance demain à {0}").format(
			format_datetime(doc.date_soutenance, "HH:mm")), _("« {0} »").format(doc.sujet or ""),
			reference=("Soutenance", doc.name), cle=f"{doc.name}:rappel:{demain}")
	return n
