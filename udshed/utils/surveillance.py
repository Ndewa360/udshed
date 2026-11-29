# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Surveillance des examens, contrôles continus et concours.

Groupes de surveillance (« Groupe Surveillance ») : enseignants PERMANENTS d'une même faculté, marqués
« Peut surveiller les examens » sur leur fiche.

Plan de surveillance (« Plan Surveillance ») : sur une plage de dates précise, les groupes passent à
tour de rôle (cycle rotatif) par créneau (demi-journée) ou par jour ; on peut ne garder que les
créneaux où une épreuve est programmée. Le plan publié prévient chaque surveillant de ses dates ; la
fiche de répartition (modèle « Répartition des groupes de surveillance ») se télécharge.

Surveillance d'une épreuve (« Surveillance Examen ») : date, lieu, type, surveillants. Les surveillants
viennent du groupe du plan, ou sont TIRÉS AU SORT parmi les enseignants qui peuvent surveiller (libres
à cette heure, les moins sollicités de l'année d'abord). Après l'épreuve, un surveillant rédige le
rapport (présents, copies, incidents). L'« État des surveillances » (date, lieu, type, rapport, noms des
surveillants) se télécharge par faculté et par période.
"""

import random
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, get_time, getdate

from udshed.notifications import emettre

ROLES_GESTION = {"System Manager", "Doyen", "Vice-Doyen", "Agent de scolarité", "Registration Manager"}
JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
CRENEAUX_DEFAUT = [("Matin", "08:00:00", "12:00:00"), ("Après-midi", "13:00:00", "17:00:00")]
TYPES_EVALUATION = ("Controlle Continue (CC)", "Examen de session normal", "Examen de rattrapage")


def _exiger_gestion(faculte=None):
	from udshed.perimetre_hooks import _facultes_autorisees

	user = frappe.session.user
	if user != "Administrator" and not (set(frappe.get_roles(user)) & ROLES_GESTION):
		frappe.throw(_("Réservé au décanat et à la scolarité."), frappe.PermissionError)
	facs = _facultes_autorisees(user)
	if faculte and facs is not None and faculte not in facs:
		frappe.throw(_("Cette faculté n'est pas dans votre périmètre."), frappe.PermissionError)


def _nom(teacher):
	return frappe.db.get_value("Teacher", teacher, "full_name") or teacher


def _hh(t):
	return str(t or "")[:5]


# ---------------------------------------------------------------------- #
#  Validations
# ---------------------------------------------------------------------- #
def valider_groupe(doc):
	vus, erreurs = set(), []
	for r in doc.membres:
		if r.teacher in vus:
			frappe.throw(_("{0} figure deux fois dans le groupe.").format(_nom(r.teacher)))
		vus.add(r.teacher)
		t = frappe.db.get_value("Teacher", r.teacher, ["status", "peut_surveiller", "faculte", "full_name"], as_dict=True) or {}
		if t.get("status") != "Permanent" or not cint(t.get("peut_surveiller")) or t.get("faculte") != doc.faculte:
			erreurs.append(t.get("full_name") or r.teacher)
	if erreurs:
		frappe.throw(_("Seuls les enseignants permanents de la faculté marqués « Peut surveiller les examens » forment "
					   "un groupe de surveillance : {0}.").format(", ".join(erreurs)), title=_("Groupe de surveillance"))
	if cint(doc.actif) and vus:
		autres = frappe.db.sql("""
			select m.teacher, g.libelle from `tabMembre Groupe Surveillance` m
			inner join `tabGroupe Surveillance` g on g.name = m.parent
			where g.name != %(nom)s and g.actif = 1 and g.faculte = %(fac)s and g.academic_year = %(annee)s
				and m.teacher in %(t)s""", {"nom": doc.name or "", "fac": doc.faculte, "annee": doc.academic_year,
											"t": tuple(vus)}, as_dict=True)
		if autres:
			frappe.throw(_("Déjà membre d'un autre groupe actif : {0}.").format(
				", ".join(f"{_nom(a.teacher)} ({a.libelle})" for a in autres)))


def valider_plan(doc):
	if getdate(doc.date_debut) > getdate(doc.date_fin):
		frappe.throw(_("La date de début doit précéder la date de fin."))
	vus = set()
	for r in doc.groupes:
		if r.groupe in vus:
			frappe.throw(_("Le groupe {0} figure deux fois.").format(r.libelle or r.groupe))
		vus.add(r.groupe)
		g = frappe.db.get_value("Groupe Surveillance", r.groupe, ["faculte", "academic_year"], as_dict=True) or {}
		if g.get("faculte") != doc.faculte or g.get("academic_year") != doc.academic_year:
			frappe.throw(_("Le groupe {0} n'appartient pas à cette faculté ou à cette année.").format(r.libelle or r.groupe))


def valider_surveillance(doc):
	if doc.planning_item:
		p = frappe.db.get_value("Planning Item", doc.planning_item, ["cours", "date", "period", "batiment", "salle",
																	  "academic_year", "type"], as_dict=True)
		if p:
			doc.teaching_unit = doc.teaching_unit or p.cours
			doc.date = doc.date or getdate(p.date)
			doc.academic_year = doc.academic_year or p.academic_year
			doc.batiment = doc.batiment or p.batiment
			if not doc.salle and p.salle:
				doc.salle = frappe.db.get_value("Room", p.salle, "code") or p.salle
			if p.period and not doc.heure_debut:
				h = frappe.db.get_value("Planning Period", p.period, ["heure_de_debut", "heure_de_fin"], as_dict=True) or {}
				doc.heure_debut, doc.heure_fin = h.get("heure_de_debut"), h.get("heure_de_fin")
	if doc.teaching_unit:
		tu = frappe.db.get_value("Teaching Unit", doc.teaching_unit, ["intitule_cours", "academic_year"], as_dict=True) or {}
		doc.intitule = doc.intitule or tu.get("intitule_cours")
		doc.academic_year = doc.academic_year or tu.get("academic_year")
		if not doc.faculte:
			filiere = frappe.db.get_value("Course Field of study level item", {"parent": doc.teaching_unit}, "filiere")
			doc.faculte = frappe.db.get_value("Field of study", filiere, "faculte") if filiere else None
	if doc.concours:
		doc.intitule = doc.intitule or frappe.db.get_value("Concours", doc.concours, "titre")
	if doc.heure_debut and doc.heure_fin and get_time(doc.heure_debut) >= get_time(doc.heure_fin):
		frappe.throw(_("L'heure de fin doit suivre l'heure de début."))
	vus = set()
	for r in doc.surveillants:
		if r.teacher in vus:
			frappe.throw(_("{0} figure deux fois parmi les surveillants.").format(_nom(r.teacher)))
		vus.add(r.teacher)
	if doc.has_value_changed("rapport") and (doc.rapport or "").strip():
		doc.rapport_par = frappe.session.user


# ---------------------------------------------------------------------- #
#  Plan de surveillance : rotation
# ---------------------------------------------------------------------- #
def creneaux(plan):
	"""[(date, libellé, début, fin)] de la plage du plan selon le rythme et les jours retenus."""
	if plan.rythme == "Jour":
		modele = [(_("Journée"), None, None, None)]
	elif plan.calendrier:
		modele = [(p.libelle or f"{_hh(p.heure_de_debut)}-{_hh(p.heure_de_fin)}", p.heure_de_debut, p.heure_de_fin, p.name)
				  for p in sorted(frappe.get_doc("Calendar Planing", plan.calendrier).heure_planification,
								  key=lambda p: str(p.heure_de_debut))]
	else:
		modele = [(lib, d, f, None) for lib, d, f in CRENEAUX_DEFAUT]
	epreuves = _epreuves(plan) if cint(plan.seulement_jours_epreuve) else None
	res, jour, fin = [], getdate(plan.date_debut), getdate(plan.date_fin)
	while jour <= fin:
		wd = jour.weekday()
		if (wd < 5) or (wd == 5 and cint(plan.inclure_samedi)) or (wd == 6 and cint(plan.inclure_dimanche)):
			for lib, debut, fin_h, period in modele:
				if epreuves is not None:
					cles = epreuves.get(jour)
					# Pas d'épreuve ce jour-là ; ou, avec les créneaux du planning, pas d'épreuve sur ce créneau.
					if not cles or (period and period not in cles):
						continue
				res.append((jour, lib, debut, fin_h))
		jour += timedelta(days=1)
	return res


def _epreuves(plan):
	"""{date: {créneaux}} des examens, CC et rattrapages programmés dans les classes de la faculté."""
	filieres = frappe.get_all("Field of study", filters={"faculte": plan.faculte}, pluck="name")
	cours = frappe.get_all("Course Field of study level item", filters={"filiere": ["in", filieres or [""]]},
						   pluck="parent", distinct=True)
	res = {}
	for s in frappe.get_all("Planning Item", filters={
			"cours": ["in", cours or [""]], "type": ["in", list(TYPES_EVALUATION)], "status": ["!=", "Annulée"],
			"date": ["between", [f"{plan.date_debut} 00:00:00", f"{plan.date_fin} 23:59:59"]]},
			fields=["date", "period"]):
		res.setdefault(getdate(s.date), set()).add(s.period)
	return res


def _membres(groupe):
	return ", ".join(r.nom or _nom(r.teacher) for r in frappe.get_doc("Groupe Surveillance", groupe).membres)


@frappe.whitelist()
def generer_rotation(plan):
	doc = frappe.get_doc("Plan Surveillance", plan)
	_exiger_gestion(doc.faculte)
	groupes = [r.groupe for r in doc.groupes if cint(frappe.db.get_value("Groupe Surveillance", r.groupe, "actif"))]
	if not groupes:
		frappe.throw(_("Ajoutez au moins un groupe actif au plan."))
	vides = [g for g in groupes if not frappe.db.count("Membre Groupe Surveillance", {"parent": g})]
	if vides:
		frappe.throw(_("Groupe sans membre : {0}.").format(", ".join(vides)))
	membres = {g: _membres(g) for g in groupes}
	doc.set("affectations", [])
	for i, (jour, lib, debut, fin) in enumerate(creneaux(doc)):
		g = groupes[i % len(groupes)]
		doc.append("affectations", {"date": jour, "creneau": lib, "heure_debut": debut, "heure_fin": fin, "groupe": g,
									"membres": membres[g]})
	if not doc.affectations:
		frappe.throw(_("Aucun créneau à couvrir sur cette plage (jours retenus, épreuves programmées)."))
	doc.statut = "Brouillon"
	doc.save()
	return len(doc.affectations)


@frappe.whitelist()
def publier_plan(plan):
	doc = frappe.get_doc("Plan Surveillance", plan)
	_exiger_gestion(doc.faculte)
	if not doc.affectations:
		frappe.throw(_("Générez d'abord la rotation."))
	doc.db_set("statut", "Publié")
	from udshed.notifications.attentes import _user_enseignant

	par_enseignant = {}
	for a in doc.affectations:
		for m in frappe.get_doc("Groupe Surveillance", a.groupe).membres:
			ligne = f"{frappe.utils.format_date(a.date)} — {a.creneau or ''}".strip(" —")
			par_enseignant.setdefault(m.teacher, []).append(ligne)
	n = 0
	for teacher, dates in par_enseignant.items():
		n += emettre("surveillance_plan", [_user_enseignant(teacher)],
					 _("Surveillance des examens : {0}").format(doc.libelle),
					 "<br>".join(frappe.utils.escape_html(d) for d in dates),
					 lien="/app/mes-documents-enseignant", reference=("Plan Surveillance", doc.name),
					 cle=f"{doc.name}:{teacher}:{len(dates)}")
	return n


@frappe.whitelist()
def telecharger_repartition(plan):
	from udshed.utils import documents

	doc = frappe.get_doc("Plan Surveillance", plan)
	_exiger_lecture(doc.faculte)
	groupes = []
	for r in doc.groupes:
		g = frappe.get_doc("Groupe Surveillance", r.groupe)
		chefs = [m.nom or _nom(m.teacher) for m in g.membres if m.role == "Chef de groupe"]
		groupes.append({"groupe": g.libelle, "chef": ", ".join(chefs),
						"membres": ", ".join(m.nom or _nom(m.teacher) for m in g.membres if m.role != "Chef de groupe"),
						"effectif": len(g.membres)})
	lignes = [{"num": i + 1, "date": frappe.utils.format_date(a.date), "jour": JOURS[getdate(a.date).weekday()],
			   "creneau": a.creneau or "", "horaire": f"{_hh(a.heure_debut)} - {_hh(a.heure_fin)}" if a.heure_debut else "",
			   "groupe": frappe.db.get_value("Groupe Surveillance", a.groupe, "libelle") or a.groupe, "membres": a.membres or ""}
			  for i, a in enumerate(doc.affectations)]
	ctx = {
		"annee": doc.academic_year,
		"plan": frappe._dict(libelle=doc.libelle, faculte=frappe.db.get_value("Faculty", doc.faculte, "faculty_name") or doc.faculte,
							 periode=_("du {0} au {1}").format(frappe.utils.format_date(doc.date_debut),
															  frappe.utils.format_date(doc.date_fin)),
							 rythme=doc.rythme, statut=doc.statut),
		"tableaux": {
			"groupes": {"colonnes": documents.TYPES["Répartition des groupes de surveillance"]["tableaux"]["groupes"][1],
						"lignes": groupes},
			"repartition": {"colonnes": documents.TYPES["Répartition des groupes de surveillance"]["tableaux"]["repartition"][1],
							"lignes": lignes},
		},
	}
	documents.imprimer("Répartition des groupes de surveillance", ctx, f"Repartition-surveillance-{doc.name}.pdf")


def _exiger_lecture(faculte):
	from udshed.perimetre_hooks import _facultes_autorisees

	user = frappe.session.user
	roles = set(frappe.get_roles(user))
	if user != "Administrator" and not (roles & (ROLES_GESTION | {"Directeur des Affaires Académiques", "Coordonateur"})):
		frappe.throw(_("Accès refusé."), frappe.PermissionError)
	facs = _facultes_autorisees(user)
	if faculte and facs is not None and faculte not in facs:
		frappe.throw(_("Cette faculté n'est pas dans votre périmètre."), frappe.PermissionError)


# ---------------------------------------------------------------------- #
#  Surveillance d'une épreuve
# ---------------------------------------------------------------------- #
def _chevauche(d1, f1, d2, f2):
	if not (d1 and f1 and d2 and f2):
		return True  # horaire inconnu : même journée = conflit possible
	return get_time(d1) < get_time(f2) and get_time(d2) < get_time(f1)


def _occupes(date, debut, fin, sauf=None):
	"""Enseignants déjà pris à cette heure : une autre surveillance ou un cours du planning."""
	occupes = set()
	for s in frappe.get_all("Surveillance Examen", filters={"date": date, "statut": ["!=", "Annulée"], "name": ["!=", sauf or ""]},
							fields=["name", "heure_debut", "heure_fin"]):
		if _chevauche(debut, fin, s.heure_debut, s.heure_fin):
			occupes.update(frappe.get_all("Surveillant Examen", filters={"parent": s.name}, pluck="teacher"))
	for p in frappe.get_all("Planning Item", filters={"date": ["between", [f"{date} 00:00:00", f"{date} 23:59:59"]],
													  "status": ["!=", "Annulée"]}, fields=["cours", "period"]):
		h = frappe.db.get_value("Planning Period", p.period, ["heure_de_debut", "heure_de_fin"], as_dict=True) or {}
		if _chevauche(debut, fin, h.get("heure_de_debut"), h.get("heure_de_fin")):
			occupes.update(frappe.get_all("Course Teacher Item", filters={"parent": p.cours}, pluck="enseignant"))
	return occupes


def eligibles(doc, toutes_facultes=False):
	filtres = {"status": "Permanent", "peut_surveiller": 1}
	if not toutes_facultes and doc.type_epreuve != "Concours":
		filtres["faculte"] = doc.faculte
	candidats = set(frappe.get_all("Teacher", filters=filtres, pluck="name"))
	deja = {r.teacher for r in doc.surveillants}
	if doc.teaching_unit:  # l'enseignant du cours ne surveille pas son propre examen
		deja.update(frappe.get_all("Course Teacher Item", filters={"parent": doc.teaching_unit}, pluck="enseignant"))
	return sorted(candidats - deja - _occupes(doc.date, doc.heure_debut, doc.heure_fin, doc.name))


def charge(teachers, academic_year):
	"""Nombre de surveillances de chaque enseignant dans l'année (répartition équitable)."""
	res = {t: 0 for t in teachers}
	for r in frappe.db.sql("""select s.teacher, count(*) n from `tabSurveillant Examen` s
			inner join `tabSurveillance Examen` e on e.name = s.parent
			where e.academic_year = %s and e.statut != 'Annulée' group by s.teacher""", academic_year, as_dict=True):
		if r.teacher in res:
			res[r.teacher] = r.n
	return res


