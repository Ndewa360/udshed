# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Moratoires sur les frais de scolarité (DocType « Demande Moratoire »).

Circuit
  1. L'étudiant demande un moratoire depuis son espace (« Mes frais ») : échéance concernée (ou toutes
     celles de l'année), montant, nouvelle échéance souhaitée, motif, pièce justificative.
  2. Le comptable donne un avis (favorable, réservé, défavorable) — facultatif.
  3. Le Recteur ou le Vice-Recteur décide : accordé (nouvelle échéance, montant) ou refusé.
     Accordé : les échéances concernées ne sont plus « En retard » ni bloquantes jusqu'à la nouvelle date.
  4. Chaque jour : rappel à l'étudiant 3 jours avant la fin du moratoire ; à la date, le moratoire est
     « Respecté » (tout est payé) ou « Non respecté » (le service financier est prévenu, le blocage reprend).
La décision est un document du modèle « Décision de moratoire » (éditeur de modèles), téléchargeable par
l'étudiant et par le service financier.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, now_datetime, nowdate

from udshed.notifications import emettre
from udshed.modules import si_module

DAA = "Directeur des Affaires Académiques"
ROLES_DECISION = {"Recteur", "Vice-Recteur", "System Manager"}
ROLES_AVIS = {"Comptable", "System Manager"}
ROLES_LECTURE = ROLES_DECISION | ROLES_AVIS | {"Registration Manager", DAA}
OUVERTS = ("Demandée", "En étude")


def _roles():
	return set(frappe.get_roles())


def _exiger(roles, message):
	if frappe.session.user != "Administrator" and not (_roles() & roles):
		frappe.throw(message, frappe.PermissionError)


def _echeances(doc):
	"""Échéances concernées : celle de la demande, sinon toutes les non soldées de l'année."""
	if doc.echeance:
		return [doc.echeance]
	return frappe.get_all("Echeance Etudiant", filters={"student": doc.student, "academic_year": doc.academic_year,
														"statut": ["in", ["À payer", "En retard"]], "exoneree": 0},
						  pluck="name")


def _reste(noms):
	return flt(sum(frappe.get_all("Echeance Etudiant", filters={"name": ["in", noms or [""]]}, pluck="reste")))


def valider(doc):
	if doc.echeance:
		e = frappe.db.get_value("Echeance Etudiant", doc.echeance, ["student", "academic_year"], as_dict=True)
		if not e or e.student != doc.student:
			frappe.throw(_("Cette échéance n'appartient pas à cet étudiant."))
		doc.academic_year = doc.academic_year or e.academic_year
	if flt(doc.montant) <= 0:
		frappe.throw(_("Indiquez le montant du moratoire."))
	if doc.is_new():
		doc.reste_du = _reste(_echeances(doc))
		if not doc.reste_du:
			frappe.throw(_("Aucune somme n'est due sur ces frais : un moratoire n'a pas d'objet."))
		if getdate(doc.date_souhaitee) <= getdate(nowdate()):
			frappe.throw(_("La nouvelle échéance souhaitée doit être postérieure à aujourd'hui."))
	if flt(doc.montant) - flt(doc.reste_du) > 0.005:
		frappe.throw(_("Le montant du moratoire dépasse le reste dû ({0}).").format(
			frappe.format(doc.reste_du, {"fieldtype": "Currency"})))


def _notifier_decideurs(doc):
	from udshed.utils import perimetre

	nom = doc.nom_etudiant or doc.student
	emettre("moratoire_demande", perimetre.destinataires(("Comptable", "Recteur", "Vice-Recteur")),
			_("Demande de moratoire : {0} — {1}").format(nom, frappe.format(doc.montant, {"fieldtype": "Currency"})),
			frappe.utils.escape_html(doc.motif or ""), reference=("Demande Moratoire", doc.name), cle=doc.name)


def _etudiant(student):
	s = frappe.db.get_value("Student", student, ["utilisateur", "email", "phone"], as_dict=True) or {}
	return {"user": s.get("utilisateur"), "email": s.get("email"), "phone": s.get("phone")}


# ---------------------------------------------------------------------- #
#  Étudiant
# ---------------------------------------------------------------------- #
@frappe.whitelist()
def mes_moratoires():
	from udshed.api.etudiant import _mon_etudiant

	s = _mon_etudiant()
	return frappe.get_all("Demande Moratoire", filters={"student": s.name},
						  fields=["name", "academic_year", "echeance", "montant", "date_souhaitee", "statut",
								  "date_moratoire", "montant_accorde", "motif_decision", "date_demande"],
						  order_by="creation desc")


