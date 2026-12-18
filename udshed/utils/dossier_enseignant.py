# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Dossier des enseignants : pièces déposées en ligne, renouvellement annuel du dossier de vacation,
contrôle des affectations et avis des enseignants permanents sur les candidatures.

- Pièces (« Piece Enseignant ») : CV, lettre de motivation, diplômes, thèse, pièce d'identité, RIB…
  L'enseignant les dépose depuis « Mes documents » ; le responsable des partenariats les valide ou
  les rejette. Les pièces exigées (et celles à renouveler chaque année) se règlent dans les réglages.
- Renouvellement : en début d'année, le vacataire renouvelle son dossier (pièces de l'année à jour) :
  une convention de vacation « Demandée » est créée et le responsable des partenariats est prévenu.
- Affectation : un vacataire ne reçoit un cours d'une année que s'il a une convention de cette année
  (demandée, en préparation, envoyée ou signée), sauf si le réglage « Autoriser l'affectation et la
  programmation d'un vacataire sans convention signée » est coché (le responsable des partenariats est
  alors prévenu). Sans convention signée, le responsable est prévenu dans tous les cas.
- Avis : un enseignant permanent consulte les candidatures des filières de sa faculté et donne un avis
  (favorable, réservé, défavorable) que la scolarité voit dans la consultation des candidatures.