@frappe.whitelist()
def tirer_au_sort(surveillance, nombre=None, toutes_facultes=0):
	doc = frappe.get_doc("Surveillance Examen", surveillance)
	_exiger_gestion(doc.faculte)
	nombre = cint(nombre) or cint(doc.nombre_surveillants) or cint(
		frappe.db.get_single_value("Udshed Setting", "surveillants_par_salle")) or 2
	besoin = nombre - len(doc.surveillants)
	if besoin <= 0:
		frappe.throw(_("Le nombre de surveillants est déjà atteint."))
	pool = eligibles(doc, cint(toutes_facultes))
	if not pool:
		frappe.throw(_("Aucun enseignant libre ne peut surveiller à cette heure (permanents marqués « Peut surveiller »)."))
	random.shuffle(pool)
	n_par_enseignant = charge(pool, doc.academic_year)
	pool.sort(key=lambda t: n_par_enseignant.get(t, 0))  # tri stable : hasard entre égaux, moins sollicités d'abord
	chef = any(r.role == "Chef de salle" for r in doc.surveillants)
	for t in pool[:besoin]:
		doc.append("surveillants", {"teacher": t, "role": "Surveillant" if chef else "Chef de salle"})
		chef = True
	doc.nombre_surveillants = nombre
	doc.save()
	return [r.teacher for r in doc.surveillants]


