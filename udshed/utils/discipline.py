# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Dossier disciplinaire des étudiants.

- Absences : décompte par année et par niveau (et par matière), tiré des appels en séance.
- Conseil de discipline (« Conseil Discipline ») : date, lieu, composition, étudiants concernés et faits,
  rapport. On convoque les étudiants (prévenus, parents en copie), puis on CLÔTURE : chaque décision
  devient une mesure disciplinaire et l'étudiant est prévenu. Le procès-verbal se télécharge.
- Mesures (« Mesure Disciplinaire ») : sanctions (avertissement, blâme, exclusion, travaux d'intérêt
  général, pénalité financière) et récompenses (félicitations, encouragements, primes).
  Effet financier, si « Appliquer aux frais » : une PÉNALITÉ devient une échéance à payer ; une PRIME
  est déduite de ce que doit l'étudiant (paiement « Prime / bourse » sur ses échéances non soldées).
- L'étudiant consulte son dossier (absences, mesures) dans son espace ; le dossier se télécharge en PDF.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

from udshed.notifications import emettre

DAA = "Directeur des Affaires Académiques"
SANCTIONS = ("Avertissement", "Blâme", "Exclusion temporaire", "Exclusion définitive", "Travaux d'intérêt général",
			 "Pénalité financière")
RECOMPENSES = ("Félicitations", "Encouragements", "Prime d'excellence", "Prime d'assiduité", "Prime de mérite")
PRIMES = ("Prime d'excellence", "Prime d'assiduité", "Prime de mérite")
ROLES_GESTION = {"System Manager", "Doyen", "Vice-Doyen", "Registration Manager", "Agent de scolarité"}
ROLES_LECTURE = ROLES_GESTION | {DAA, "Recteur", "Vice-Recteur", "Comptable"}


def _exiger(roles, student=None):
	if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & roles):
		frappe.throw(_("Accès refusé."), frappe.PermissionError)
	if student:
		from udshed.utils import perimetre

		perimetre.exiger_etudiant(student)


def _etudiant(student, parents=False):
	s = frappe.db.get_value("Student", student, ["utilisateur", "email", "phone", "email_parent"], as_dict=True) or {}
	res = [{"user": s.get("utilisateur"), "email": s.get("email"), "phone": s.get("phone")}]
	if parents and s.get("email_parent"):
		res.append({"email": s.get("email_parent")})
	return res


# ---------------------------------------------------------------------- #
#  Validations
# ---------------------------------------------------------------------- #
def valider_conseil(doc):
	vus = set()
	for c in doc.cas:
		if c.student in vus:
			frappe.throw(_("L'étudiant {0} figure deux fois.").format(c.nom or c.student))
		vus.add(c.student)
		if c.decision == "Pénalité financière" and flt(c.montant) <= 0:
			frappe.throw(_("Indiquez le montant de la pénalité de {0}.").format(c.nom or c.student))
		if c.decision == "Exclusion temporaire" and cint(c.duree_jours) <= 0:
			frappe.throw(_("Indiquez la durée de l'exclusion de {0}.").format(c.nom or c.student))
		faculte = frappe.db.get_value("Field of study", frappe.db.get_value("Student", c.student, "filiere"), "faculte")
		if doc.faculte and faculte and faculte != doc.faculte:
			frappe.throw(_("{0} n'appartient pas à cette faculté.").format(c.nom or c.student))


def valider_mesure(doc):
	if doc.nature == "Sanction" and doc.type_mesure in RECOMPENSES:
		frappe.throw(_("« {0} » est une récompense.").format(doc.type_mesure))
	if doc.nature == "Récompense" and doc.type_mesure in SANCTIONS:
		frappe.throw(_("« {0} » est une sanction.").format(doc.type_mesure))
	if doc.type_mesure in PRIMES + ("Pénalité financière",) and flt(doc.montant) <= 0:
		frappe.throw(_("Indiquez le montant."))
	if doc.type_mesure == "Exclusion temporaire":
		if not (doc.date_debut and doc.date_fin) or getdate(doc.date_debut) > getdate(doc.date_fin):
			frappe.throw(_("Indiquez les dates de l'exclusion."))
	if doc.is_new() and not doc.decide_par:
		doc.decide_par = frappe.session.user