"""

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from udshed.notifications import emettre
from udshed.modules import si_module

ROLES_GESTION = {"System Manager", "Responsable des partenariats"}
# (pièce, obligatoire, à renouveler chaque année, vacataires seulement)
DEFAUTS = [
	("CV", 1, 1, 0),
	("Lettre de motivation", 1, 1, 1),
	("Diplôme", 1, 0, 0),
	("Pièce d'identité", 1, 0, 0),
	("Relevé d'identité bancaire", 1, 0, 1),
	("Thèse", 0, 0, 0),
]
STATUTS_CONVENTION_ACTIFS = ("Demandée", "Brouillon", "Envoyée à l'enseignant", "Signée")


def _teacher_de(user=None):
	from udshed import perimetre_hooks

	return perimetre_hooks._teacher_de(user or frappe.session.user)


def _moi():
	teacher = _teacher_de()
	if not teacher:
		frappe.throw(_("Aucune fiche enseignant n'est liée à votre compte."), frappe.PermissionError)
	return frappe.get_doc("Teacher", teacher)


def exigences(status):
	lignes = []
	try:
		lignes = [(r.type_piece, cint(r.obligatoire), cint(r.annuelle), cint(r.vacataires_seulement))
				  for r in frappe.get_single("Udshed Setting").get("pieces_enseignant") or []]
	except Exception:
		pass
	vacataire = status == "Vacataire"
	return [{"piece": p, "obligatoire": o, "annuelle": a} for p, o, a, v in (lignes or DEFAUTS) if vacataire or not v]


def etat(teacher, academic_year):
	"""Pièces exigées et leur état pour l'année ; obligatoires manquantes ; convention de l'année."""
	t = frappe.db.get_value("Teacher", teacher, ["status", "full_name"], as_dict=True) or {}
	pieces = frappe.get_all("Piece Enseignant", filters={"teacher": teacher},
							fields=["name", "type_piece", "libelle", "fichier", "academic_year", "statut", "commentaire",
									"creation"], order_by="creation desc")
	lignes = []
	for e in exigences(t.get("status")):
		candidates = [p for p in pieces if p.type_piece == e["piece"] and p.statut != "Rejetée"
					  and (not e["annuelle"] or p.academic_year == academic_year)]
		p = candidates[0] if candidates else None
		rejetee = next((x for x in pieces if x.type_piece == e["piece"] and x.statut == "Rejetée"), None) if not p else None
		lignes.append({**e, "statut": p.statut if p else ("Rejetée" if rejetee else "Manquante"),
					   "commentaire": (rejetee.commentaire if rejetee else "") or ""})
	convention = frappe.db.get_value("Convention Vacation", {"teacher": teacher, "academic_year": academic_year},
									 ["name", "statut", "date_demande"], as_dict=True)
	return {"status": t.get("status"), "exigences": lignes, "pieces": pieces, "convention": convention,
			"manquantes": [l["piece"] for l in lignes if l["obligatoire"] and l["statut"] in ("Manquante", "Rejetée")]}


def valider_piece(doc):
	if doc.has_value_changed("statut") and doc.statut in ("Validée", "Rejetée"):
		doc.controle_par, doc.controle_le = frappe.session.user, now_datetime()


# ---------------------------------------------------------------------- #
#  Enseignant
# ---------------------------------------------------------------------- #
@frappe.whitelist()
def mon_dossier(academic_year=None):
	from udshed.utils.session_academique import annee_session

	t = _moi()
	annee = academic_year or annee_session()
	return {"teacher": t.name, "nom": t.full_name, "statut": t.status, "annee": annee, **etat(t.name, annee),
			"types": [x for x in (frappe.get_meta("Piece Enseignant").get_field("type_piece").options or "").split("\n") if x]}


@frappe.whitelist()
def deposer_piece(type_piece, file_url, libelle=None, academic_year=None):
	t = _moi()
	fichier = frappe.db.get_value("File", {"file_url": file_url}, ["name", "owner", "attached_to_doctype"], as_dict=True)
	if not fichier or (fichier.owner != frappe.session.user and frappe.session.user != "Administrator"):
		frappe.throw(_("Fichier introuvable."), frappe.PermissionError)
	doc = frappe.get_doc({"doctype": "Piece Enseignant", "teacher": t.name, "type_piece": type_piece,
						  "libelle": libelle or "", "fichier": file_url, "academic_year": academic_year or None,
						  "statut": "Déposée"})
	doc.insert(ignore_permissions=True)
	frappe.db.set_value("File", fichier.name, {"attached_to_doctype": "Piece Enseignant", "attached_to_name": doc.name})
	return {"name": doc.name}


@frappe.whitelist()
def retirer_piece(piece):
	t = _moi()
	doc = frappe.get_doc("Piece Enseignant", piece)
	if doc.teacher != t.name:
		frappe.throw(_("Accès refusé."), frappe.PermissionError)
	if doc.statut == "Validée":
		frappe.throw(_("Une pièce validée ne peut plus être retirée."))
	frappe.delete_doc("Piece Enseignant", piece, ignore_permissions=True)
	return True


@frappe.whitelist()
def renouveler(academic_year=None):
	"""Le vacataire renouvelle son dossier de l'année : convention « Demandée » + responsable prévenu."""
	from udshed.utils.session_academique import annee_session

	t = _moi()
	annee = academic_year or annee_session()
	e = etat(t.name, annee)
	if e["manquantes"]:
		frappe.throw(_("Complétez d'abord votre dossier : {0}.").format(", ".join(e["manquantes"])),
					 title=_("Dossier incomplet"))
	if e["convention"]:
		if e["convention"].statut == "Résiliée":
			frappe.throw(_("Votre convention de {0} a été résiliée : contactez le responsable des partenariats.").format(annee))
		return {"convention": e["convention"].name, "statut": e["convention"].statut}
	conv = frappe.get_doc({"doctype": "Convention Vacation", "teacher": t.name, "academic_year": annee,
						   "statut": "Demandée", "date_demande": frappe.utils.nowdate()})
	conv.insert(ignore_permissions=True)
	from udshed.utils import perimetre

	emettre("vacation_renouvellement", perimetre.destinataires(("Responsable des partenariats",)),
			_("Renouvellement du dossier de vacation : {0} ({1})").format(t.full_name, annee),
			_("Le dossier est complet ; la convention est à préparer."), reference=("Convention Vacation", conv.name),
			cle=conv.name)
	return {"convention": conv.name, "statut": conv.statut}


# ---------------------------------------------------------------------- #
#  Responsable des partenariats
# ---------------------------------------------------------------------- #
@frappe.whitelist()
def controler_piece(piece, statut, commentaire=None):
	if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & ROLES_GESTION):
		frappe.throw(_("Réservé au responsable des partenariats."), frappe.PermissionError)
	if statut not in ("Validée", "Rejetée"):
		frappe.throw(_("Statut invalide."))
	doc = frappe.get_doc("Piece Enseignant", piece)
	doc.statut, doc.commentaire = statut, commentaire or doc.commentaire
	doc.save(ignore_permissions=True)
	if statut == "Rejetée":
		from udshed.notifications.attentes import _user_enseignant

		emettre("piece_enseignant_rejetee", [_user_enseignant(doc.teacher)],
				_("Pièce à fournir à nouveau : {0}").format(doc.type_piece), frappe.utils.escape_html(commentaire or ""),
				lien="/app/mes-documents-enseignant", reference=("Piece Enseignant", doc.name), cle=f"{doc.name}:rejet")
	return {"statut": statut}