@frappe.whitelist()
def depuis_plan(surveillance):
	doc = frappe.get_doc("Surveillance Examen", surveillance)
	_exiger_gestion(doc.faculte)
	affectations = frappe.db.sql("""
		select a.groupe, a.heure_debut, a.heure_fin from `tabAffectation Surveillance` a
		inner join `tabPlan Surveillance` p on p.name = a.parent
		where p.faculte = %s and a.date = %s order by p.statut = 'Publié' desc, p.modified desc""",
								 (doc.faculte, doc.date), as_dict=True)
	choix = next((a for a in affectations if _chevauche(doc.heure_debut, doc.heure_fin, a.heure_debut, a.heure_fin)), None)
	if not choix:
		frappe.throw(_("Aucun groupe du plan de surveillance n'est prévu à cette date et à cette heure."))
	doc.groupe = choix.groupe
	doc.set("surveillants", [])
	for m in frappe.get_doc("Groupe Surveillance", choix.groupe).membres:
		doc.append("surveillants", {"teacher": m.teacher,
									"role": "Chef de salle" if m.role == "Chef de groupe" else "Surveillant"})
	doc.save()
	return choix.groupe


@frappe.whitelist()
def prevenir(surveillance):
	doc = frappe.get_doc("Surveillance Examen", surveillance)
	_exiger_gestion(doc.faculte)
	from udshed.notifications.attentes import _user_enseignant

	lieu = " — ".join(x for x in [frappe.db.get_value("Building", doc.batiment, "batiment") if doc.batiment else "",
								  doc.salle] if x)
	quand = f"{frappe.utils.format_date(doc.date)} {_hh(doc.heure_debut)}{(' - ' + _hh(doc.heure_fin)) if doc.heure_fin else ''}"
	n = 0
	for r in doc.surveillants:
		n += emettre("surveillance_designation", [_user_enseignant(r.teacher)],
					 _("Surveillance : {0} — {1}").format(doc.intitule or doc.type_epreuve, quand),
					 _("{0}. Lieu : {1}. Rôle : {2}.").format(doc.type_epreuve, lieu or _("à préciser"), r.role),
					 lien="/app/mes-documents-enseignant", reference=("Surveillance Examen", doc.name),
					 cle=f"{doc.name}:{r.teacher}:{doc.date}:{doc.heure_debut}")
	return n


