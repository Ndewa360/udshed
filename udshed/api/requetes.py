"""Requêtes et réclamations des étudiants (DocType « Requete Etudiant »).

Étudiant (espace étudiant) : mes_requetes(), soumettre(...). Chaque requête a un DESTINATAIRE
(décanat, doyen / vice-doyen, comptabilité, DAA, Recteur / Vice-Recteur, Président) : il est
prérempli selon le type de requête (Réglages › Scolarité et finances, sinon DEFAUTS) et l'étudiant
peut en choisir un autre.

Destinataire : prendre_en_charge, repondre(requete, reponse, statut), transferer(requete,
destinataire, note), note_concernee(requete) — une réclamation de note se traite par une
« Correction Note » motivée (udshed/utils/correction_note.py), liée à la requête.
Seuls les rôles du destinataire voient et traitent la requête (voir perimetre_hooks).
"""

import frappe
from frappe import _
from frappe.utils import now_datetime

from udshed.utils.etablissement import nom_etudiant

DAA = "Directeur des Affaires Académiques"
DECANAT = "Décanat (scolarité)"
ROLES_PAR_DESTINATAIRE = {
	# Le doyen dirige le décanat : il voit et peut traiter ses requêtes (escalade).
	DECANAT: {"Registration Manager", "Agent de scolarité", "Coordonateur", "Responsable Diplomation", "Doyen",
			  "Vice-Doyen"},
	"Doyen / Vice-doyen": {"Doyen", "Vice-Doyen"},
	"Comptabilité": {"Comptable"},
	"Direction des affaires académiques": {DAA},
	"Recteur / Vice-Recteur": {"Recteur", "Vice-Recteur"},
	"Président": {"Président"},
}
DEFAUTS = {
	"Réclamation de note": DECANAT, "Demande de document": DECANAT, "Correction d'état civil": DECANAT,
	"Demande de dérogation": "Doyen / Vice-doyen", "Requête financière": "Comptabilité",
	"Recours disciplinaire": "Doyen / Vice-doyen", "Autre": DECANAT,
}
# Rôles qui traitent au moins un destinataire (conservé pour les autres modules).
ROLES_TRAITEMENT = {"System Manager"} | set().union(*ROLES_PAR_DESTINATAIRE.values())
STATUTS_FINAUX = ("Répondue", "Rejetée", "Clôturée")


def _mon_etudiant():
	from udshed.api.etudiant import _mon_etudiant as moi

	return moi()


def _options(champ):
	return [o for o in (frappe.get_meta("Requete Etudiant").get_field(champ).options or "").split("\n") if o]


def _types():
	return _options("type_requete")


def destinataires_possibles():
	return _options("destinataire") or list(ROLES_PAR_DESTINATAIRE)


def defauts():
	"""{type de requête: destinataire par défaut} : réglages, sinon valeurs d'origine."""
	res = dict(DEFAUTS)
	try:
		for r in frappe.get_single("Udshed Setting").get("destinataires_requetes") or []:
			if r.type_requete and r.destinataire:
				res[r.type_requete] = r.destinataire
	except Exception:
		pass
	return res


def destinataire_par_defaut(type_requete):
	return defauts().get(type_requete) or DECANAT


def destinataires_visibles(user=None):
	"""Destinataires dont `user` voit et traite les requêtes ; None = tous (administrateur)."""
	user = user or frappe.session.user
	roles = set(frappe.get_roles(user))
	if user == "Administrator" or "System Manager" in roles:
		return None
	return {d for d, rs in ROLES_PAR_DESTINATAIRE.items() if roles & rs}


def peut_traiter(doc, user=None):
	visibles = destinataires_visibles(user)
	return visibles is None or (doc.get("destinataire") or DECANAT) in visibles


def utilisateurs_destinataires(student, destinataire):
	"""Personnes prévenues d'une requête : celles du destinataire, dans le périmètre de l'étudiant."""
	from udshed.notifications import attentes
	from udshed.utils import perimetre

	filiere = perimetre.filiere_etudiant(student)
	destinataire = destinataire or DECANAT
	if destinataire == DECANAT:
		return attentes.scolarite(filiere)
	if destinataire == "Doyen / Vice-doyen":
		return attentes.doyens(filiere)
	return perimetre.destinataires(tuple(ROLES_PAR_DESTINATAIRE.get(destinataire) or ()))


@frappe.whitelist()
def mes_requetes():
	s = _mon_etudiant()
	requetes = frappe.get_all("Requete Etudiant", filters={"student": s.name},
							  fields=["name", "type_requete", "destinataire", "objet", "statut", "reponse", "creation"],
							  order_by="creation desc")
	matieres = []
	for r in frappe.get_all("Resultat Academique", filters={"student": s.name},
							fields=["teaching_unit", "ue_name", "academic_year"], order_by="academic_year desc"):
		matieres.append({"value": r.teaching_unit, "label": f"{r.ue_name or r.teaching_unit} ({r.academic_year})"})
	return {"requetes": requetes, "types": _types(), "matieres": matieres,
			"destinataires": destinataires_possibles(), "defauts": defauts()}


@frappe.whitelist()
def soumettre(type_requete, objet, description, matiere=None, piece_jointe=None, destinataire=None):
	s = _mon_etudiant()
	if type_requete not in _types():
		frappe.throw(_("Type de requête inconnu."))
	if type_requete == "Réclamation de note" and not matiere:
		frappe.throw(_("Indiquez la matière concernée par la réclamation."))
	destinataire = destinataire or destinataire_par_defaut(type_requete)
	if destinataire not in destinataires_possibles():
		frappe.throw(_("Destinataire inconnu : {0}").format(destinataire))
	annee = frappe.db.get_value("Teaching Unit", matiere, "academic_year") if matiere else None
	doc = frappe.get_doc({
		"doctype": "Requete Etudiant", "student": s.name, "type_requete": type_requete, "objet": objet,
		"destinataire": destinataire, "description": description, "teaching_unit": matiere or None,
		"academic_year": annee, "piece_jointe": piece_jointe or None, "statut": "Soumise",
	})
	doc.insert(ignore_permissions=True)
	_notifier_traitants(doc)
	return {"name": doc.name, "destinataire": destinataire}