# ---------------------------------------------------------------------- #
#  Conseil de discipline
# ---------------------------------------------------------------------- #
@frappe.whitelist()
def convoquer(conseil):
	doc = frappe.get_doc("Conseil Discipline", conseil)
	_exiger(ROLES_GESTION)
	if not doc.cas:
		frappe.throw(_("Ajoutez les étudiants concernés."))
	quand = frappe.utils.format_datetime(doc.date, "dd/MM/yyyy HH:mm")
	n = 0
	for c in doc.cas:
		n += emettre("conseil_convocation", _etudiant(c.student, parents=True),
					 _("Convocation au conseil de discipline du {0}").format(quand),
					 _("Lieu : {0}. Objet : {1}. Faits : {2}").format(doc.lieu or _("à préciser"), doc.objet,
																	 frappe.utils.escape_html(c.faits or "")),
					 lien="/app/mon-espace-etudiant", reference=("Conseil Discipline", doc.name),
					 cle=f"{doc.name}:{c.student}:{doc.date}")
	doc.db_set("statut", "Convoqué")
	return n


@frappe.whitelist()
def cloturer(conseil):
	doc = frappe.get_doc("Conseil Discipline", conseil)
	_exiger(ROLES_GESTION)
	if doc.statut == "Clôturé":
		frappe.throw(_("Ce conseil est déjà clôturé."))
	attente = [c.nom or c.student for c in doc.cas if c.decision in (None, "", "En attente")]
	if attente:
		frappe.throw(_("Décision à prendre pour : {0}.").format(", ".join(attente)))
	jour = getdate(doc.date)
	for c in doc.cas:
		if c.decision == "Aucune suite" or c.mesure:
			continue
		m = frappe.get_doc({
			"doctype": "Mesure Disciplinaire", "student": c.student, "academic_year": doc.academic_year, "date": jour,
			"nature": "Sanction", "type_mesure": c.decision, "motif": c.faits, "conseil": doc.name,
			"montant": flt(c.montant), "appliquer_aux_frais": 1,
			"date_debut": add_days(jour, 1) if c.decision == "Exclusion temporaire" else None,
			"date_fin": add_days(jour, cint(c.duree_jours)) if c.decision == "Exclusion temporaire" else None,
		})
		m.insert(ignore_permissions=True)
		c.db_set("mesure", m.name)
	doc.db_set("statut", "Clôturé")
	return True


# ---------------------------------------------------------------------- #
#  Mesures : effet financier et notification
# ---------------------------------------------------------------------- #
def appliquer_mesure(doc):
	if cint(doc.appliquer_aux_frais) and flt(doc.montant) > 0:
		if doc.type_mesure == "Pénalité financière":
			e = frappe.get_doc({"doctype": "Echeance Etudiant", "student": doc.student, "academic_year": doc.academic_year,
								"libelle": _("Pénalité disciplinaire ({0})").format(doc.name), "montant": flt(doc.montant),
								"date_echeance": add_days(doc.date or nowdate(), 30)})
			e.insert(ignore_permissions=True)
			doc.db_set("echeance", e.name)
		elif doc.type_mesure in PRIMES:
			paiement = _deduire_prime(doc)
			if paiement:
				doc.db_set("paiement", paiement)
	titre = _("{0} : {1}").format(_("Récompense") if doc.nature == "Récompense" else _("Mesure disciplinaire"), doc.type_mesure)
	detail = frappe.utils.escape_html(doc.motif or "")
	if flt(doc.montant):
		detail += "<br>" + _("Montant : {0}").format(frappe.format(doc.montant, {"fieldtype": "Currency"}))
	emettre("mesure_disciplinaire", _etudiant(doc.student, parents=doc.nature == "Sanction"), titre, detail,
			lien="/app/mon-espace-etudiant", reference=("Mesure Disciplinaire", doc.name), cle=doc.name)