# ---------------------------------------------------------------------- #
#  Espace enseignant : mes surveillances et rapport
# ---------------------------------------------------------------------- #
def _moi():
	from udshed import perimetre_hooks

	return perimetre_hooks._teacher_de(frappe.session.user)


@frappe.whitelist()
def mes_surveillances():
	teacher = _moi()
	if not teacher:
		return {"surveillances": [], "plans": []}
	noms = frappe.get_all("Surveillant Examen", filters={"teacher": teacher, "parenttype": "Surveillance Examen"},
						  pluck="parent")
	surveillances = frappe.get_all("Surveillance Examen", filters={"name": ["in", noms or [""]], "statut": ["!=", "Annulée"],
																	"date": [">=", frappe.utils.add_days(frappe.utils.nowdate(), -30)]},
								   fields=["name", "type_epreuve", "intitule", "date", "heure_debut", "heure_fin", "salle",
										   "statut", "rapport"], order_by="date asc")
	for s in surveillances:
		s["role"] = frappe.db.get_value("Surveillant Examen", {"parent": s.name, "teacher": teacher}, "role")
		s["rapport_fait"] = bool(s.pop("rapport"))
	groupes = frappe.get_all("Membre Groupe Surveillance", filters={"teacher": teacher}, pluck="parent")
	plans = frappe.db.sql("""
		select a.date, a.creneau, a.heure_debut, a.heure_fin, g.libelle groupe, p.libelle plan
		from `tabAffectation Surveillance` a
		inner join `tabPlan Surveillance` p on p.name = a.parent and p.statut = 'Publié'
		inner join `tabGroupe Surveillance` g on g.name = a.groupe
		where a.groupe in %s and a.date >= %s order by a.date asc""",
						  (tuple(groupes or [""]), frappe.utils.nowdate()), as_dict=True)
	return {"surveillances": surveillances, "plans": plans}