def sans_convention_autorise():
	"""Réglage « Autoriser l'affectation et la programmation d'un vacataire sans convention signée » (décoché par
	défaut)."""
	return bool(cint(frappe.db.get_single_value("Udshed Setting", "autoriser_vacataire_sans_convention")))


@si_module("partenariats")
def controler_affectations(doc, method=None):
	"""Hook « validate » du cours de l'année : un vacataire nouvellement affecté doit avoir renouvelé son dossier de
	l'année (convention non résiliée). Si le réglage l'autorise (lenteurs administratives), il est affecté — et donc
	programmable — même sans convention signée : le responsable des partenariats est prévenu pour régulariser."""
	if not doc.academic_year:
		return
	avant = doc.get_doc_before_save()
	anciens = {r.enseignant for r in (avant.get("table_enseignant") if avant else [])}
	sans_dossier, non_signes = [], []
	for r in doc.get("table_enseignant") or []:
		if not r.enseignant or r.enseignant in anciens:
			continue
		if frappe.db.get_value("Teacher", r.enseignant, "status") != "Vacataire":
			continue
		statut = frappe.db.get_value("Convention Vacation", {"teacher": r.enseignant, "academic_year": doc.academic_year,
															 "statut": ["in", list(STATUTS_CONVENTION_ACTIFS)]}, "statut",
									 order_by="creation desc")
		if statut == "Signée":
			continue
		nom = frappe.db.get_value("Teacher", r.enseignant, "full_name") or r.enseignant
		(non_signes if statut else sans_dossier).append((r.enseignant, nom))
	if sans_dossier and not sans_convention_autorise():
		frappe.throw(_("Vacataire(s) sans dossier renouvelé pour {0} : {1}. Le vacataire renouvelle son dossier depuis "
					   "« Mes documents », ou le responsable des partenariats crée sa convention de l'année. Pour "
					   "affecter malgré tout, cochez dans les Réglages « Autoriser l'affectation et la programmation "
					   "d'un vacataire sans convention signée ».").format(
			doc.academic_year, ", ".join(sorted({n for _t, n in sans_dossier}))), title=_("Dossier de vacation"))
	if sans_dossier or non_signes:
		_prevenir_convention_a_regulariser(doc, sans_dossier + non_signes)


def _prevenir_convention_a_regulariser(doc, enseignants):
	"""Vacataire affecté sans convention signée : le responsable des partenariats est prévenu (une fois par
	enseignant et par cours), l'utilisateur voit une alerte non bloquante."""
	noms = ", ".join(sorted({n for _t, n in enseignants}))
	frappe.msgprint(_("Affecté sans convention signée pour {0} : {1}. Le responsable des partenariats est prévenu.").format(
		doc.academic_year, noms), indicator="orange", alert=True)
	try:
		from udshed.utils import perimetre

		destinataires = perimetre.destinataires(("Responsable des partenariats",))
		intitule = doc.get("intitule_cours") or doc.name
		for teacher, nom in enseignants:
			emettre("vacation_sans_convention", destinataires,
					_("Convention à régulariser : {0} ({1})").format(nom, doc.academic_year),
					_("{0} a été affecté(e) au cours {1} sans convention de vacation signée pour {2}.").format(
						nom, intitule, doc.academic_year),
					reference=("Teacher", teacher), cle=f"sans-convention:{teacher}:{doc.name}")
	except Exception:
		frappe.log_error(frappe.get_traceback(), "Vacataire sans convention : notification")


# ---------------------------------------------------------------------- #
#  Avis des enseignants permanents sur les candidatures
# ---------------------------------------------------------------------- #
STATUTS_AVIS = ("En attente", "Dossier en cours d'examen", "Autorisé à concourir", "Liste d'attente")


def _permanent():
	teacher = _teacher_de()
	t = frappe.db.get_value("Teacher", teacher, ["name", "status", "faculte", "full_name"], as_dict=True) if teacher else None
	if not t or t.status != "Permanent" or not t.faculte:
		frappe.throw(_("Les avis sur les candidatures sont donnés par les enseignants permanents rattachés à une faculté."),
					 frappe.PermissionError)
	return t


def _candidature_visible(t, candidature):
	c = frappe.get_doc("Session Inscription Candidate", candidature)
	if frappe.db.get_value("Field of study", c.filiere, "faculte") != t.faculte:
		frappe.throw(_("Cette candidature ne relève pas de votre faculté."), frappe.PermissionError)
	return c


