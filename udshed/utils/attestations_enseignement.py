# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Attestations d'enseignement sur demande, signées par le vice-doyen.

Circuit (« Demande Attestation Enseignement ») :
  1. l'enseignant demande son attestation depuis « Mes documents » : année complète, un semestre ou
     une période (dates), pour toutes ses filières ou une seule, avec un motif ;
  2. le service des partenariats vérifie et transmet au vice-doyen (ou refuse, motif à l'appui) ;
  3. le vice-doyen de la faculté signe (ou refuse) : l'attestation (modèle « Attestation
     d'enseignement ») est produite à son nom, avec sa signature et le cachet de la faculté s'ils sont
     déposés sur la fiche de la faculté, et un code de vérification (QR) ;
  4. l'enseignant la télécharge dans « Mes documents ».
La faculté signataire est celle de la filière demandée ; à défaut, celle de l'enseignant ; à défaut,
celle de ses enseignements de la période.
"""

import json

import frappe
from frappe import _
from frappe.utils import getdate, now_datetime, nowdate

from udshed.notifications import emettre
from udshed.utils import vacations

TYPE = "Attestation d'enseignement"
PARTENARIATS = "Responsable des partenariats"
OUVERTES = ("Demandée", "Transmise au vice-doyen")


def _roles():
	return set(frappe.get_roles())


def _gestion():
	return frappe.session.user == "Administrator" or bool(_roles() & {"System Manager", PARTENARIATS})


def _moi():
	from udshed.utils.acces import teacher_de

	t = teacher_de()
	if not t:
		frappe.throw(_("Aucune fiche enseignant n'est liée à votre compte."), frappe.PermissionError)
	return t


def _vice_doyen(faculte):
	return frappe.db.get_value("Faculty", faculte, "vice_doyen") if faculte else None


def _est_vice_doyen(doc):
	return frappe.session.user == "Administrator" or "System Manager" in _roles() or (
		bool(doc.faculte) and _vice_doyen(doc.faculte) == frappe.session.user)


def _user_enseignant(teacher):
	from udshed.notifications.attentes import _user_enseignant as u

	return u(teacher)


def _periode(doc):
	"""(periode, debut, fin) pour vacations.fiche."""
	if doc.portee == "Période":
		return None, doc.date_debut, doc.date_fin
	return doc.portee, None, None


def _fiche(doc):
	periode, debut, fin = _periode(doc)
	return vacations.fiche(doc.teacher, doc.academic_year, periode, debut, fin, filiere=doc.filiere or None)


def _faculte(doc):
	if doc.filiere:
		return frappe.db.get_value("Field of study", doc.filiere, "faculte")
	propre = frappe.db.get_value("Teacher", doc.teacher, "faculte")
	if propre:
		return propre
	from udshed.insight import moteur

	d = moteur.Donnees(doc.academic_year)
	facultes = {}
	for tu, aff in d.affectations.items():
		if any(e == doc.teacher for e, _t in aff) and tu in d.cours:
			for cl in d.cours[tu]["classes"]:
				fac = d.classes[cl]["faculte"]
				facultes[fac] = facultes.get(fac, 0) + 1
	return max(facultes, key=facultes.get) if facultes else None


def valider(doc):
	doc.nom_enseignant = frappe.db.get_value("Teacher", doc.teacher, "full_name") or doc.teacher
	doc.date_demande = doc.date_demande or nowdate()
	if doc.portee == "Période":
		if not (doc.date_debut and doc.date_fin):
			frappe.throw(_("Indiquez les dates de début et de fin de la période."))
		if getdate(doc.date_fin) < getdate(doc.date_debut):
			frappe.throw(_("La fin de la période précède son début."))
	else:
		doc.date_debut = doc.date_fin = None
	if not doc.faculte:
		doc.faculte = _faculte(doc)


def libelle_portee(doc):
	if doc.portee == "Période":
		return _("du {0} au {1}").format(frappe.utils.format_date(doc.date_debut), frappe.utils.format_date(doc.date_fin))
	return _(doc.portee)


# ---------------------------------------------------------------------- #
#  Enseignant
# ---------------------------------------------------------------------- #
@frappe.whitelist()
def demander(portee="Année complète", academic_year=None, date_debut=None, date_fin=None, filiere=None, motif=None):
	from udshed.utils.session_academique import annee_session

	teacher = _moi()
	annee = academic_year or annee_session()
	if portee not in ("Année complète", "Semestre 1", "Semestre 2", "Période"):
		frappe.throw(_("Période invalide."))
	doc = frappe.get_doc({"doctype": "Demande Attestation Enseignement", "teacher": teacher, "academic_year": annee,
						  "portee": portee, "date_debut": date_debut or None, "date_fin": date_fin or None,
						  "filiere": filiere or None, "motif": (motif or "").strip(), "statut": "Demandée"})
	valider(doc)
	if not _fiche(doc).lignes:
		frappe.throw(_("Aucun enseignement ne vous est affecté pour cette période{0}.").format(
			_(" dans cette filière") if filiere else ""))
	filtres = {"teacher": teacher, "academic_year": annee, "portee": portee, "filiere": filiere or ["is", "not set"],
			   "statut": ["in", list(OUVERTES)]}
	if portee == "Période":
		filtres.update(date_debut=doc.date_debut, date_fin=doc.date_fin)
	if frappe.db.exists("Demande Attestation Enseignement", filtres):
		frappe.throw(_("Une demande identique est déjà en cours."))
	doc.insert(ignore_permissions=True)
	from udshed.utils import perimetre

	emettre("attestation_enseignement_demande", perimetre.destinataires((PARTENARIATS,)),
			_("Demande d'attestation d'enseignement : {0}").format(doc.nom_enseignant),
			_("{0} — {1}{2}").format(annee, libelle_portee(doc), f" — {doc.filiere}" if doc.filiere else ""),
			reference=("Demande Attestation Enseignement", doc.name),
			lien=f"/app/demande-attestation-enseignement/{doc.name}", cle=doc.name)
	return {"name": doc.name}


@frappe.whitelist()
def mes_demandes():
	from udshed.utils.acces import teacher_de

	teacher = teacher_de()
	if not teacher:
		return []
	res = frappe.get_all("Demande Attestation Enseignement", filters={"teacher": teacher},
						 fields=["name", "academic_year", "portee", "date_debut", "date_fin", "filiere", "statut",
								 "date_demande", "motif_refus", "document"], order_by="creation desc", limit=20)
	for r in res:
		r.libelle = libelle_portee(frappe._dict(r))
		r.filiere_libelle = frappe.db.get_value("Field of study", r.filiere, "name_of_field") if r.filiere else ""
	return res


@frappe.whitelist()
def mes_filieres(academic_year=None):
	"""Filières où l'enseignant intervient (choix de la demande)."""
	from udshed.insight import moteur
	from udshed.utils.session_academique import annee_session

	teacher = _moi()
	d = moteur.Donnees(academic_year or annee_session())
	filieres = {}
	for tu, aff in d.affectations.items():
		if any(e == teacher for e, _t in aff) and tu in d.cours:
			for cl in d.classes_du_groupe(tu):
				filieres[cl[0]] = d.classes[cl]["filiere_libelle"]
	return [{"value": k, "label": v} for k, v in sorted(filieres.items(), key=lambda x: x[1])]


# ---------------------------------------------------------------------- #
#  Service des partenariats, vice-doyen
# ---------------------------------------------------------------------- #
@frappe.whitelist()
def transmettre(demande, commentaire=None):
	if not _gestion():
		frappe.throw(_("Action réservée au service des partenariats enseignants."), frappe.PermissionError)
	doc = frappe.get_doc("Demande Attestation Enseignement", demande)
	if doc.statut != "Demandée":
		frappe.throw(_("Cette demande n'est plus à transmettre."))
	doc.faculte = doc.faculte or _faculte(doc)
	vd = _vice_doyen(doc.faculte)
	if not vd:
		frappe.throw(_("Aucun vice-doyen n'est renseigné pour la faculté {0} (fiche de la faculté).").format(
			doc.faculte or _("(inconnue)")))
	doc.db_set({"statut": "Transmise au vice-doyen", "faculte": doc.faculte, "transmise_par": frappe.session.user,
				"transmise_le": now_datetime(), "commentaire_service": (commentaire or "").strip()})
	emettre("attestation_enseignement_a_signer", [vd], _("Attestation d'enseignement à signer : {0}").format(doc.nom_enseignant),
			_("{0} — {1}").format(doc.academic_year, libelle_portee(doc)),
			reference=("Demande Attestation Enseignement", doc.name),
			lien=f"/app/demande-attestation-enseignement/{doc.name}", cle=f"signer:{doc.name}")
	return {"statut": doc.statut}


@frappe.whitelist()
def refuser(demande, motif):
	doc = frappe.get_doc("Demande Attestation Enseignement", demande)
	if doc.statut == "Demandée":
		if not _gestion():
			frappe.throw(_("Action réservée au service des partenariats enseignants."), frappe.PermissionError)
	elif doc.statut == "Transmise au vice-doyen":
		if not _est_vice_doyen(doc):
			frappe.throw(_("Seul le vice-doyen de la faculté peut refuser cette attestation."), frappe.PermissionError)
	else:
		frappe.throw(_("Cette demande est déjà traitée."))
	if not (motif or "").strip():
		frappe.throw(_("Indiquez le motif du refus."))
	doc.db_set({"statut": "Refusée", "motif_refus": motif.strip()})
	emettre("attestation_enseignement_decision", [_user_enseignant(doc.teacher)],
			_("Votre demande d'attestation d'enseignement est refusée"), frappe.utils.escape_html(motif),
			lien="/app/mes-documents-enseignant", reference=("Demande Attestation Enseignement", doc.name),
			cle=f"refus:{doc.name}")
	return {"statut": "Refusée"}


@frappe.whitelist()
def signer(demande):
	"""Signature du vice-doyen : l'attestation est produite et tracée (code vérifiable)."""
	from udshed.api.documents_enseignant import _code
	from udshed.utils import actes as moteur

	doc = frappe.get_doc("Demande Attestation Enseignement", demande)
	if doc.statut != "Transmise au vice-doyen":
		frappe.throw(_("Cette demande n'attend pas de signature."))
	if not _est_vice_doyen(doc):
		frappe.throw(_("Seul le vice-doyen de la faculté signe cette attestation."), frappe.PermissionError)
	nom = moteur.modele_par_defaut(TYPE)
	if not nom:
		frappe.throw(_("Aucun modèle actif pour « {0} ».").format(TYPE))
	m = frappe.get_cached_doc("Modele Acte", nom)
	periode, _debut, _fin = _periode(doc)
	piece = frappe.get_doc({
		"doctype": "Document Enseignant", "teacher": doc.teacher, "modele": m.name, "type_document": TYPE,
		"academic_year": doc.academic_year, "periode": libelle_portee(doc), "filiere": doc.filiere or None,
		"demande_attestation": doc.name, "code_verification": _code(), "genere_par": frappe.session.user,
		"genere_le": now_datetime(), "signe_electroniquement": 1,
	}).insert(ignore_permissions=True)
	doc.db_set({"statut": "Signée", "signe_par": frappe.session.user, "signe_le": now_datetime(), "document": piece.name})
	ctx = moteur.contexte_enseignant(doc.teacher, modele_signe(doc), piece, params_document(doc))
	piece.db_set("donnees", json.dumps({"enseignant": ctx["enseignant"], "annee": doc.academic_year, "type": TYPE,
										"etablissement": {"nom": ctx["etablissement"].get("nom")},
										"signataire": ctx["signataire"]}, ensure_ascii=False, default=str),
				 update_modified=False)
	emettre("attestation_enseignement_decision", [_user_enseignant(doc.teacher)],
			_("Votre attestation d'enseignement est signée"),
			_("Téléchargez-la dans « Mes documents »."), lien="/app/mes-documents-enseignant",
			reference=("Demande Attestation Enseignement", doc.name), cle=f"signee:{doc.name}")
	return {"statut": "Signée", "document": piece.name}


def params_document(doc):
	periode, debut, fin = _periode(doc)
	return {"academic_year": doc.academic_year, "periode": periode, "debut": debut, "fin": fin,
			"filiere": doc.filiere or None}


def modele_signe(doc):
	"""Modèle de l'attestation au nom du vice-doyen signataire (signature, cachet de la faculté)."""
	from udshed.utils import actes as moteur

	m = frappe.get_doc("Modele Acte", moteur.modele_par_defaut(TYPE))
	fac = frappe.db.get_value("Faculty", doc.faculte, ["faculty_name", "signature_vice_doyen", "cachet_faculte"],
							  as_dict=True) if doc.faculte else None
	signataire = doc.signe_par or _vice_doyen(doc.faculte)
	m.signataire_titre = _("Le Vice-Doyen de la {0}").format(fac.faculty_name) if fac and fac.faculty_name \
		else _("Le Vice-Doyen")
	m.signataire_nom = frappe.utils.get_fullname(signataire) if signataire else ""
	# Signature électronique : celle du vice-doyen (fiche faculté) ; jamais celle d'un autre signataire.
	m.image_signature = (fac.signature_vice_doyen if fac else None) or None
	m.image_cachet = (fac.cachet_faculte if fac else None) or m.image_cachet
	return m


@frappe.whitelist()
def telecharger(demande, format="pdf"):
	from udshed.api.documents_enseignant import _repondre
	from udshed.utils import actes as moteur
	from udshed.utils import documents_word

	doc = frappe.get_doc("Demande Attestation Enseignement", demande)
	proprietaire = doc.teacher == _moi_ou_rien()
	if not (proprietaire or _gestion() or _est_vice_doyen(doc)):
		frappe.throw(_("Accès refusé."), frappe.PermissionError)
	if doc.statut != "Signée" or not doc.document:
		frappe.throw(_("L'attestation n'est pas encore signée."))
	piece = frappe.get_doc("Document Enseignant", doc.document)
	m = modele_signe(doc)
	nom = f"Attestation-enseignement-{doc.nom_enseignant or doc.teacher}-{doc.academic_year}".replace(" ", "_")
	if format == "docx":
		_repondre(documents_word.docx(m, doc.teacher, piece, params=params_document(doc)), nom + ".docx",
				  "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
	else:
		_repondre(moteur.pdf(m, doc.teacher, piece, signer=True, params=params_document(doc)), nom + ".pdf",
				  "application/pdf")


@frappe.whitelist()
def apercu(demande):
	"""Aperçu (non signé, non tracé) de l'attestation demandée : pour le service et le vice-doyen."""
	from udshed.utils import actes as moteur

	doc = frappe.get_doc("Demande Attestation Enseignement", demande)
	if not (_gestion() or _est_vice_doyen(doc) or doc.teacher == _moi_ou_rien()):
		frappe.throw(_("Accès refusé."), frappe.PermissionError)
	frappe.response["filename"] = f"apercu-attestation-{doc.name}.pdf"
	frappe.response["filecontent"] = moteur.pdf(modele_signe(doc), doc.teacher, None, signer=False,
												params=params_document(doc))
	frappe.response["type"] = "pdf"


def _moi_ou_rien():
	from udshed.utils.acces import teacher_de

	return teacher_de()
