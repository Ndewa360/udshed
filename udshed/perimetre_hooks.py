"""Hooks de permission : périmètre par filière (agents de scolarité, doyens) sur les listes et documents.

Chaque DocType lié à une filière (champ direct) ou à un étudiant (filière de sa fiche) reçoit :
  - query_<doctype>   : condition SQL des listes, rapports et recherches ;
  - has_<doctype>     : contrôle d'un document.
Les règles déjà en place (un étudiant ne voit que ses propres documents, un coordonnateur ne
voit que les candidatures de ses filières) sont conservées et combinées (ET logique).
"""

import frappe

from udshed.utils import perimetre

# DocType -> (type de lien, champ(s))
REGLES = {
	"Student": ("filiere", "filiere"),
	"Inscription Academique": ("filiere", "filiere"),
	"Academic Reregistration": ("filiere", "filiere"),
	"Progression Academique": ("filieres", ("filiere_source", "filiere_cible")),
	"Session Inscription Candidate": ("filiere", "filiere"),
	"Session Examen Note": ("filiere", "filiere"),
	"Examen Anonymat": ("filiere", "filiere"),
	"Equivalence UE": ("filiere", "filiere"),
	"Acquis Anterieur": ("filiere", "filiere"),
	"Deliberation Jury": ("filiere", "filiere"),
	"Jury Diplomation": ("filiere", "filiere"),
	"Diplome Etudiant": ("filiere", "filiere"),
	"Derogation Saisie": ("filiere", "filiere"),
	"Confirmation Saisie": ("filiere", "filiere"),
	"Resultat Academique": ("student", "student"),
	"Resultat UE": ("student", "student"),
	"Resultat Semestre": ("student", "student"),
	"Acte Academique": ("student", "student"),
	"Requete Etudiant": ("student", "student"),
	"Correction Note": ("student", "student"),
	"Echeance Etudiant": ("student", "student"),
	"Paiement Etudiant": ("student", "student"),
	"Appel Seance": ("filiere", "filiere"),
	"Stage Etudiant": ("filiere", "filiere"),
	"Soutenance": ("filiere", "filiere"),
	"Periode Stage": ("filiere", "filiere"),
}
# Stages : le Planning Manager n'y a accès que si le réglage « Les responsables du planning gèrent
# aussi les stages » est coché (comportement paramétrable ; le Responsable des stages, lui, y a
# toujours accès dans son périmètre).
DOCTYPES_STAGE = ("Stage Etudiant", "Soutenance", "Periode Stage", "Convention Stage", "Entreprise Partenaire")
ROLES_STAGE_PROPRES = {"System Manager", "Responsable des stages", "Coordonateur", "Doyen", "Vice-Doyen",
					   "Directeur des Affaires Académiques", "Agent de scolarité", "Registration Manager"}
# Règles existantes à conserver (hooks précédents).
EXISTANTS = {
	"Student": ("udshed.permissions.student_query", "udshed.permissions.student_has_permission"),
	"Inscription Academique": ("udshed.permissions.inscription_query", "udshed.permissions.inscription_has_permission"),
	"Resultat Academique": ("udshed.permissions.resultat_query", "udshed.permissions.resultat_has_permission"),
	"Session Inscription Candidate": ("udshed.permissions.candidature_query", "udshed.permissions.candidature_has_permission"),
	"Acte Academique": ("udshed.permissions.acte_query", "udshed.permissions.acte_has_permission"),
	"Diplome Etudiant": ("udshed.permissions.diplome_query", "udshed.permissions.diplome_has_permission"),
	"Requete Etudiant": ("udshed.permissions.requete_query", "udshed.permissions.requete_has_permission"),
	"Academic Reregistration": ("udshed.api.permission.academic_reregistration_query",
								"udshed.api.permission.academic_reregistration_has_permission"),
	"Progression Academique": ("udshed.api.permission.progression_query", "udshed.api.permission.progression_has_permission"),
}


def _slug(doctype):
	return doctype.lower().replace(" ", "_")