@frappe.whitelist()
def demander(montant, date_souhaitee, motif, echeance=None, academic_year=None, piece_justificative=None):
	from udshed.api.etudiant import _mon_etudiant

	s = _mon_etudiant()
	if echeance:
		academic_year = frappe.db.get_value("Echeance Etudiant", echeance, "academic_year")
	if not academic_year:
		frappe.throw(_("Indiquez l'année ou l'échéance concernée."))
	filtres = {"student": s.name, "statut": ["in", list(OUVERTS)], "academic_year": academic_year}
	if echeance:
		filtres["echeance"] = echeance
	if frappe.db.exists("Demande Moratoire", filtres):
		frappe.throw(_("Une demande de moratoire est déjà en cours pour ces frais."))
	doc = frappe.get_doc({"doctype": "Demande Moratoire", "student": s.name, "academic_year": academic_year,
						  "echeance": echeance or None, "montant": flt(montant), "date_souhaitee": date_souhaitee,
						  "motif": motif, "piece_justificative": piece_justificative or None, "statut": "Demandée"})
	doc.insert(ignore_permissions=True)
	_notifier_decideurs(doc)
	return {"name": doc.name}


# ---------------------------------------------------------------------- #
#  Service financier et Rectorat
# ---------------------------------------------------------------------- #
@frappe.whitelist()
def donner_avis(demande, avis, commentaire=None):
	_exiger(ROLES_AVIS, _("L'avis est donné par le service financier."))
	if avis not in ("Favorable", "Réservé", "Défavorable"):
		frappe.throw(_("Avis invalide."))
	doc = frappe.get_doc("Demande Moratoire", demande)
	if doc.statut not in OUVERTS:
		frappe.throw(_("Cette demande est déjà décidée."))
	doc.db_set({"avis_comptable": avis, "commentaire_comptable": commentaire or "", "avis_par": frappe.session.user,
				"avis_le": now_datetime(), "statut": "En étude"})
	from udshed.utils import perimetre

	emettre("moratoire_demande", perimetre.destinataires(("Recteur", "Vice-Recteur")),
			_("Moratoire {0} : avis {1} du service financier").format(doc.nom_etudiant or doc.student, avis),
			frappe.utils.escape_html(commentaire or ""), reference=("Demande Moratoire", doc.name),
			cle=f"avis:{doc.name}")
	return {"statut": "En étude"}


@frappe.whitelist()
def decider(demande, decision, date_moratoire=None, montant_accorde=None, motif=None):
	_exiger(ROLES_DECISION, _("Le moratoire est accordé par le Recteur ou le Vice-Recteur."))
	if decision not in ("Accordée", "Refusée"):
		frappe.throw(_("Décision invalide."))
	doc = frappe.get_doc("Demande Moratoire", demande)
	if doc.statut not in OUVERTS:
		frappe.throw(_("Cette demande est déjà décidée."))
	valeurs = {"statut": decision, "decide_par": frappe.session.user, "date_decision": nowdate(),
			   "motif_decision": motif or "", "code_verification": frappe.generate_hash(length=10).upper()}
	if decision == "Accordée":
		if not date_moratoire or getdate(date_moratoire) <= getdate(nowdate()):
			frappe.throw(_("La nouvelle échéance doit être postérieure à aujourd'hui."))
		valeurs.update(date_moratoire=date_moratoire, montant_accorde=flt(montant_accorde) or flt(doc.montant))
	elif not (motif or "").strip():
		frappe.throw(_("Indiquez le motif du refus."))
	doc.db_set(valeurs)
	if decision == "Accordée":
		appliquer(doc)
	emettre("moratoire_decision", [_etudiant(doc.student)],
			_("Moratoire {0}").format(_("accordé jusqu'au {0}").format(frappe.utils.format_date(date_moratoire))
										if decision == "Accordée" else _("refusé")),
			frappe.utils.escape_html(motif or ""), lien="/app/mon-espace-etudiant",
			reference=("Demande Moratoire", doc.name), cle=f"decision:{doc.name}")
	return {"statut": decision}


def appliquer(doc):
	"""Reporte la date limite des échéances concernées : plus de retard ni de blocage jusqu'au moratoire."""
	from udshed.utils import frais

	for nom in _echeances(doc):
		frappe.db.set_value("Echeance Etudiant", nom, {"moratoire": doc.name, "moratoire_jusqu_au": doc.date_moratoire})
		frais.recalculer(nom)


@si_module("finances")
def echeance_modifiee(doc, method=None):
	"""Toutes les échéances d'un moratoire soldées avant la date : moratoire respecté."""
	if not doc.get("moratoire") or doc.statut not in ("Payée", "Exonérée"):
		return
	statut = frappe.db.get_value("Demande Moratoire", doc.moratoire, "statut")
	if statut != "Accordée":
		return
	restants = frappe.db.count("Echeance Etudiant", {"moratoire": doc.moratoire, "statut": ["in", ["À payer", "En retard"]]})
	if not restants:
		frappe.db.set_value("Demande Moratoire", doc.moratoire, "statut", "Respectée")