def _exiger_traitement(doc=None):
	if doc is None:
		if not (set(frappe.get_roles()) & ROLES_TRAITEMENT):
			frappe.throw(_("Action réservée au destinataire de la requête."), frappe.PermissionError)
		return
	if not peut_traiter(doc):
		frappe.throw(_("Cette requête est adressée à : {0}. Seul ce destinataire peut la traiter.").format(
			doc.destinataire or DECANAT), frappe.PermissionError)
	from udshed.utils import perimetre

	perimetre.exiger_etudiant(doc.student)


@frappe.whitelist()
def prendre_en_charge(requete):
	doc = frappe.get_doc("Requete Etudiant", requete)
	_exiger_traitement(doc)
	if doc.statut == "Soumise":
		doc.db_set({"statut": "En traitement", "traite_par": frappe.session.user})
	return {"statut": doc.statut}


@frappe.whitelist()
def repondre(requete, reponse, statut="Répondue"):
	if statut not in STATUTS_FINAUX:
		frappe.throw(_("Statut de réponse invalide."))
	if not (reponse or "").strip():
		frappe.throw(_("Rédigez la réponse à l'étudiant."))
	doc = frappe.get_doc("Requete Etudiant", requete)
	_exiger_traitement(doc)
	doc.db_set({"reponse": reponse, "statut": statut, "traite_par": frappe.session.user, "traite_le": now_datetime()})
	user = frappe.db.get_value("Student", doc.student, "utilisateur")
	from udshed.utils.compte_etudiant import notifier_etudiant

	notifier_etudiant(user, _("Réponse à votre requête « {0} » : {1}").format(doc.objet, statut), reponse,
					  code="requete_reponse", reference=("Requete Etudiant", doc.name))
	return {"statut": statut}


@frappe.whitelist()
def transferer(requete, destinataire, note=None):
	"""Le destinataire réoriente la requête (ex. décanat → comptabilité) ; l'étudiant en est informé."""
	doc = frappe.get_doc("Requete Etudiant", requete)
	_exiger_traitement(doc)
	if doc.statut in STATUTS_FINAUX:
		frappe.throw(_("Cette requête est déjà traitée."))
	if destinataire not in destinataires_possibles():
		frappe.throw(_("Destinataire inconnu : {0}").format(destinataire))
	if destinataire == (doc.destinataire or DECANAT):
		frappe.throw(_("La requête est déjà adressée à ce destinataire."))
	ligne = _("{0} — {1} : {2} → {3}{4}").format(
		frappe.utils.format_datetime(now_datetime(), "dd/MM/yyyy HH:mm"), frappe.utils.get_fullname(),
		doc.destinataire or DECANAT, destinataire, f" ({note})" if note else "")
	historique = "\n".join(x for x in [doc.historique_transferts, ligne] if x)
	doc.db_set({"destinataire": destinataire, "statut": "Soumise", "traite_par": None,
				"historique_transferts": historique})
	_notifier_traitants(doc, cle=f"transfert:{doc.name}:{destinataire}")
	user = frappe.db.get_value("Student", doc.student, "utilisateur")
	from udshed.utils.compte_etudiant import notifier_etudiant

	notifier_etudiant(user, _("Votre requête « {0} » a été transmise : {1}").format(doc.objet, destinataire),
					  note or "", code="requete_reponse", reference=("Requete Etudiant", doc.name))
	return {"destinataire": destinataire}


@frappe.whitelist()
def note_concernee(requete):
	"""Note (Session Examen Note) visée par une réclamation : la scolarité y
	lance « Demander une correction » ; la correction est rattachée à la requête."""
	doc = frappe.get_doc("Requete Etudiant", requete)
	_exiger_traitement(doc)
	if not doc.teaching_unit:
		frappe.throw(_("Aucune matière n'est indiquée sur cette requête."))
	note = frappe.db.get_value("Session Examen Note", {"student": doc.student, "teaching_unit": doc.teaching_unit},
							   "name", order_by="modified desc")
	if not note:
		frappe.throw(_("Aucune note trouvée pour cet étudiant dans cette matière."))
	if doc.statut == "Soumise":
		doc.db_set({"statut": "En traitement", "traite_par": frappe.session.user})
	return note


def lier_correction(correction):
	"""Rattache une correction appliquée à la réclamation ouverte correspondante."""
	req = frappe.db.get_value("Requete Etudiant", {
		"student": correction.student, "teaching_unit": correction.teaching_unit,
		"type_requete": "Réclamation de note", "statut": ["in", ["Soumise", "En traitement"]],
	}, "name")
	if req:
		frappe.db.set_value("Requete Etudiant", req, "correction_note", correction.name)
	return req


def _notifier_traitants(doc, cle=None):
	users = set(utilisateurs_destinataires(doc.student, doc.destinataire))
	nom = nom_etudiant(doc.student)
	from udshed.notifications import emettre

	emettre("requete_soumise", sorted(users),
			_("Nouvelle requête ({0}) : {1} — {2}").format(doc.type_requete, nom, doc.objet),
			frappe.utils.escape_html(doc.description or ""),
			reference=("Requete Etudiant", doc.name), cle=cle or f"soumise:{doc.name}")