def _et(*conditions):
	parts = [c for c in conditions if c]
	return " and ".join(f"({c})" for c in parts)


def _condition(doctype, user):
	genre, champ = REGLES[doctype]
	if genre == "filiere":
		return perimetre.condition_sql(doctype, champ, user)
	if genre == "student":
		return perimetre.condition_sql_etudiant(doctype, champ, user)
	conds = [perimetre.condition_sql(doctype, c, user) for c in champ]
	conds = [c for c in conds if c]
	if not conds:
		return ""
	return "1=0" if all(c == "1=0" for c in conds) else " or ".join(f"({c})" for c in conds if c != "1=0")


def _filiere_du_document(doctype, doc):
	genre, champ = REGLES[doctype]
	if genre == "filiere":
		return [doc.get(champ)]
	if genre == "student":
		return [perimetre.filiere_etudiant(doc.get(champ))]
	return [doc.get(c) for c in champ]


def _query(doctype, user=None):
	user = user or frappe.session.user
	base = frappe.get_attr(EXISTANTS[doctype][0])(user) if doctype in EXISTANTS else ""
	return _et(base, _condition(doctype, user))


def _has(doctype, doc, ptype=None, user=None):
	user = user or frappe.session.user
	if doctype in EXISTANTS:
		ok = frappe.get_attr(EXISTANTS[doctype][1])(doc, ptype=ptype, user=user)
		if ok is False:
			return False
	if not perimetre.restreint(user):
		return True
	filieres = [f for f in _filiere_du_document(doctype, doc) if f]
	if not filieres:
		return ptype == "create"  # nouveau document sans filière encore renseignée
	return any(perimetre.autorisee(f, user) for f in filieres)


def _fabriquer(doctype):
	def query(user=None):
		return _query(doctype, user)

	def has(doc, ptype=None, user=None, debug=False):
		return _has(doctype, doc, ptype, user)

	return query, has


for _dt in REGLES:
	globals()[f"query_{_slug(_dt)}"], globals()[f"has_{_slug(_dt)}"] = _fabriquer(_dt)


_query_delib_classe, _has_delib_classe = query_deliberation_jury, has_deliberation_jury  # noqa: F821


def _facultes_autorisees(user):
	liste = perimetre.filieres(user)
	if liste is None:
		return None
	return sorted(set(frappe.get_all("Field of study", filters={"name": ["in", liste or ["∅"]]}, pluck="faculte")) - {None, ""})


def query_deliberation_jury(user=None):
	"""Classe : périmètre par filière. Groupe de classes : visible si sa faculté est dans le périmètre."""
	user = user or frappe.session.user
	base = _query_delib_classe(user)
	facs = _facultes_autorisees(user)
	if not base or facs is None:
		return base
	groupe = "`tabDeliberation Jury`.`portee` = 'Groupe de classes'"
	if facs:
		groupe += f" and `tabDeliberation Jury`.`faculte` in ({', '.join(frappe.db.escape(f) for f in facs)})"
	else:
		groupe += " and 1=0"
	return f"({base}) or ({groupe})"