@si_module("finances")
def suivre_moratoires(jour=None):
	"""Tâche quotidienne : rappel 3 jours avant la fin, puis moratoire respecté ou non respecté."""
	from udshed.utils import perimetre

	jour = getdate(jour or nowdate())
	n = 0
	for m in frappe.get_all("Demande Moratoire", filters={"statut": "Accordée"},
							fields=["name", "student", "nom_etudiant", "date_moratoire"]):
		fin = getdate(m.date_moratoire)
		reste = flt(sum(frappe.get_all("Echeance Etudiant", filters={"moratoire": m.name}, pluck="reste")))
		if fin >= jour:
			if add_days(fin, -3) <= jour and reste > 0:
				n += emettre("moratoire_rappel", [_etudiant(m.student)],
							 _("Votre moratoire prend fin le {0}").format(frappe.utils.format_date(fin)),
							 _("Reste à payer : {0}.").format(frappe.format(reste, {"fieldtype": "Currency"})),
							 lien="/app/mon-espace-etudiant", reference=("Demande Moratoire", m.name), cle=f"rappel:{m.name}")
			continue
		statut = "Respectée" if reste <= 0 else "Non respectée"
		frappe.db.set_value("Demande Moratoire", m.name, "statut", statut)
		if statut == "Non respectée":
			n += emettre("moratoire_non_respecte", perimetre.destinataires(("Comptable",)) + [_etudiant(m.student)],
						 _("Moratoire non respecté : {0}").format(m.nom_etudiant or m.student),
						 _("Reste à payer : {0}.").format(frappe.format(reste, {"fieldtype": "Currency"})),
						 reference=("Demande Moratoire", m.name), cle=f"fin:{m.name}")
	from udshed.utils import frais

	frais.mettre_a_jour_retards(jour)
	return n


# ---------------------------------------------------------------------- #
#  Document de décision
# ---------------------------------------------------------------------- #
def _titre(user):
	if not user:
		return ""
	roles = set(frappe.get_roles(user))
	return _("Le Recteur") if "Recteur" in roles else (_("Le Vice-Recteur") if "Vice-Recteur" in roles else "")


def contexte_decision(doc):
	from udshed.utils.actes import date_longue, en_lettres, montant
	from udshed.utils.documents import libelle_classe

	devise = frappe.db.get_single_value("Udshed Setting", "devise")
	s = frappe.db.get_value("Student", doc.student, ["nom", "prenom", "matricule", "filiere", "niveau_actuel"],
							as_dict=True) or {}
	classe = libelle_classe(s.get("filiere"), s.get("niveau_actuel"))
	fmt = lambda d: date_longue(d) if d else ""  # noqa: E731
	lignes = []
	for e in frappe.get_all("Echeance Etudiant", filters={"name": ["in", _echeances(doc) or [""]]},
							fields=["libelle", "montant", "reste", "date_echeance", "moratoire_jusqu_au"]):
		lignes.append({"libelle": e.libelle, "montant": montant(e.montant, devise), "reste": montant(e.reste, devise),
					   "date_initiale": frappe.utils.format_date(e.date_echeance),
					   "nouvelle_date": frappe.utils.format_date(e.moratoire_jusqu_au) if e.moratoire_jusqu_au else ""})
	return {
		"reference": doc.name,
		"etudiant": frappe._dict(nom_complet=" ".join(x for x in [s.get("nom"), s.get("prenom")] if x) or doc.student,
								 matricule=s.get("matricule") or doc.student, filiere=classe.filiere, niveau=classe.niveau),
		"annee": doc.academic_year,
		"moratoire": frappe._dict(
			numero=doc.name, date_demande=fmt(doc.date_demande), montant=montant(doc.montant, devise),
			montant_lettres=en_lettres(doc.montant, devise), date_souhaitee=fmt(doc.date_souhaitee), motif=doc.motif or "",
			statut=doc.statut, decision=_("ACCORDÉ") if doc.statut in ("Accordée", "Respectée", "Non respectée")
			else (_("REFUSÉ") if doc.statut == "Refusée" else _("EN ATTENTE")),
			date_moratoire=fmt(doc.date_moratoire), montant_accorde=montant(doc.montant_accorde, devise) if doc.montant_accorde else "",
			date_decision=fmt(doc.date_decision), observations=doc.motif_decision or "",
			decide_par=frappe.utils.get_fullname(doc.decide_par) if doc.decide_par else "",
			decide_par_titre=_titre(doc.decide_par), code=doc.code_verification or ""),
		"tableaux": {"echeances": {"colonnes": [{"cle": "libelle", "titre": _("Échéance"), "classe": "nom"},
												{"cle": "montant", "titre": _("Montant")}, {"cle": "reste", "titre": _("Reste dû")},
												{"cle": "date_initiale", "titre": _("Échéance initiale")},
												{"cle": "nouvelle_date", "titre": _("Nouvelle échéance")}],
								   "lignes": lignes}},
	}


@frappe.whitelist()
def telecharger_decision(demande):
	from udshed.utils import documents

	doc = frappe.get_doc("Demande Moratoire", demande)
	proprietaire = frappe.db.get_value("Student", doc.student, "utilisateur") == frappe.session.user
	if not (proprietaire or frappe.session.user == "Administrator" or _roles() & ROLES_LECTURE):
		frappe.throw(_("Accès refusé."), frappe.PermissionError)
	if doc.statut in OUVERTS:
		frappe.throw(_("La décision n'est pas encore prise."))
	documents.imprimer("Décision de moratoire", contexte_decision(doc), f"Moratoire-{doc.name}.pdf")