def _deduire_prime(doc):
	"""Prime déduite de la plus ancienne échéance non soldée (de l'année d'abord)."""
	echeances = frappe.get_all("Echeance Etudiant", filters={"student": doc.student, "statut": ["in", ["À payer", "En retard"]],
															  "exoneree": 0, "reste": [">", 0]},
							   fields=["name", "reste", "academic_year"], order_by="date_echeance asc")
	echeances.sort(key=lambda e: e.academic_year != doc.academic_year)
	if not echeances:
		return None
	e = echeances[0]
	p = frappe.get_doc({"doctype": "Paiement Etudiant", "student": doc.student, "echeance": e.name,
						"academic_year": e.academic_year, "montant": min(flt(doc.montant), flt(e.reste)),
						"date_paiement": doc.date or nowdate(), "mode": "Prime / bourse",
						"reference": _("{0} — {1}").format(doc.type_mesure, doc.name), "mesure_disciplinaire": doc.name})
	p.insert(ignore_permissions=True)
	return p.name


# ---------------------------------------------------------------------- #
#  Dossier de l'étudiant
# ---------------------------------------------------------------------- #
def dossier(student):
	absences = frappe.db.sql("""
		select a.academic_year, ifnull(l.level, a.niveau) niveau, a.teaching_unit,
			sum(p.statut = 'Absent') absents, sum(p.statut = 'Retard') retards, sum(p.statut = 'Excusé') excuses
		from `tabPresence Etudiant` p
		inner join `tabAppel Seance` a on a.name = p.parent
		left join `tabField of study Level` l on l.name = a.niveau
		where p.student = %s
		group by a.academic_year, ifnull(l.level, a.niveau), a.teaching_unit
		order by a.academic_year desc""", student, as_dict=True)
	par_niveau = {}
	for a in absences:
		cle = (a.academic_year, a.niveau or "")
		n = par_niveau.setdefault(cle, {"academic_year": a.academic_year, "niveau": a.niveau or "", "absents": 0,
										"retards": 0, "excuses": 0, "matieres": []})
		n["absents"] += cint(a.absents)
		n["retards"] += cint(a.retards)
		n["excuses"] += cint(a.excuses)
		if cint(a.absents) or cint(a.retards):
			n["matieres"].append({"matiere": frappe.db.get_value("Teaching Unit", a.teaching_unit, "intitule_cours")
								  or a.teaching_unit, "absents": cint(a.absents), "retards": cint(a.retards)})
	mesures = frappe.get_all("Mesure Disciplinaire", filters={"student": student},
							 fields=["name", "date", "academic_year", "nature", "type_mesure", "motif", "montant", "statut",
									 "conseil", "date_debut", "date_fin"], order_by="date desc")
	return {"absences": list(par_niveau.values()), "mesures": mesures,
			"sanctions": sum(1 for m in mesures if m.nature == "Sanction" and m.statut == "Active"),
			"recompenses": sum(1 for m in mesures if m.nature == "Récompense")}


@frappe.whitelist()
def mon_dossier():
	from udshed.api.etudiant import _mon_etudiant

	return dossier(_mon_etudiant().name)


@frappe.whitelist()
def dossier_etudiant(student):
	_exiger(ROLES_LECTURE, student)
	return dossier(student)