def has_deliberation_jury(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if (doc.get("portee") or "") == "Groupe de classes":
		facs = _facultes_autorisees(user)
		return facs is None or (bool(doc.get("faculte")) and doc.get("faculte") in facs) or ptype == "create"
	return _has_delib_classe(doc, ptype, user)


def planning_gere_stages():
	return bool(frappe.db.get_single_value("Udshed Setting", "planning_gere_stages"))


def exclu_des_stages(user=None):
	"""Vrai si l'utilisateur n'accède aux stages que par le rôle Planning Manager et que le réglage est décoché."""
	user = user or frappe.session.user
	if user == "Administrator":
		return False
	roles = set(frappe.get_roles(user))
	return "Planning Manager" in roles and not (roles & ROLES_STAGE_PROPRES) and not planning_gere_stages()


def _fabriquer_stage(doctype):
	base_query = globals().get(f"query_{_slug(doctype)}")
	base_has = globals().get(f"has_{_slug(doctype)}")

	def query(user=None):
		if exclu_des_stages(user):
			return "1=0"
		return base_query(user) if base_query else ""

	def has(doc, ptype=None, user=None, debug=False):
		if exclu_des_stages(user):
			return False
		return base_has(doc, ptype, user) if base_has else True

	return query, has


for _dt in DOCTYPES_STAGE:
	globals()[f"query_{_slug(_dt)}"], globals()[f"has_{_slug(_dt)}"] = _fabriquer_stage(_dt)


def query_periode_saisie_notes(user=None):
	"""Doyen / vice-doyen : périodes de l'établissement et de ses facultés."""
	user = user or frappe.session.user
	if not perimetre.restreint(user):
		return ""
	facs = perimetre.facultes_dirigees(user)
	liste = ", ".join(frappe.db.escape(f) for f in facs)
	cond = "ifnull(`tabPeriode Saisie Notes`.`faculte`, '') = ''"
	return f"{cond} or `tabPeriode Saisie Notes`.`faculte` in ({liste})" if facs else cond


# ---------------------------------------------------------------------- #
#  Lot « cahier des charges UdM »
# ---------------------------------------------------------------------- #
DAA = "Directeur des Affaires Académiques"


def _esc(valeurs):
	return ", ".join(frappe.db.escape(v) for v in valeurs)


# Documents d'un étudiant (moratoire, discipline) : périmètre par filière + l'étudiant ne voit que les siens.
def _etudiant_proprietaire(doctype):
	from udshed import permissions as perms

	base_q, base_h = globals()[f"query_{_slug(doctype)}"], globals()[f"has_{_slug(doctype)}"]

	def query(user=None):
		user = user or frappe.session.user
		return _et(perms._query_proprietaire(doctype, user), base_q(user))

	def has(doc, ptype=None, user=None, debug=False):
		user = user or frappe.session.user
		if perms._permission_proprietaire(doc, user) is False:
			return False
		return base_h(doc, ptype, user)

	return query, has


for _dt in ("Demande Moratoire", "Mesure Disciplinaire"):
	REGLES[_dt] = ("student", "student")
	globals()[f"query_{_slug(_dt)}"], globals()[f"has_{_slug(_dt)}"] = _fabriquer(_dt)
	globals()[f"query_{_slug(_dt)}"], globals()[f"has_{_slug(_dt)}"] = _etudiant_proprietaire(_dt)


# Requêtes : seules les personnes du DESTINATAIRE les voient (le doyen voit aussi celles du décanat).
_query_requete_base, _has_requete_base = query_requete_etudiant, has_requete_etudiant  # noqa: F821


def query_requete_etudiant(user=None):
	from udshed import permissions as perms
	from udshed.api.requetes import DECANAT, destinataires_visibles

	from udshed.api.requetes import ENSEIGNANT
	from udshed.utils.acces import teacher_de

	user = user or frappe.session.user
	base = _query_requete_base(user)
	if perms._etudiant_seul(user):
		return base
	visibles = destinataires_visibles(user)
	if visibles is None:
		return base
	conds = []
	if visibles:
		valeurs = list(visibles) + ([""] if DECANAT in visibles else [])
		conds.append(f"ifnull(`tabRequete Etudiant`.`destinataire`, '') in ({_esc(valeurs)})")
		# Requête de son service transférée à l'enseignant pour avis : le service la suit.
		conds.append(f"`tabRequete Etudiant`.`destinataire` = {frappe.db.escape(ENSEIGNANT)} and "
					 f"ifnull(`tabRequete Etudiant`.`destinataire_precedent`, '') in ({_esc(valeurs)})")
	teacher = teacher_de(user)
	if teacher:  # enseignant : uniquement les requêtes qui lui ont été transférées
		conds.append(f"`tabRequete Etudiant`.`enseignant` = {frappe.db.escape(teacher)}")
	if not conds:
		return _et(base, "1=0")
	return _et(base, " or ".join(f"({c})" for c in conds))


def has_requete_etudiant(doc, ptype=None, user=None, debug=False):
	from udshed import permissions as perms
	from udshed.api.requetes import peut_voir

	user = user or frappe.session.user
	if _has_requete_base(doc, ptype, user) is False:
		return False
	if perms._etudiant_seul(user):
		return True
	if ptype == "create":  # une requête est créée par l'étudiant (espace étudiant), jamais par le personnel
		return False
	return peut_voir(doc, user)


# Tickets de paiement : le service financier voit tout ; un étudiant ou un enseignant, les siens.
ROLES_TICKETS = {"System Manager", "Comptable", "Registration Manager", DAA}


def _teacher_de(user):
	return frappe.db.get_value("Teacher", {"user": user}, "name") or frappe.db.get_value("Teacher", {"email": user}, "name")


def query_ticket_paiement(user=None):
	from udshed import permissions as perms

	user = user or frappe.session.user
	if user == "Administrator" or set(frappe.get_roles(user)) & ROLES_TICKETS:
		return ""
	conds = []
	student = perms._student_de(user)
	if student:
		conds.append(f"`tabTicket Paiement`.`student` = {frappe.db.escape(student)}")
	teacher = _teacher_de(user)
	if teacher:
		conds.append(f"`tabTicket Paiement`.`teacher` = {frappe.db.escape(teacher)}")
	return " or ".join(f"({c})" for c in conds) or "1=0"


def has_ticket_paiement(doc, ptype=None, user=None, debug=False):
	from udshed import permissions as perms

	user = user or frappe.session.user
	if user == "Administrator" or set(frappe.get_roles(user)) & ROLES_TICKETS:
		return True
	return bool((doc.get("student") and doc.get("student") == perms._student_de(user))
				or (doc.get("teacher") and doc.get("teacher") == _teacher_de(user)))


# Pièces du dossier enseignant : l'enseignant ne voit que les siennes (CV, diplômes…).
ROLES_PIECES_ENS = {"System Manager", "Responsable des partenariats", "Doyen", "Vice-Doyen", DAA}


def query_piece_enseignant(user=None):
	user = user or frappe.session.user
	if user == "Administrator" or set(frappe.get_roles(user)) & ROLES_PIECES_ENS:
		return ""
	teacher = _teacher_de(user)
	return f"`tabPiece Enseignant`.`teacher` = {frappe.db.escape(teacher)}" if teacher else "1=0"


def has_piece_enseignant(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if user == "Administrator" or set(frappe.get_roles(user)) & ROLES_PIECES_ENS:
		return True
	return bool(doc.get("teacher")) and doc.get("teacher") == _teacher_de(user)


# Surveillance, discipline, matériel : périmètre par faculté (doyen, agents de scolarité de ses filières).
DOCTYPES_FACULTE = {"Groupe Surveillance": False, "Plan Surveillance": False, "Surveillance Examen": False,
					"Conseil Discipline": False, "Materiel Pedagogique": True,
					# Paiement des vacations : doyen, vice-doyen et coordonnateurs voient leur(s) faculté(s).
					"Lot Paiement Vacation": False, "Etat Vacation": False, "Demande Attestation Enseignement": False}


def _fabriquer_faculte(doctype, commun):
	def query(user=None):
		facs = _facultes_autorisees(user or frappe.session.user)
		if facs is None:
			return ""
		cond = f"`tab{doctype}`.`faculte` in ({_esc(facs)})" if facs else "1=0"
		if commun:
			cond = f"ifnull(`tab{doctype}`.`faculte`, '') = '' or {cond}" if facs else f"ifnull(`tab{doctype}`.`faculte`, '') = ''"
		return cond

	def has(doc, ptype=None, user=None, debug=False):
		facs = _facultes_autorisees(user or frappe.session.user)
		if facs is None or ptype == "create" or (commun and not doc.get("faculte")):
			return True
		return doc.get("faculte") in facs

	return query, has


for _dt, _commun in DOCTYPES_FACULTE.items():
	globals()[f"query_{_slug(_dt)}"], globals()[f"has_{_slug(_dt)}"] = _fabriquer_faculte(_dt, _commun)


# ---------------------------------------------------------------------- #
#  Droits académiques (udshed/utils/acces.py) : l'enseignant ne voit que SES matières
# ---------------------------------------------------------------------- #
ECRITURES = {"write", "create", "delete", "submit", "cancel", "amend"}


def seul_enseignant(doctype, user=None):
	"""Vrai si l'accès de l'utilisateur au DocType ne vient QUE du rôle enseignant (Teacher)."""
	user = user or frappe.session.user
	if user == "Administrator":
		return False
	autres = {p.role for p in frappe.get_meta(doctype).permissions if p.read and not p.permlevel} - {"Teacher"}
	return not (set(frappe.get_roles(user)) & autres)


def _lisible(teaching_unit, user):
	from udshed.utils import acces

	lisibles = acces.matieres_lisibles(user)
	return lisibles is None or teaching_unit in lisibles


# Notes : lecture des matières lisibles ; saisie / modification par l'enseignant de la matière seulement.
_query_note_base, _has_note_base = query_session_examen_note, has_session_examen_note  # noqa: F821


def query_session_examen_note(user=None):
	from udshed.utils import acces

	user = user or frappe.session.user
	return _et(_query_note_base(user), acces.condition_matieres("Session Examen Note", user=user))


def has_session_examen_note(doc, ptype=None, user=None, debug=False):
	from udshed.utils import acces

	user = user or frappe.session.user
	if _has_note_base(doc, ptype, user) is False:
		return False
	if ptype in ECRITURES:
		return acces.peut_saisir_matiere(doc.get("teaching_unit"), user)
	return _lisible(doc.get("teaching_unit"), user)


# Copies d'examen (anonymes) : l'enseignant ne voit et ne corrige que celles de ses matières.
def _copies_libres(user):
	from udshed.api.examen_anonymat import ROLES_RESPONSABLE

	return user == "Administrator" or bool(set(frappe.get_roles(user)) & set(ROLES_RESPONSABLE))


def query_copie_examen(user=None):
	from udshed.utils import acces

	user = user or frappe.session.user
	if _copies_libres(user):
		return ""
	matieres = acces.matieres_enseignant(user)
	return f"`tabCopie Examen`.`teaching_unit` in ({_esc(sorted(matieres))})" if matieres else "1=0"


def has_copie_examen(doc, ptype=None, user=None, debug=False):
	from udshed.utils import acces

	user = user or frappe.session.user
	return _copies_libres(user) or doc.get("teaching_unit") in acces.matieres_enseignant(user)


# Cours de l'année (fiches de cours) : l'enseignant voit les siens ; coordonnateur / gestionnaire du planning, ceux
# de ses classes (et les modifie) ; la scolarité et la direction consultent.
def _cours_visibles(user):
	from udshed.api.planning_permission import get_scope
	from udshed.utils import acces

	if user == "Administrator":
		return None
	scope = get_scope(user)
	if scope["is_admin"] or scope.get("lecteur"):
		return None
	return set(scope.get("teaching_units") or []) | acces.matieres_enseignant(user)


def query_teaching_unit(user=None):
	user = user or frappe.session.user
	visibles = _cours_visibles(user)
	if visibles is None:
		return ""
	return f"`tabTeaching Unit`.`name` in ({_esc(sorted(visibles))})" if visibles else "1=0"


def _cours_planning_visibles(user):
	"""Cours dont les séances sont visibles : None = aucune restriction.

	Un enseignant ne voit que ses UE, un planificateur celles de son périmètre,
	le personnel en consultation celles des classes de son périmètre.
	"""
	from udshed.api.planning_permission import get_scope

	scope = get_scope(user)
	if scope["is_admin"]:
		return None
	if scope.get("lecteur"):
		filieres = scope.get("filieres") or []
		if not filieres:
			return set()
		return set(frappe.get_all(
			"Course Field of study level item",
			filters={"filiere": ["in", filieres], "niveau": ["in", scope.get("niveaux") or [""]],
					 "parenttype": "Teaching Unit"},
			pluck="parent",
			distinct=True,
		))
	return set(scope.get("teaching_units") or [])


def query_planning_item(user=None):
	user = user or frappe.session.user
	cours = _cours_planning_visibles(user)
	if cours is None:
		return ""
	return f"`tabPlanning Item`.`cours` in ({_esc(sorted(cours))})" if cours else "1=0"


def has_planning_item(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	cours = _cours_planning_visibles(user)
	return cours is None or doc.get("cours") in cours


def has_teaching_unit(doc, ptype=None, user=None, debug=False):
	from udshed.utils import acces

	user = user or frappe.session.user
	if ptype in ECRITURES:
		nouveau = doc.is_new() if hasattr(doc, "is_new") else not doc.get("name")
		if nouveau:
			return True  # création : la permission « create » du rôle suffit (planificateurs)
		return acces.peut_modifier_fiche_cours(doc.get("name"), user)
	visibles = _cours_visibles(user)
	return visibles is None or doc.get("name") in visibles


# Corrections de notes : celles des matières lisibles.
_query_correction_base, _has_correction_base = query_correction_note, has_correction_note  # noqa: F821


def query_correction_note(user=None):
	from udshed.utils import acces

	user = user or frappe.session.user
	return _et(_query_correction_base(user), acces.condition_matieres("Correction Note", user=user))


def has_correction_note(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if _has_correction_base(doc, ptype, user) is False:
		return False
	return _lisible(doc.get("teaching_unit"), user)


# Discipline : un enseignant (sans autre rôle de la discipline) ne voit que les conseils dont il est membre, et
# leurs décisions.
_query_conseil_base, _has_conseil_base = query_conseil_discipline, has_conseil_discipline  # noqa: F821
_query_mesure_base, _has_mesure_base = query_mesure_disciplinaire, has_mesure_disciplinaire  # noqa: F821


def _conseils_membre(user):
	return sorted(set(frappe.get_all("Membre Conseil Discipline", filters={"utilisateur": user,
																	   "parenttype": "Conseil Discipline"},
									 pluck="parent")))


def query_conseil_discipline(user=None):
	user = user or frappe.session.user
	if seul_enseignant("Conseil Discipline", user):
		conseils = _conseils_membre(user)
		return f"`tabConseil Discipline`.`name` in ({_esc(conseils)})" if conseils else "1=0"
	return _query_conseil_base(user)


def has_conseil_discipline(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if seul_enseignant("Conseil Discipline", user):
		return ptype not in ECRITURES and doc.get("name") in _conseils_membre(user)
	return _has_conseil_base(doc, ptype, user)


def query_mesure_disciplinaire(user=None):
	user = user or frappe.session.user
	if seul_enseignant("Mesure Disciplinaire", user) and not perms_etudiant(user):
		conseils = _conseils_membre(user)
		return f"`tabMesure Disciplinaire`.`conseil` in ({_esc(conseils)})" if conseils else "1=0"
	return _query_mesure_base(user)


def has_mesure_disciplinaire(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if seul_enseignant("Mesure Disciplinaire", user) and not perms_etudiant(user):
		return ptype not in ECRITURES and bool(doc.get("conseil")) and doc.get("conseil") in _conseils_membre(user)
	return _has_mesure_base(doc, ptype, user)


def perms_etudiant(user):
	from udshed import permissions as perms

	return perms._etudiant_seul(user)


def hooks():
	"""Valeurs des hooks permission_query_conditions et has_permission (voir hooks.py)."""
	toutes = list(REGLES) + [dt for dt in DOCTYPES_STAGE if dt not in REGLES]
	q = {dt: f"udshed.perimetre_hooks.query_{_slug(dt)}" for dt in toutes}
	q["Periode Saisie Notes"] = "udshed.perimetre_hooks.query_periode_saisie_notes"
	q["Planning Item"] = "udshed.perimetre_hooks.query_planning_item"
	h = {dt: f"udshed.perimetre_hooks.has_{_slug(dt)}" for dt in toutes}
	h["Planning Item"] = "udshed.perimetre_hooks.has_planning_item"
	return q, h