@frappe.whitelist(methods=["POST"])
def rediger_rapport(surveillance, rapport, incidents=None, nb_presents=None, nb_copies=None):
	doc = frappe.get_doc("Surveillance Examen", surveillance)
	teacher = _moi()
	surveillant = teacher and any(r.teacher == teacher for r in doc.surveillants)
	if not surveillant:
		_exiger_gestion(doc.faculte)
	if not (rapport or "").strip():
		frappe.throw(_("Rédigez le rapport de surveillance."))
	doc.rapport, doc.incidents = rapport, incidents or ""
	doc.nb_presents, doc.nb_copies = cint(nb_presents) or doc.nb_presents, cint(nb_copies) or doc.nb_copies
	doc.statut = "Effectuée"
	doc.save(ignore_permissions=True)
	return True


@frappe.whitelist()
def telecharger_etat(faculte, debut, fin, type_epreuve=None):
	from udshed.utils import documents

	_exiger_lecture(faculte)
	filtres = {"faculte": faculte, "date": ["between", [debut, fin]], "statut": ["!=", "Annulée"]}
	if type_epreuve:
		filtres["type_epreuve"] = type_epreuve
	lignes = []
	for i, s in enumerate(frappe.get_all("Surveillance Examen", filters=filtres, order_by="date asc, heure_debut asc",
										  fields=["name", "date", "heure_debut", "heure_fin", "type_epreuve", "intitule",
												  "batiment", "salle", "rapport", "incidents", "nb_presents", "nb_copies"])):
		noms = [f"{r.nom or _nom(r.teacher)}{' (chef)' if r.role == 'Chef de salle' else ''}{'' if cint(r.present) else ' — absent'}"
				for r in frappe.get_all("Surveillant Examen", filters={"parent": s.name},
										fields=["teacher", "nom", "role", "present"], order_by="idx")]
		lieu = " — ".join(x for x in [frappe.db.get_value("Building", s.batiment, "batiment") if s.batiment else "", s.salle] if x)
		rapport = " ".join(x for x in [
			_("Présents : {0}.").format(s.nb_presents) if s.nb_presents else "",
			_("Copies : {0}.").format(s.nb_copies) if s.nb_copies else "",
			_("Incidents : {0}.").format(s.incidents) if s.incidents else "", s.rapport or ""] if x)
		lignes.append({"num": i + 1, "date": frappe.utils.format_date(s.date),
					   "horaire": f"{_hh(s.heure_debut)} - {_hh(s.heure_fin)}" if s.heure_debut else "",
					   "type": s.type_epreuve, "epreuve": s.intitule or "", "lieu": lieu, "surveillants": ", ".join(noms),
					   "rapport": rapport or _("Rapport non rédigé")})
	ctx = {
		"faculte": frappe.db.get_value("Faculty", faculte, "faculty_name") or faculte,
		"periode": _("du {0} au {1}").format(frappe.utils.format_date(debut), frappe.utils.format_date(fin)),
		"stats": frappe._dict(total=len(lignes), sans_rapport=sum(1 for l in lignes if l["rapport"] == _("Rapport non rédigé"))),
		"tableaux": {"surveillances": {"colonnes": documents.TYPES["État des surveillances"]["tableaux"]["surveillances"][1],
									   "lignes": lignes}},
	}
	documents.imprimer("État des surveillances", ctx, f"Etat-surveillances-{faculte}.pdf")