@frappe.whitelist()
def candidatures_a_aviser():
	t = _permanent()
	filieres = frappe.get_all("Field of study", filters={"faculte": t.faculte}, pluck="name")
	mes_avis = {a.candidature: a.avis for a in frappe.get_all("Avis Candidature", filters={"teacher": t.name},
																fields=["candidature", "avis"])}
	res = []
	for c in frappe.get_all("Session Inscription Candidate",
							filters={"filiere": ["in", filieres or [""]], "candidature_status": ["in", list(STATUTS_AVIS)]},
							fields=["name", "full_name", "filiere", "niveau", "candidature_status", "creation"],
							order_by="creation desc", limit=300):
		res.append({**c, "filiere_label": frappe.db.get_value("Field of study", c.filiere, "name_of_field") or c.filiere,
					"mon_avis": mes_avis.get(c.name)})
	return {"faculte": frappe.db.get_value("Faculty", t.faculte, "faculty_name") or t.faculte, "candidatures": res}


@frappe.whitelist()
def detail_candidature(candidature):
	from udshed.utils import pieces_candidature

	t = _permanent()
	c = _candidature_visible(t, candidature)
	dossier = pieces_candidature.etat(c)
	mon_avis = frappe.db.get_value("Avis Candidature", {"candidature": c.name, "teacher": t.name},
								   ["avis", "commentaire"], as_dict=True)
	return {
		"name": c.name, "nom": c.full_name, "sexe": c.sexe, "naissance": frappe.utils.format_date(c.birthdate) if c.birthdate else "",
		"filiere": frappe.db.get_value("Field of study", c.filiere, "name_of_field") or c.filiere, "niveau": c.niveau,
		"statut": c.candidature_status,
		"choix": [{"choix": r.choix, "filiere": frappe.db.get_value("Field of study", r.filiere, "name_of_field") or r.filiere,
				   "niveau": r.niveau} for r in c.get("choix_de_formation") or []],
		"diplomes": [{"diplome": r.diplome, "annee": r.year, "serie": r.serie__field_of_study, "mention": r.mention}
					 for r in c.get("diplome_formation") or []],
		"pieces": [{"piece": p["piece"], "statut": p["statut"], "index": i} for i, p in enumerate(dossier["pieces"]) if p["fichier"]],
		"mon_avis": mon_avis,
	}


@frappe.whitelist()
def fichier_candidature(candidature, index):
	"""Pièce d'une candidature, servie à l'enseignant permanent de la faculté (fichiers privés)."""
	from udshed.utils import pieces_candidature

	t = _permanent()
	c = _candidature_visible(t, candidature)
	pieces = pieces_candidature.etat(c)["pieces"]
	i = cint(index)
	p = pieces[i] if 0 <= i < len(pieces) else None
	if not p or not p["fichier"]:
		frappe.throw(_("Pièce introuvable."))
	f = frappe.get_doc("File", {"file_url": p["fichier"]})
	frappe.response["filename"] = f.file_name
	frappe.response["filecontent"] = f.get_content()
	frappe.response["type"] = "download"
	frappe.response["display_content_as"] = "inline"


@frappe.whitelist()
def donner_avis_candidature(candidature, avis, commentaire=None):
	t = _permanent()
	c = _candidature_visible(t, candidature)
	if avis not in ("Favorable", "Réservé", "Défavorable"):
		frappe.throw(_("Avis invalide."))
	if c.candidature_status not in STATUTS_AVIS:
		frappe.throw(_("La décision est déjà prise pour cette candidature."))
	nom = frappe.db.get_value("Avis Candidature", {"candidature": c.name, "teacher": t.name}, "name")
	doc = frappe.get_doc("Avis Candidature", nom) if nom else frappe.new_doc("Avis Candidature")
	doc.update({"candidature": c.name, "teacher": t.name, "avis": avis, "commentaire": commentaire or "",
				"date_avis": now_datetime()})
	doc.save(ignore_permissions=True)
	from udshed.notifications.attentes import coordination, scolarite

	emettre("candidature_avis", coordination(c.filiere) + scolarite(c.filiere),
			_("Avis {0} de {1} sur la candidature de {2}").format(avis.lower(), t.full_name, c.full_name),
			frappe.utils.escape_html(commentaire or ""), reference=("Session Inscription Candidate", c.name),
			cle=f"{doc.name}:{avis}")
	return {"name": doc.name}