@frappe.whitelist()
def telecharger_dossier(student):
	from udshed.utils import documents
	from udshed.utils.actes import montant as fmt_montant

	proprietaire = frappe.db.get_value("Student", student, "utilisateur") == frappe.session.user
	if not proprietaire:
		_exiger(ROLES_LECTURE, student)
	d = dossier(student)
	s = frappe.db.get_value("Student", student, ["nom", "prenom", "matricule", "filiere", "niveau_actuel"], as_dict=True) or {}
	classe = documents.libelle_classe(s.get("filiere"), s.get("niveau_actuel"))
	devise = frappe.db.get_single_value("Udshed Setting", "devise")
	lignes_abs = [{"annee": a["academic_year"], "niveau": a["niveau"], "absents": a["absents"], "retards": a["retards"],
				   "excuses": a["excuses"],
				   "matieres": ", ".join(f"{m['matiere']} ({m['absents']})" for m in a["matieres"] if m["absents"])}
				  for a in d["absences"]]
	lignes_mes = [{"date": frappe.utils.format_date(m.date), "annee": m.academic_year, "nature": m.nature,
				   "mesure": m.type_mesure, "motif": m.motif or "", "montant": fmt_montant(m.montant, devise) if flt(m.montant) else "",
				   "statut": m.statut} for m in d["mesures"]]
	t = documents.TYPES["Dossier disciplinaire"]["tableaux"]
	ctx = {
		"etudiant": frappe._dict(nom_complet=" ".join(x for x in [s.get("nom"), s.get("prenom")] if x) or student,
								 matricule=s.get("matricule") or student, filiere=classe.filiere, niveau=classe.niveau),
		"stats": frappe._dict(absences=sum(a["absents"] for a in d["absences"]), sanctions=d["sanctions"],
							  recompenses=d["recompenses"]),
		"tableaux": {"absences": {"colonnes": t["absences"][1], "lignes": lignes_abs},
					 "mesures": {"colonnes": t["mesures"][1], "lignes": lignes_mes}},
	}
	documents.imprimer("Dossier disciplinaire", ctx, f"Dossier-disciplinaire-{s.get('matricule') or student}.pdf")


@frappe.whitelist()
def telecharger_pv(conseil):
	from udshed.utils import documents
	from udshed.utils.actes import date_longue
	from udshed.utils.actes import montant as fmt_montant

	doc = frappe.get_doc("Conseil Discipline", conseil)
	_exiger(ROLES_LECTURE)
	from udshed.perimetre_hooks import _facultes_autorisees

	facs = _facultes_autorisees(frappe.session.user)
	if facs is not None and doc.faculte not in facs:
		frappe.throw(_("Cette faculté n'est pas dans votre périmètre."), frappe.PermissionError)
	devise = frappe.db.get_single_value("Udshed Setting", "devise")
	lignes = []
	for i, c in enumerate(doc.cas):
		mat = frappe.db.get_value("Student", c.student, "matricule") or c.student
		decision = c.decision or ""
		if c.decision == "Exclusion temporaire" and c.duree_jours:
			decision += _(" ({0} jours)").format(c.duree_jours)
		if c.decision == "Pénalité financière" and flt(c.montant):
			decision += f" ({fmt_montant(c.montant, devise)})"
		lignes.append({"num": i + 1, "matricule": mat, "nom": frappe.db.get_value("Student", c.student, "nom") or c.nom,
					   "faits": c.faits or "", "decision": decision, "observation": c.observation or ""})
	t = documents.TYPES["PV du conseil de discipline"]["tableaux"]
	ctx = {
		"annee": doc.academic_year,
		"conseil": frappe._dict(objet=doc.objet, date=date_longue(getdate(doc.date)),
								heure=frappe.utils.format_datetime(doc.date, "HH:mm"), lieu=doc.lieu or "",
								faculte=frappe.db.get_value("Faculty", doc.faculte, "faculty_name") or doc.faculte,
								president=doc.president or "", statut=doc.statut,
								membres=", ".join(f"{m.nom}{(' (' + m.qualite + ')') if m.qualite else ''}" for m in doc.membres),
								rapport=frappe.utils.strip_html(doc.rapport or "")),
		"tableaux": {"cas": {"colonnes": t["cas"][1], "lignes": lignes}},
	}
	documents.imprimer("PV du conseil de discipline", ctx, f"PV-conseil-discipline-{doc.name}.pdf")
