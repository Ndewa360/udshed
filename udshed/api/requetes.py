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
# Destinataire particulier : l'enseignant de la matière, consulté par le doyen / vice-doyen (jamais choisi par
# l'étudiant). L'enseignant ne voit QUE les requêtes qui lui sont transférées ; il répond (et propose une
# correction de note) ; la requête revient au doyen / vice-doyen, qui applique la décision.
ENSEIGNANT = "Enseignant de la matière"
ROLES_TRANSFERT_ENSEIGNANT = {"System Manager", "Doyen", "Vice-Doyen"}
ROLES_PAR_DESTINATAIRE = {
	# Le doyen dirige le décanat : il voit et peut traiter ses requêtes (escalade).
	DECANAT: {"Registration Manager", "Agent de scolarité", "Responsable Diplomation", "Doyen",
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
	"""Destinataires qu'un étudiant (ou un transfert entre services) peut choisir."""
	return [d for d in (_options("destinataire") or list(ROLES_PAR_DESTINATAIRE)) if d != ENSEIGNANT]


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
	if (doc.get("destinataire") or DECANAT) == ENSEIGNANT:
		# Chez l'enseignant : lui seul y répond (l'administrateur garde la main).
		return visibles is None or est_enseignant_consulte(doc, user)
	return visibles is None or (doc.get("destinataire") or DECANAT) in visibles


def peut_voir(doc, user=None):
	"""Visibilité : le destinataire ; une requête chez l'enseignant reste visible du service qui l'a transférée ;
	l'enseignant voit celles qui lui ont été transférées (même revenues au doyen)."""
	visibles = destinataires_visibles(user)
	if visibles is None or peut_traiter(doc, user):
		return True
	if (doc.get("destinataire") or "") == ENSEIGNANT and (doc.get("destinataire_precedent") or DECANAT) in visibles:
		return True
	return est_enseignant_consulte(doc, user)


def est_enseignant_consulte(doc, user=None):
	from udshed.utils.acces import teacher_de

	teacher = teacher_de(user)
	return bool(teacher) and doc.get("enseignant") == teacher


def utilisateurs_destinataires(student, destinataire):
	"""Personnes prévenues d'une requête : celles du destinataire, dans le périmètre de l'étudiant."""
	from udshed.notifications import attentes
	from udshed.utils import perimetre

	filiere = perimetre.filiere_etudiant(student)
	destinataire = destinataire or DECANAT
	if destinataire == ENSEIGNANT:
		return []  # prévenu directement par transferer_enseignant()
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
	if (doc.destinataire or DECANAT) == ENSEIGNANT:
		# Chez l'enseignant : il donne son avis (repondre_enseignant) ; la décision revient au doyen.
		frappe.throw(_("La requête est chez l'enseignant de la matière : attendez sa réponse, elle vous reviendra."),
					 frappe.PermissionError)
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


@frappe.whitelist(methods=["POST"])
def transferer_enseignant(requete, enseignant=None, note=None):
	"""Le doyen / vice-doyen transfère la requête à l'enseignant de la matière pour avis (ex. réclamation de note).
	L'enseignant est celui de la matière (le premier, sauf choix explicite parmi les enseignants du cours)."""
	doc = frappe.get_doc("Requete Etudiant", requete)
	if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & ROLES_TRANSFERT_ENSEIGNANT):
		frappe.throw(_("Le transfert à l'enseignant est fait par le doyen ou le vice-doyen."), frappe.PermissionError)
	_exiger_traitement(doc)
	if doc.statut in STATUTS_FINAUX:
		frappe.throw(_("Cette requête est déjà traitée."))
	if not doc.teaching_unit:
		frappe.throw(_("Indiquez d'abord la matière concernée par la requête."))
	enseignants = enseignants_de_la_matiere(doc.teaching_unit)
	if not enseignants:
		frappe.throw(_("Aucun enseignant n'est affecté à cette matière."))
	enseignant = enseignant or enseignants[0]
	if enseignant not in enseignants:
		frappe.throw(_("{0} n'enseigne pas cette matière.").format(enseignant))
	ligne = _("{0} — {1} : {2} → {3} ({4}){5}").format(
		frappe.utils.format_datetime(now_datetime(), "dd/MM/yyyy HH:mm"), frappe.utils.get_fullname(),
		doc.destinataire or DECANAT, ENSEIGNANT, enseignant, f" — {note}" if note else "")
	doc.db_set({"destinataire_precedent": doc.destinataire or DECANAT, "destinataire": ENSEIGNANT,
				"enseignant": enseignant, "transfere_par": frappe.session.user, "statut": "En traitement",
				"historique_transferts": "\n".join(x for x in [doc.historique_transferts, ligne] if x)})
	from udshed.notifications import emettre
	from udshed.notifications.attentes import _user_enseignant

	emettre("requete_soumise", [_user_enseignant(enseignant)],
			_("Requête transférée pour avis ({0}) : {1}").format(doc.type_requete, doc.objet),
			frappe.utils.escape_html(note or doc.description or ""), reference=("Requete Etudiant", doc.name),
			cle=f"enseignant:{doc.name}:{enseignant}")
	return {"destinataire": ENSEIGNANT, "enseignant": enseignant}


@frappe.whitelist()
def droits_requete(requete):
	"""Actions possibles pour l'utilisateur sur la requête (l'écran les affiche, le serveur revérifie)."""
	doc = frappe.get_doc("Requete Etudiant", requete)
	if not peut_voir(doc):
		frappe.throw(_("Cette requête ne vous est pas adressée."), frappe.PermissionError)
	finale = doc.statut in STATUTS_FINAUX
	chez_enseignant = (doc.destinataire or "") == ENSEIGNANT
	traiter = not finale and not chez_enseignant and peut_traiter(doc)
	res = {
		"traiter": traiter,
		"transferer_enseignant": traiter and bool(doc.teaching_unit) and (
			frappe.session.user == "Administrator" or bool(set(frappe.get_roles()) & ROLES_TRANSFERT_ENSEIGNANT)),
		"repondre_enseignant": not finale and chez_enseignant and est_enseignant_consulte(doc),
		"enseignants": enseignants_de_la_matiere(doc.teaching_unit) if doc.teaching_unit else [],
		"composantes": [],
	}
	if res["repondre_enseignant"] and doc.type_requete == "Réclamation de note" and doc.teaching_unit:
		note = frappe.db.get_value("Session Examen Note", {"student": doc.student, "teaching_unit": doc.teaching_unit},
								   "name", order_by="modified desc")
		if note:
			from udshed.utils.correction_note import composantes_de_la_note

			res["composantes"] = composantes_de_la_note(note)["lignes"]
	return res


def enseignants_de_la_matiere(teaching_unit):
	return [e for e in frappe.get_all("Course Teacher Item", filters={"parent": teaching_unit, "parenttype": "Teaching Unit"},
									  pluck="enseignant", order_by="idx") if e]


@frappe.whitelist(methods=["POST"])
def repondre_enseignant(requete, reponse, lignes=None, motif_type=None):
	"""L'enseignant consulté répond ; pour une réclamation, il peut proposer la nouvelle note (Correction Note en
	attente). La requête revient au doyen / vice-doyen, qui applique la correction puis répond à l'étudiant."""
	doc = frappe.get_doc("Requete Etudiant", requete)
	if (doc.destinataire or "") != ENSEIGNANT or not est_enseignant_consulte(doc):
		frappe.throw(_("Cette requête ne vous a pas été transférée."), frappe.PermissionError)
	if not (reponse or "").strip():
		frappe.throw(_("Rédigez votre réponse."))
	lignes = frappe.parse_json(lignes) if isinstance(lignes, str) else lignes
	correction = None
	if lignes:
		from udshed.utils import correction_note

		note = frappe.db.get_value("Session Examen Note", {"student": doc.student, "teaching_unit": doc.teaching_unit},
								   "name", order_by="modified desc")
		if not note:
			frappe.throw(_("Aucune note trouvée pour cet étudiant dans cette matière."))
		res = correction_note.demander_correction(note, lignes, motif_type or "Réclamation de l'étudiant",
												  _("Requête {0} : {1}").format(doc.name, reponse))
		correction = res["name"]
	retour = doc.destinataire_precedent or "Doyen / Vice-doyen"
	valeurs = {"reponse_enseignant": reponse, "repondu_enseignant_le": now_datetime(), "destinataire": retour,
			   "statut": "En traitement"}
	if correction:
		valeurs["correction_note"] = correction
	doc.db_set(valeurs)
	destinataires = [doc.transfere_par] if doc.transfere_par else utilisateurs_destinataires(doc.student, retour)
	from udshed.notifications import emettre

	emettre("requete_soumise", destinataires, _("Réponse de l'enseignant à la requête : {0}").format(doc.objet),
			frappe.utils.escape_html(reponse) + (("<br>" + _("Correction de note proposée : {0}").format(correction))
												 if correction else ""),
			reference=("Requete Etudiant", doc.name), cle=f"retour-enseignant:{doc.name}:{correction or ''}")
	return {"destinataire": retour, "correction_note": correction}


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
