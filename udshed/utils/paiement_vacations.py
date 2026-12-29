# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Paiement des vacations : lots semestriels par faculté, états de vacation figés, circuit de validation.

Lot de paiement (« Lot Paiement Vacation ») : une faculté, un semestre. « Générer les états » crée un
état de vacation par enseignant rémunéré, avec :
  - les séances de cours payables (pointées « Fait », ou passées selon les réglages) jusqu'à la date
    de fin du lot, dont la classe (cours porteur) appartient à la faculté, et qui ne sont réglées par
    aucun autre état : une séance n'est jamais payée deux fois ; une séance pointée en retard entre
    dans le lot suivant ;
  - le taux de chaque séance selon le barème (utils/bareme_vacations.py), figé dans l'état ;
  - les prestations (frais spécifiques) reprises automatiquement : surveillances effectuées, jurys
    de soutenance tenus, encadrements de stage terminés ; d'autres se saisissent à la main.
Montants : brut − retenue à la source = net ; − acomptes versés non encore déduits = net à payer ;
− versements = reste à payer.

Circuit d'un état (retour au brouillon, avec motif, à chaque étape de contrôle) :
  Brouillon (service des partenariats : génère, ajuste les prestations, soumet)
  → Vérification pédagogique (chaque coordonnateur confirme les heures de ses classes ; étape
    désactivable dans les réglages ; une classe sans coordonnateur est confirmée d'office)
  → Validation du décanat (doyen ou vice-doyen de la faculté ; un dépassement du volume de la
    convention exige une dérogation motivée ; une réclamation ouverte de l'enseignant bloque)
  → Visa financier (comptable : « bon pour paiement »)
  → Bon pour paiement → Payé partiellement → Payé (versements saisis par le comptable).
L'enseignant suit ses états dans « Mes documents » et peut faire une réclamation avant la
validation du décanat. Un état sans versement peut être annulé : ses séances redeviennent payables.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, now_datetime, nowdate

from udshed.insight import moteur
from udshed.notifications import emettre
from udshed.utils import bareme_vacations, vacations

PARTENARIATS = "Responsable des partenariats"
ROLES_GESTION = {"System Manager", PARTENARIATS}
ROLES_FINANCES = {"System Manager", "Comptable"}
ROLES_LECTURE = ROLES_GESTION | ROLES_FINANCES | {"Doyen", "Vice-Doyen", "Coordonateur",
												  "Directeur des Affaires Académiques", "Recteur"}

BROUILLON = "Brouillon"
VERIFICATION = "Vérification pédagogique"
DECANAT = "Validation du décanat"
VISA = "Visa financier"
BON = "Bon pour paiement"
PARTIEL = "Payé partiellement"
PAYE = "Payé"
ANNULE = "Annulé"
ETAPES = (BROUILLON, VERIFICATION, DECANAT, VISA, BON, PARTIEL, PAYE)
AVANT_DECANAT = (BROUILLON, VERIFICATION, DECANAT)
DUS = (BON, PARTIEL, PAYE)

SOURCES = {"Surveillance d'examen": "surveillance", "Jury de soutenance": "jury", "Encadrement de stage": "encadrement"}


# ---------------------------------------------------------------------- #
#  Droits
# ---------------------------------------------------------------------- #
def _roles(user=None):
	return set(frappe.get_roles(user or frappe.session.user))


def _admin():
	return frappe.session.user == "Administrator" or "System Manager" in _roles()


def _exiger(roles, message):
	if frappe.session.user != "Administrator" and not (_roles() & roles):
		frappe.throw(message, frappe.PermissionError)


def _exiger_gestion():
	_exiger(ROLES_GESTION, _("Action réservée au service des partenariats enseignants."))


def _exiger_finances():
	_exiger(ROLES_FINANCES, _("Action réservée au service financier (comptable)."))


def _exiger_decanat(faculte):
	from udshed.utils import perimetre

	if _admin():
		return
	if not (faculte and perimetre.est_doyen_de(faculte)):
		frappe.throw(_("La validation revient au doyen ou au vice-doyen de la faculté de cet état."),
					 frappe.PermissionError)


def _teacher_de(user=None):
	from udshed.utils.acces import teacher_de

	return teacher_de(user)


def _user_enseignant(teacher):
	from udshed.notifications.attentes import _user_enseignant as u

	return u(teacher)


def peut_lire(doc, user=None):
	user = user or frappe.session.user
	if user == "Administrator" or _roles(user) & (ROLES_GESTION | ROLES_FINANCES | {"Directeur des Affaires Académiques",
																					"Recteur"}):
		return True
	if doc.get("teacher") and doc.get("teacher") == _teacher_de(user):
		return True
	from udshed.utils import perimetre

	if doc.get("faculte") and perimetre.est_doyen_de(doc.faculte, user):
		return True
	return any(v.coordonnateur == user for v in (doc.get("verifications") or []))


def _exiger_lecture(doc):
	if not peut_lire(doc):
		frappe.throw(_("Accès refusé."), frappe.PermissionError)


# ---------------------------------------------------------------------- #
#  Lot
# ---------------------------------------------------------------------- #
def valider_lot(doc):
	b = moteur.bornes_semestre(doc.academic_year, doc.semestre)
	if b:
		doc.date_debut = doc.date_debut or b[0]
		doc.date_fin = doc.date_fin or b[1]
	if doc.date_debut and doc.date_fin and getdate(doc.date_fin) < getdate(doc.date_debut):
		frappe.throw(_("La date de fin du lot précède son début."))
	fac = frappe.db.get_value("Faculty", doc.faculte, "faculty_name") or doc.faculte
	doc.libelle = f"{doc.semestre} {doc.academic_year} — {fac}"


def _seances_reglees(exclure_etats=()):
	"""{(séance, enseignant)} déjà portées par un état non annulé."""
	lignes = frappe.db.sql(
		"""SELECT l.planning_item, e.teacher, e.name FROM `tabEtat Vacation Ligne` l
		   INNER JOIN `tabEtat Vacation` e ON e.name = l.parent
		   WHERE e.statut != %s AND l.planning_item IS NOT NULL""", (ANNULE,), as_dict=True)
	return {(str(l.planning_item), l.teacher) for l in lignes if l.name not in exclure_etats}


def _prestations_reglees(exclure_etats=()):
	lignes = frappe.db.sql(
		"""SELECT p.reference, e.teacher, e.name FROM `tabEtat Vacation Prestation` p
		   INNER JOIN `tabEtat Vacation` e ON e.name = p.parent
		   WHERE e.statut != %s AND IFNULL(p.reference, '') != ''""", (ANNULE,), as_dict=True)
	return {(l.reference, l.teacher) for l in lignes if l.name not in exclure_etats}


def _prestation_de_source(source):
	return frappe.db.get_value("Prestation Vacation", {"source": source, "actif": 1}, ["name", "permanents"],
							   as_dict=True, order_by="creation asc")


def _premiere_classe(teaching_unit):
	if not teaching_unit:
		return None, None
	r = frappe.db.get_value("Course Field of study level item", {"parent": teaching_unit, "parenttype": "Teaching Unit"},
							["filiere", "niveau"], as_dict=True, order_by="idx asc")
	return (r.filiere, r.niveau) if r else (None, None)


def _prestations_auto(lot, d):
	"""{teacher: [prestation]} reprises des surveillances, jurys et encadrements de la faculté."""
	res = {}
	fin = getdate(lot.date_fin) if lot.date_fin else None

	def ajouter(teacher, p):
		res.setdefault(teacher, []).append(p)

	def avant_fin(jour):
		return jour is not None and (fin is None or getdate(jour) <= fin)

	p = _prestation_de_source("Surveillance d'examen")
	if p and frappe.db.table_exists("Surveillance Examen"):
		for s in frappe.get_all("Surveillance Examen", filters={"statut": "Effectuée", "faculte": lot.faculte,
															   "academic_year": lot.academic_year},
								fields=["name", "date", "intitule", "type_epreuve", "teaching_unit"]):
			if not avant_fin(s.date):
				continue
			filiere, _niveau = _premiere_classe(s.teaching_unit)
			for sv in frappe.get_all("Surveillant Examen", filters={"parent": s.name, "parenttype": "Surveillance Examen",
																	"present": 1}, fields=["teacher"]):
				if sv.teacher:
					ajouter(sv.teacher, {"prestation": p.name, "permanents": p.permanents, "date": s.date,
										 "description": f"{s.type_epreuve or ''} — {s.intitule or ''}".strip(" —"),
										 "filiere": filiere, "reference": f"Surveillance Examen:{s.name}"})
	p = _prestation_de_source("Jury de soutenance")
	if p and frappe.db.table_exists("Soutenance"):
		for s in frappe.get_all("Soutenance", filters={"statut": "Tenue", "academic_year": lot.academic_year},
								fields=["name", "date_soutenance", "filiere", "sujet", "student"]):
			if frappe.db.get_value("Field of study", s.filiere, "faculte") != lot.faculte or not avant_fin(
					s.date_soutenance and getdate(s.date_soutenance)):
				continue
			for m in frappe.get_all("Membre Jury Soutenance", filters={"parent": s.name, "parenttype": "Soutenance"},
									fields=["enseignant", "role"]):
				if m.enseignant:
					ajouter(m.enseignant, {"prestation": p.name, "permanents": p.permanents,
										   "date": getdate(s.date_soutenance),
										   "description": f"{m.role or ''} — {s.sujet or s.student or ''}".strip(" —"),
										   "filiere": s.filiere, "reference": f"Soutenance:{s.name}"})
	p = _prestation_de_source("Encadrement de stage")
	if p and frappe.db.table_exists("Stage Etudiant"):
		for s in frappe.get_all("Stage Etudiant", filters={"statut": ["in", ["Terminé", "Soutenu"]],
														   "academic_year": lot.academic_year,
														   "encadrant_academique": ["is", "set"]},
								fields=["name", "encadrant_academique", "filiere", "niveau", "nom_etudiant", "type_travail",
										"date_fin"]):
			if frappe.db.get_value("Field of study", s.filiere, "faculte") != lot.faculte:
				continue
			if s.date_fin and not avant_fin(s.date_fin):
				continue
			ajouter(s.encadrant_academique, {"prestation": p.name, "permanents": p.permanents, "date": s.date_fin,
											 "description": f"{s.type_travail or ''} — {s.nom_etudiant or ''}".strip(" —"),
											 "filiere": s.filiere, "niveau": s.niveau,
											 "reference": f"Stage Etudiant:{s.name}"})
	return res


@frappe.whitelist()
def recalculer(etat):
	"""Recalcule un état au brouillon (séances, taux, prestations reprises) ; les prestations saisies restent."""
	doc = _get(etat)
	if doc.statut != BROUILLON:
		frappe.throw(_("Seul un état au brouillon se recalcule."))
	return generer(doc.lot, teacher=doc.teacher)


@frappe.whitelist()
def generer(lot, teacher=None):
	"""Crée (ou recalcule, s'ils sont au brouillon) les états de vacation du lot (`teacher` : un seul enseignant)."""
	_exiger_gestion()
	lot = frappe.get_doc("Lot Paiement Vacation", lot)
	if lot.statut == "Clos":
		frappe.throw(_("Ce lot est clos."))
	d = moteur.Donnees(lot.academic_year)
	conf = vacations.reglages()
	fin = getdate(lot.date_fin) if lot.date_fin else None
	existants = {e.teacher: e for e in frappe.get_all(
		"Etat Vacation", filters={"lot": lot.name, "statut": ["!=", ANNULE]}, fields=["name", "teacher", "statut"])}
	brouillons = {e.name for e in existants.values() if e.statut == BROUILLON}
	reglees = _seances_reglees(brouillons)
	prest_reglees = _prestations_reglees(brouillons)

	lignes = {}
	for s in d.seances:
		if s["annulee"] or s["type"] not in moteur.TYPES_COURS or s["cours"] not in d.cours or s["minutes"] <= 0:
			continue
		if not s["date"] or (fin and s["date"] > fin) or not vacations.seance_payable(s, conf.base):
			continue
		classe = d.classe_porteuse(s["cours"])
		if not classe or classe["faculte"] != lot.faculte:
			continue
		profs = d.profs(s["cours"], s["type"])
		for t in profs:
			info = d.enseignants.get(t) or {}
			if not info.get("vacataire") or (str(s["name"]), t) in reglees:
				continue
			taux, _alerte, regle = d.tarif_detail(t, s["cours"], s["type"])
			heures = round(s["minutes"] / 60.0 / len(profs), 4)
			c = d.cours[s["cours"]]
			lignes.setdefault(t, []).append({
				"planning_item": s["name"], "date": s["date"], "cours": s["cours"], "intitule": c["intitule"],
				"filiere": classe["filiere"], "niveau": classe["niveau"], "classe": classe["libelle"],
				"type_seance": s["type"], "heures": heures, "taux": taux, "montant": round(heures * taux, 2),
				"source_taux": regle or _("Aucun taux pour le grade « {0} »").format(info.get("titre") or "?"),
			})

	prestations = {}
	vacataires = {t for t, i in d.enseignants.items() if i.get("vacataire")}
	for t, liste in _prestations_auto(lot, d).items():
		est_vacataire = t in vacataires or (frappe.db.get_value("Teacher", t, "status") or "").strip().lower() == "vacataire"
		for p in liste:
			if (p["reference"], t) in prest_reglees or not (est_vacataire or p["permanents"]):
				continue
			prestations.setdefault(t, []).append(p)

	crees, mis_a_jour, reportes = [], [], []
	concernes = set(lignes) | set(prestations)
	if teacher:
		concernes &= {teacher}
		if teacher in existants and existants[teacher].statut == BROUILLON and teacher not in concernes:
			# Plus rien à régler pour cet enseignant : l'état se vide (à annuler ou supprimer).
			concernes.add(teacher)
	for t in sorted(concernes):
		e = existants.get(t)
		if e and e.statut != BROUILLON:
			reportes.append(t)  # l'état du lot est déjà en circuit : les nouvelles séances iront au lot suivant
			continue
		doc = frappe.get_doc("Etat Vacation", e.name) if e else frappe.new_doc("Etat Vacation")
		if not e:
			doc.update({"teacher": t, "lot": lot.name, "academic_year": lot.academic_year, "semestre": lot.semestre,
						"faculte": lot.faculte, "statut": BROUILLON, "etape_depuis": now_datetime()})
		doc.set("lignes", sorted(lignes.get(t, []), key=lambda x: (x["date"], x["intitule"] or "")))
		manuelles = [p.as_dict() for p in (doc.get("prestations") or []) if not p.reference]
		doc.set("prestations", [])
		for p in manuelles:
			p.pop("name", None)
			doc.append("prestations", {k: p.get(k) for k in ("prestation", "description", "date", "quantite",
															  "montant_unitaire", "montant", "filiere", "reference")})
		for p in prestations.get(t, []):
			doc.append("prestations", {"prestation": p["prestation"], "description": p["description"], "date": p["date"],
									   "quantite": 1, "filiere": p.get("filiere"), "reference": p["reference"]})
		if not e:
			doc.append("historique", {"le": now_datetime(), "action": _("Création"), "statut": BROUILLON,
									  "par": frappe.session.user})
		doc.flags.recalcul = True
		doc.save(ignore_permissions=True)
		(mis_a_jour if e else crees).append(doc.name)
	totaliser_lot(lot.name)
	return {"crees": crees, "mis_a_jour": mis_a_jour, "reportes": reportes}


def totaliser_lot(lot):
	t = frappe.db.sql("""SELECT COUNT(*) n, SUM(brut) brut, SUM(net_a_payer) net, SUM(verse) verse, SUM(reste) reste
						 FROM `tabEtat Vacation` WHERE lot = %s AND statut != %s""", (lot, ANNULE), as_dict=True)[0]
	frappe.db.set_value("Lot Paiement Vacation", lot, {
		"nb_etats": cint(t.n), "total_brut": flt(t.brut), "total_net": flt(t.net), "total_verse": flt(t.verse),
		"total_reste": flt(t.reste)}, update_modified=False)


# ---------------------------------------------------------------------- #
#  Calcul d'un état
# ---------------------------------------------------------------------- #
def solde_acomptes(teacher, academic_year, exclure=None):
	"""Acomptes versés pour l'année, moins ceux déjà déduits par d'autres états."""
	if not frappe.db.table_exists("Acompte Vacation"):
		return 0.0
	verses = flt(sum(frappe.get_all("Acompte Vacation", filters={"teacher": teacher, "academic_year": academic_year},
									pluck="montant")))
	deduits = flt(sum(frappe.get_all("Etat Vacation", filters={
		"teacher": teacher, "academic_year": academic_year, "statut": ["!=", ANNULE], "name": ["!=", exclure or ""]},
		pluck="acompte_deduit")))
	return max(0.0, verses - deduits)


def calculer(doc):
	"""Montants, contrôles (convention, dépassement) et acompte d'un état modifiable."""
	cache_bareme = {}

	def bareme():
		if "b" not in cache_bareme:
			cache_bareme["b"] = bareme_vacations.Bareme(doc.academic_year)
		return cache_bareme["b"]

	for p in doc.get("prestations") or []:
		p.quantite = flt(p.quantite) or 1
		if not flt(p.montant_unitaire):
			classe = bareme_vacations.classe_de(p.filiere) or {"faculte": doc.faculte}
			p.montant_unitaire = bareme().prestation(p.prestation, classe)[0]
		p.montant = round(flt(p.quantite) * flt(p.montant_unitaire), 2)
	doc.heures = round(sum(flt(l.heures) for l in doc.get("lignes") or []), 2)
	doc.brut = round(sum(flt(l.montant) for l in doc.get("lignes") or [])
					 + sum(flt(p.montant) for p in doc.get("prestations") or []), 2)
	doc.taux_retenue = vacations.taux_retenue(doc.teacher, doc.academic_year)
	doc.retenue = round(doc.brut * flt(doc.taux_retenue) / 100.0, 2)
	doc.net = round(doc.brut - doc.retenue, 2)
	doc.acompte_deduit = round(min(doc.net, solde_acomptes(doc.teacher, doc.academic_year, doc.name)), 2)
	doc.net_a_payer = round(doc.net - doc.acompte_deduit, 2)
	_controles(doc)
	_soldes(doc)


def _soldes(doc):
	doc.verse = round(sum(flt(v.montant) for v in doc.get("versements") or []), 2)
	doc.reste = round(max(0.0, flt(doc.net_a_payer) - doc.verse), 2)


def _controles(doc):
	conv = frappe.db.get_value("Convention Vacation", {"teacher": doc.teacher, "academic_year": doc.academic_year,
													   "statut": ["!=", "Résiliée"]},
							   ["name", "statut", "volume_horaire"], as_dict=True)
	doc.convention = conv.name if conv else None
	doc.sans_convention = 0 if (conv and conv.statut == "Signée") else 1
	doc.heures_convention = flt(conv.volume_horaire) if conv else 0
	autres = flt(sum(frappe.get_all("Etat Vacation", filters={
		"teacher": doc.teacher, "academic_year": doc.academic_year, "statut": ["!=", ANNULE],
		"name": ["!=", doc.name or ""]}, pluck="heures")))
	doc.heures_cumulees = round(autres + flt(doc.heures), 2)
	doc.depassement = 1 if (doc.heures_convention and doc.heures_cumulees > doc.heures_convention + 1e-6) else 0


def valider_etat(doc):
	"""Contrôleur : un état ne se modifie qu'au brouillon (sauf par les actions du circuit)."""
	doc.nom_enseignant = frappe.db.get_value("Teacher", doc.teacher, "full_name") or doc.teacher
	if not doc.code_verification:
		doc.code_verification = frappe.generate_hash(length=10).upper()
	if doc.flags.circuit:
		return
	avant = doc.get_doc_before_save()
	if avant and avant.statut != BROUILLON:
		anciennes = [(p.prestation, flt(p.quantite), flt(p.montant_unitaire), p.description) for p in avant.prestations]
		nouvelles = [(p.prestation, flt(p.quantite), flt(p.montant_unitaire), p.description) for p in doc.prestations]
		if anciennes != nouvelles:
			frappe.throw(_("Cet état est en circuit de validation : il n'est plus modifiable. Faites-le rejeter pour "
						   "revenir au brouillon."))
		return
	if doc.statut == BROUILLON:
		calculer(doc)


# ---------------------------------------------------------------------- #
#  Circuit
# ---------------------------------------------------------------------- #
def _etape(doc, action, statut=None, motif=None):
	if statut:
		doc.statut = statut
		doc.etape_depuis = now_datetime()
	doc.append("historique", {"le": now_datetime(), "action": action, "statut": doc.statut,
							  "par": frappe.session.user, "motif": motif or ""})
	doc.flags.circuit = True
	doc.save(ignore_permissions=True)
	if doc.lot:
		totaliser_lot(doc.lot)


def _get(etat):
	return frappe.get_doc("Etat Vacation", etat)


def _lien(doc):
	return f"/app/etat-vacation/{doc.name}"


def _devise():
	return frappe.db.get_single_value("Udshed Setting", "devise") or frappe.db.get_default("currency") or "XAF"


def _montant(v, devise=None):
	from udshed.utils.actes import montant

	return montant(v, devise)


def _gestionnaires():
	from udshed.utils import perimetre

	return perimetre.destinataires((PARTENARIATS,))


def _comptables():
	from udshed.utils import perimetre

	return perimetre.destinataires(("Comptable",))


def _doyens(faculte):
	from udshed.notifications.attentes import doyens

	return doyens(faculte=faculte)


def _coordonnateurs_des_classes(doc):
	"""Lignes de vérification : une par classe des séances, avec l'utilisateur coordonnateur."""
	vues, res = set(), []
	for l in doc.get("lignes") or []:
		cle = (l.filiere, l.niveau)
		if cle in vues or not l.filiere:
			continue
		vues.add(cle)
		teacher = frappe.db.get_value("Field of study Level", l.niveau, "coordonateur") if l.niveau else None
		res.append({"filiere": l.filiere, "niveau": l.niveau, "classe": l.classe, "coordonnateur": _user_enseignant(teacher)})
	return res


def _notifier_etape(doc):
	nom = doc.nom_enseignant or doc.teacher
	if doc.statut == VERIFICATION:
		users = sorted({v.coordonnateur for v in doc.verifications if v.coordonnateur and not v.confirme})
		emettre("vacation_etat_a_traiter", users, _("Heures de vacation à confirmer : {0}").format(nom),
				_("Confirmez les heures des séances de vos classes pour l'état {0}.").format(doc.name),
				reference=("Etat Vacation", doc.name), lien=_lien(doc), cle=f"verif:{doc.name}:{len(doc.historique)}")
	elif doc.statut == DECANAT:
		emettre("vacation_etat_a_traiter", _doyens(doc.faculte), _("État de vacation à valider : {0}").format(nom),
				_("Net à payer : {0}.{1}").format(_montant(doc.net_a_payer, _devise()),
												  _(" Dépassement du volume de la convention.") if doc.depassement else ""),
				reference=("Etat Vacation", doc.name), lien=_lien(doc), cle=f"decanat:{doc.name}:{len(doc.historique)}")
	elif doc.statut == VISA:
		emettre("vacation_etat_a_traiter", _comptables(), _("État de vacation à viser : {0}").format(nom),
				_("Net à payer : {0}.").format(_montant(doc.net_a_payer, _devise())),
				reference=("Etat Vacation", doc.name), lien=_lien(doc), cle=f"visa:{doc.name}:{len(doc.historique)}")
	elif doc.statut == BON or (doc.statut == PAYE and not doc.versements):
		emettre("vacation_bon_pour_paiement", [_user_enseignant(doc.teacher)],
				_("Vos vacations ({0}) sont bonnes pour paiement").format(doc.semestre or doc.academic_year),
				_("Net à payer : {0}.").format(_montant(doc.net_a_payer, _devise())), lien="/app/mes-documents-enseignant",
				reference=("Etat Vacation", doc.name), cle=f"bon:{doc.name}")


@frappe.whitelist()
def soumettre(etat):
	"""Brouillon → vérification pédagogique (ou validation du décanat)."""
	_exiger_gestion()
	doc = _get(etat)
	if doc.statut != BROUILLON:
		frappe.throw(_("Seul un état au brouillon peut être soumis."))
	calculer(doc)
	if flt(doc.brut) <= 0:
		frappe.throw(_("Cet état n'a aucun montant : rien à soumettre."))
	doc.set("verifications", [])
	if cint(frappe.db.get_single_value("Udshed Setting", "verification_coordonnateur_vacations")):
		for v in _coordonnateurs_des_classes(doc):
			sans = not v["coordonnateur"]
			doc.append("verifications", {**v, "confirme": 1 if sans else 0,
										 "confirme_le": now_datetime() if sans else None})
	en_attente = any(not v.confirme for v in doc.verifications)
	_etape(doc, _("Soumis"), VERIFICATION if en_attente else DECANAT)
	_notifier_etape(doc)
	return {"statut": doc.statut}


@frappe.whitelist()
def confirmer_heures(etat):
	"""Le coordonnateur confirme les heures de ses classes ; toutes confirmées → décanat."""
	doc = _get(etat)
	if doc.statut != VERIFICATION:
		frappe.throw(_("Cet état n'attend pas de vérification pédagogique."))
	user = frappe.session.user
	a_moi = [v for v in doc.verifications if not v.confirme and (v.coordonnateur == user or _admin())]
	if not a_moi:
		frappe.throw(_("Aucune classe de cet état n'attend votre confirmation."), frappe.PermissionError)
	for v in a_moi:
		v.confirme, v.confirme_par, v.confirme_le = 1, user, now_datetime()
	classes = ", ".join(v.classe or v.filiere for v in a_moi)
	tout = all(v.confirme for v in doc.verifications)
	_etape(doc, _("Heures confirmées ({0})").format(classes), DECANAT if tout else None)
	if tout:
		_notifier_etape(doc)
	return {"statut": doc.statut}


@frappe.whitelist()
def valider(etat, motif_derogation=None):
	"""Validation du doyen / vice-doyen de la faculté → visa financier."""
	doc = _get(etat)
	if doc.statut != DECANAT:
		frappe.throw(_("Cet état n'attend pas la validation du décanat."))
	_exiger_decanat(doc.faculte)
	if doc.reclamation_statut == "Ouverte":
		frappe.throw(_("Une réclamation de l'enseignant est ouverte : le service des partenariats doit d'abord y répondre."))
	_controles(doc)
	if doc.depassement:
		if not (motif_derogation or "").strip():
			frappe.throw(_("Les heures payées ({0} h) dépassent le volume de la convention ({1} h) : indiquez le motif "
						   "de la dérogation.").format(doc.heures_cumulees, doc.heures_convention))
		doc.derogation_motif, doc.derogation_par = motif_derogation.strip(), frappe.session.user
	_etape(doc, _("Validé par le décanat"), VISA, motif_derogation)
	_notifier_etape(doc)
	return {"statut": doc.statut}


@frappe.whitelist()
def viser(etat):
	"""Visa du comptable : bon pour paiement (payé d'office si l'acompte couvre tout)."""
	_exiger_finances()
	doc = _get(etat)
	if doc.statut != VISA:
		frappe.throw(_("Cet état n'attend pas le visa financier."))
	_soldes(doc)
	_etape(doc, _("Visa financier : bon pour paiement"), PAYE if flt(doc.reste) <= 0.005 else BON)
	_notifier_etape(doc)
	return {"statut": doc.statut}


@frappe.whitelist()
def rejeter(etat, motif):
	"""Retour au brouillon, motivé, par l'acteur de l'étape en cours."""
	doc = _get(etat)
	if not (motif or "").strip():
		frappe.throw(_("Indiquez le motif du rejet."))
	if doc.statut == VERIFICATION:
		if not (_admin() or any(v.coordonnateur == frappe.session.user for v in doc.verifications)):
			frappe.throw(_("Seul un coordonnateur des classes de cet état peut le rejeter."), frappe.PermissionError)
	elif doc.statut == DECANAT:
		_exiger_decanat(doc.faculte)
	elif doc.statut == VISA:
		_exiger_finances()
	else:
		frappe.throw(_("Cet état ne peut pas être rejeté à cette étape."))
	doc.set("verifications", [])
	doc.derogation_motif, doc.derogation_par = None, None
	_etape(doc, _("Rejeté ({0})").format(_(doc.statut)), BROUILLON, motif)
	emettre("vacation_etat_rejete", _gestionnaires(), _("État de vacation rejeté : {0}").format(doc.nom_enseignant),
			frappe.utils.escape_html(motif), reference=("Etat Vacation", doc.name), lien=_lien(doc),
			cle=f"rejet:{doc.name}:{len(doc.historique)}")
	return {"statut": doc.statut}


@frappe.whitelist()
def verser(etat, montant, date=None, moyen=None, reference=None):
	"""Versement (total ou partiel) saisi par le comptable."""
	_exiger_finances()
	doc = _get(etat)
	if doc.statut not in (BON, PARTIEL):
		frappe.throw(_("Un versement se saisit sur un état « bon pour paiement »."))
	montant = flt(montant)
	_soldes(doc)
	if montant <= 0:
		frappe.throw(_("Indiquez le montant versé."))
	if montant - flt(doc.reste) > 0.005:
		frappe.throw(_("Le versement dépasse le reste à payer ({0}).").format(_montant(doc.reste, _devise())))
	doc.append("versements", {"date": date or nowdate(), "montant": montant, "moyen": moyen or "",
							  "reference": reference or "", "saisi_par": frappe.session.user})
	_soldes(doc)
	_etape(doc, _("Versement de {0}").format(_montant(montant, _devise())), PAYE if doc.reste <= 0.005 else PARTIEL,
		   reference)
	emettre("vacation_versement", [_user_enseignant(doc.teacher)],
			_("Versement de vos vacations : {0}").format(_montant(montant, _devise())),
			_("Reste à payer : {0}.").format(_montant(doc.reste, _devise())), lien="/app/mes-documents-enseignant",
			reference=("Etat Vacation", doc.name), cle=f"versement:{doc.name}:{len(doc.versements)}")
	return {"statut": doc.statut, "reste": doc.reste}


@frappe.whitelist()
def annuler(etat, motif):
	"""Annule un état sans versement : ses séances et prestations redeviennent payables."""
	_exiger_gestion()
	doc = _get(etat)
	if doc.versements or doc.statut in (PARTIEL, PAYE):
		frappe.throw(_("Un état qui a reçu un versement ne peut pas être annulé."))
	if doc.statut == ANNULE:
		return {"statut": doc.statut}
	if not (motif or "").strip():
		frappe.throw(_("Indiquez le motif de l'annulation."))
	doc.acompte_deduit = 0
	_etape(doc, _("Annulé"), ANNULE, motif)
	return {"statut": doc.statut}


@frappe.whitelist()
def reclamer(etat, texte):
	"""L'enseignant conteste son état (heures, taux, prestations) avant la validation du décanat."""
	doc = _get(etat)
	if doc.teacher != _teacher_de():
		frappe.throw(_("Vous ne pouvez réclamer que sur vos propres états."), frappe.PermissionError)
	if doc.statut not in AVANT_DECANAT:
		frappe.throw(_("Cet état est déjà validé : adressez-vous au service des partenariats."))
	if not (texte or "").strip():
		frappe.throw(_("Décrivez votre réclamation."))
	doc.reclamation, doc.reclamation_statut, doc.reclamation_reponse = texte.strip(), "Ouverte", ""
	_etape(doc, _("Réclamation de l'enseignant"), None, texte)
	emettre("vacation_reclamation", _gestionnaires(), _("Réclamation sur un état de vacation : {0}").format(doc.nom_enseignant),
			frappe.utils.escape_html(texte), reference=("Etat Vacation", doc.name), lien=_lien(doc),
			cle=f"reclamation:{doc.name}:{len(doc.historique)}")
	return {"reclamation_statut": "Ouverte"}


@frappe.whitelist()
def repondre_reclamation(etat, reponse):
	_exiger_gestion()
	doc = _get(etat)
	if doc.reclamation_statut != "Ouverte":
		frappe.throw(_("Aucune réclamation ouverte sur cet état."))
	if not (reponse or "").strip():
		frappe.throw(_("Indiquez la réponse."))
	doc.reclamation_statut, doc.reclamation_reponse = "Traitée", reponse.strip()
	_etape(doc, _("Réponse à la réclamation"), None, reponse)
	emettre("vacation_reclamation_reponse", [_user_enseignant(doc.teacher)],
			_("Réponse à votre réclamation sur vos vacations"), frappe.utils.escape_html(reponse),
			lien="/app/mes-documents-enseignant", reference=("Etat Vacation", doc.name),
			cle=f"reponse:{doc.name}:{len(doc.historique)}")
	return {"reclamation_statut": "Traitée"}


ACTIONS_GROUPEES = {"soumettre": (BROUILLON, soumettre), "confirmer_heures": (VERIFICATION, confirmer_heures),
					"valider": (DECANAT, valider), "viser": (VISA, viser)}


@frappe.whitelist()
def action_groupee(lot, action):
	"""Applique une étape à tous les états du lot qui l'attendent ; les refus (droits, dépassement…) sont listés."""
	if action not in ACTIONS_GROUPEES:
		frappe.throw(_("Action inconnue."))
	statut, fonction = ACTIONS_GROUPEES[action]
	faits, refus = [], []
	for nom in frappe.get_all("Etat Vacation", filters={"lot": lot, "statut": statut}, pluck="name", order_by="nom_enseignant asc"):
		try:
			fonction(nom)
			faits.append(nom)
		except (frappe.ValidationError, frappe.PermissionError) as e:
			frappe.clear_messages()
			refus.append({"etat": nom, "nom": frappe.db.get_value("Etat Vacation", nom, "nom_enseignant"),
						  "message": frappe.utils.strip_html(str(e))})
	return {"faits": faits, "refus": refus}


# ---------------------------------------------------------------------- #
#  Écrans
# ---------------------------------------------------------------------- #
@frappe.whitelist()
def synthese_lot(lot):
	_exiger(ROLES_LECTURE, _("Accès refusé."))
	doc = frappe.get_doc("Lot Paiement Vacation", lot)
	etats = frappe.get_all("Etat Vacation", filters={"lot": lot},
						   fields=["name", "teacher", "nom_enseignant", "statut", "heures", "brut", "net_a_payer", "verse",
								   "reste", "depassement", "sans_convention", "reclamation_statut"],
						   order_by="nom_enseignant asc")
	return {"lot": doc.as_dict(), "etats": etats, "devise": frappe.db.get_single_value("Udshed Setting", "devise"),
			"etapes": list(ETAPES)}


@frappe.whitelist()
def mes_etats(academic_year=None):
	"""États de vacation de l'enseignant connecté (« Mes documents »)."""
	teacher = _teacher_de()
	if not teacher:
		return {"etats": []}
	filtres = {"teacher": teacher, "statut": ["!=", ANNULE]}
	if academic_year:
		filtres["academic_year"] = academic_year
	etats = frappe.get_all("Etat Vacation", filters=filtres,
						   fields=["name", "academic_year", "semestre", "faculte", "statut", "heures", "brut", "retenue",
								   "net", "acompte_deduit", "net_a_payer", "verse", "reste", "reclamation",
								   "reclamation_statut", "reclamation_reponse", "modified"],
						   order_by="creation desc")
	for e in etats:
		e.faculte_libelle = frappe.db.get_value("Faculty", e.faculte, "faculty_name") or e.faculte
		e.peut_reclamer = e.statut in AVANT_DECANAT and e.reclamation_statut != "Ouverte"
		e.attestation = flt(e.verse) > 0
	return {"etats": etats, "devise": frappe.db.get_single_value("Udshed Setting", "devise")}


def totaux_enseignants(academic_year):
	"""{teacher: {du, verse, reste, acomptes}} : sommes dues (états visés) et versées dans l'année."""
	res = {}
	for e in frappe.get_all("Etat Vacation", filters={"academic_year": academic_year, "statut": ["in", list(DUS)]},
							fields=["teacher", "net_a_payer", "verse", "reste", "acompte_deduit"]):
		r = res.setdefault(e.teacher, {"du": 0.0, "verse": 0.0, "reste": 0.0, "acomptes": 0.0})
		r["du"] += flt(e.net_a_payer) + flt(e.acompte_deduit)
		r["verse"] += flt(e.verse)
		r["reste"] += flt(e.reste)
	if frappe.db.table_exists("Acompte Vacation"):
		for a in frappe.get_all("Acompte Vacation", filters={"academic_year": academic_year},
								fields=["teacher", "montant"]):
			r = res.setdefault(a.teacher, {"du": 0.0, "verse": 0.0, "reste": 0.0, "acomptes": 0.0})
			r["acomptes"] += flt(a.montant)
			r["verse"] += flt(a.montant)
	return res


def indicateurs(academic_year, facultes=None, filieres=None, teacher=None, semestre=None):
	"""Engagé (conventions), dû (états visés), payé (versements et acomptes déduits), reste, pour Insight financier."""
	filtres = {"academic_year": academic_year, "statut": ["in", list(DUS)]}
	if semestre:
		filtres["semestre"] = semestre
	if teacher:
		filtres["teacher"] = teacher
	if facultes is not None:
		filtres["faculte"] = ["in", list(facultes) or [""]]
	etats = frappe.get_all("Etat Vacation", filters=filtres,
						   fields=["name", "teacher", "net_a_payer", "acompte_deduit", "verse", "reste"])
	if filieres is not None:
		# Part d'un état dans les filières retenues, au prorata du brut de ses séances et prestations.
		retenus = []
		for e in etats:
			lignes = frappe.get_all("Etat Vacation Ligne", filters={"parent": e.name}, fields=["filiere", "montant"]) + \
				frappe.get_all("Etat Vacation Prestation", filters={"parent": e.name}, fields=["filiere", "montant"])
			total = sum(flt(l.montant) for l in lignes)
			part = (sum(flt(l.montant) for l in lignes if l.filiere in filieres) / total) if total else 0
			if part:
				retenus.append({k: (flt(v) * part if k in ("net_a_payer", "acompte_deduit", "verse", "reste") else v)
								for k, v in e.items()})
		etats = retenus
	du = sum(flt(e["net_a_payer"]) + flt(e["acompte_deduit"]) for e in etats)
	verse = sum(flt(e["verse"]) + flt(e["acompte_deduit"]) for e in etats)
	reste = sum(flt(e["reste"]) for e in etats)
	cf = {"academic_year": academic_year, "statut": ["!=", "Résiliée"]}
	if teacher:
		cf["teacher"] = teacher
	engage = flt(sum(frappe.get_all("Convention Vacation", filters=cf, pluck="montant_previsionnel"))) \
		if facultes is None and filieres is None and not semestre else None
	return {"engage_conventions": round(engage, 2) if engage is not None else None, "du": round(du, 2),
			"paye": round(verse, 2), "reste": round(reste, 2), "etats": len(etats)}


# ---------------------------------------------------------------------- #
#  Acomptes
# ---------------------------------------------------------------------- #
def valider_acompte(doc):
	if flt(doc.montant) <= 0:
		frappe.throw(_("Indiquez le montant de l'acompte."))
	doc.verse_par = doc.verse_par or frappe.session.user
	if not doc.convention:
		doc.convention = frappe.db.get_value("Convention Vacation", {"teacher": doc.teacher, "academic_year": doc.academic_year,
																	 "statut": ["!=", "Résiliée"]}, "name")


def acompte_cree(doc, method=None):
	emettre("vacation_versement", [_user_enseignant(doc.teacher)],
			_("Acompte sur vos vacations : {0}").format(_montant(doc.montant)),
			_("Il sera déduit de vos prochains états de vacation."), lien="/app/mes-documents-enseignant",
			reference=("Acompte Vacation", doc.name), cle=f"acompte:{doc.name}")


# ---------------------------------------------------------------------- #
#  Documents
# ---------------------------------------------------------------------- #
def contexte_etat(doc, devise=None):
	"""Bloc « vacations » (et « paiement ») d'un document enseignant à partir d'un état figé."""
	from udshed.utils.actes import date_longue, en_lettres, montant

	devise = devise or _devise()
	groupes = {}
	for l in doc.lignes:
		cle = (l.cours, l.type_seance, flt(l.taux))
		g = groupes.setdefault(cle, {"intitule": l.intitule, "classes": l.classe, "type": l.type_seance,
									 "heures": 0.0, "taux": flt(l.taux), "montant": 0.0})
		g["heures"] += flt(l.heures)
		g["montant"] += flt(l.montant)
	h = lambda v: f"{round(flt(v), 2):g}".replace(".", ",")  # noqa: E731
	lignes = [{"intitule": g["intitule"], "classes": g["classes"], "type": g["type"], "fait": h(g["heures"]),
			   "prevu": "", "planifie": "", "avancement": "", "taux": montant(g["taux"], devise),
			   "montant": montant(g["montant"], devise)} for g in groupes.values()]
	for p in doc.prestations:
		lignes.append({"intitule": p.prestation + (f" — {p.description}" if p.description else ""), "classes": "",
					   "type": _("Prestation"), "fait": h(p.quantite), "prevu": "", "planifie": "", "avancement": "",
					   "taux": montant(p.montant_unitaire, devise), "montant": montant(p.montant, devise)})
	versements = [{"date": date_longue(v.date), "montant": montant(v.montant, devise), "moyen": v.moyen or "",
				   "reference": v.reference or ""} for v in doc.versements]
	dernier = doc.versements[-1] if doc.versements else None
	vac = frappe._dict({
		"heures_prevues": "", "heures_faites": h(doc.heures),
		"taux": montant(flt(doc.brut) / flt(doc.heures), devise) if flt(doc.heures) else "",
		"brut": montant(doc.brut, devise), "retenue": montant(doc.retenue, devise),
		"taux_retenue": f"{flt(doc.taux_retenue):g} %".replace(".", ","), "net": montant(doc.net, devise),
		"net_lettres": en_lettres(doc.net_a_payer, devise), "devise": devise, "lignes": lignes,
		"acompte": montant(doc.acompte_deduit, devise), "net_a_payer": montant(doc.net_a_payer, devise),
		"verse": montant(doc.verse, devise), "reste": montant(doc.reste, devise),
	})
	paiement = frappe._dict({
		"etat": doc.name, "statut": doc.statut, "periode": f"{doc.semestre} {doc.academic_year}",
		"faculte": frappe.db.get_value("Faculty", doc.faculte, "faculty_name") or doc.faculte or "",
		"net_a_payer": vac.net_a_payer, "verse": vac.verse, "verse_lettres": en_lettres(doc.verse, devise),
		"reste": vac.reste, "acompte": vac.acompte, "brut": vac.brut, "retenue": vac.retenue,
		"dernier_versement": date_longue(dernier.date) if dernier else "",
		"versements": versements,
	})
	return vac, paiement


def contexte_lot(lot):
	from udshed.utils.actes import date_longue, en_lettres, montant

	doc = frappe.get_doc("Lot Paiement Vacation", lot)
	devise = frappe.db.get_single_value("Udshed Setting", "devise")
	etats = frappe.get_all("Etat Vacation", filters={"lot": lot, "statut": ["!=", ANNULE]},
						   fields=["name", "teacher", "nom_enseignant", "statut", "heures", "brut", "retenue",
								   "acompte_deduit", "net_a_payer", "verse", "reste"], order_by="nom_enseignant asc")
	lignes = []
	for i, e in enumerate(etats, 1):
		t = frappe.db.get_value("Teacher", e.teacher, ["grade", "titre"], as_dict=True) or {}
		lignes.append({"num": i, "enseignant": e.nom_enseignant or e.teacher, "titre": t.get("titre") or t.get("grade") or "",
					   "heures": f"{round(flt(e.heures), 2):g}".replace(".", ","), "brut": montant(e.brut, devise),
					   "retenue": montant(e.retenue, devise), "acompte": montant(e.acompte_deduit, devise),
					   "net": montant(e.net_a_payer, devise), "verse": montant(e.verse, devise),
					   "reste": montant(e.reste, devise), "statut": _(e.statut), "emargement": ""})
	somme = lambda k: sum(flt(e[k]) for e in etats)  # noqa: E731
	from udshed.utils import documents

	return {
		"reference": doc.name,
		"lot": frappe._dict(numero=doc.name, libelle=doc.libelle, semestre=doc.semestre, annee=doc.academic_year,
							faculte=frappe.db.get_value("Faculty", doc.faculte, "faculty_name") or doc.faculte,
							debut=date_longue(doc.date_debut), fin=date_longue(doc.date_fin)),
		"annee": doc.academic_year, "semestre": doc.semestre,
		"totaux": frappe._dict(etats=len(etats), heures=f"{round(somme('heures'), 2):g}".replace(".", ","),
							   brut=montant(somme("brut"), devise), retenue=montant(somme("retenue"), devise),
							   net=montant(somme("net_a_payer"), devise), verse=montant(somme("verse"), devise),
							   reste=montant(somme("reste"), devise),
							   net_lettres=en_lettres(somme("net_a_payer"), devise)),
		"tableaux": {"etats": {"colonnes": documents.TYPES["État de paiement des vacations"]["tableaux"]["etats"][1],
							   "lignes": lignes}},
	}


@frappe.whitelist()
def etat_de_paiement(lot):
	"""État de paiement groupé du lot (bordereau pour la comptabilité), au modèle de l'éditeur."""
	_exiger(ROLES_LECTURE, _("Accès refusé."))
	from udshed.utils import documents

	documents.imprimer("État de paiement des vacations", contexte_lot(lot), f"Etat-paiement-{lot}.pdf")
