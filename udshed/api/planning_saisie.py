# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Saisie rapide du planning : aide au choix, contrôle avant enregistrement, déplacement, copie,
répétition hebdomadaire et annulation.

Aucune règle nouvelle : toute écriture passe par le DocType Planning Item (conflits de classe,
d'enseignant, de salle, stages, événements, dimanche, matériel) et par les mêmes droits que
udshed.api.planning_calendar (create_planning / update_planning / delete_planning).
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate

from udshed.api import planning_calendar as pc
from udshed.api import planning_permission
from udshed.utils import jours_planning, types_seance

# Volumes de la grille et types de séance correspondants.
TYPES_GRILLE = (
	("CM", "nombre_dheure_cm", types_seance.CM),
	("TD", "nombre_dheure_td", types_seance.TD),
	("TP", "nombre_dheure_tp", types_seance.TP),
)
CODE_DU_TYPE = {types_seance.CM: "CM", types_seance.TD: "TD", types_seance.TP: "TP"}
# Champs recopiés d'une séance (copie, répétition, rétablissement).
CHAMPS_SEANCE = ("cours", "type", "academic_year", "mode", "enseignant", "batiment", "salle", "pendant_stage")
CHAMPS_RETABLIS = CHAMPS_SEANCE + ("date", "period", "status", "pointage_manuel", "cahier_contenu", "cahier_travaux",
								   "compte_rendu", "cahier_rempli_par", "cahier_rempli_le", "cahier_vise_par", "cahier_vise_le")
MAX_SEMAINES = 60


def _lecture(academic_year, filiere=None, niveau=None):
	planning_permission.assert_can_view_planning(academic_year, None, filiere, niveau, None, require_filters=False)


def _droit_sur(doc, filiere=None, niveau=None):
	"""Même contrôle que la modification d'une séance depuis la page Planning."""
	return pc._verifier_droit_planifier(doc.academic_year, doc.cours, filiere, niveau)


def _materiels(nom):
	if not frappe.db.table_exists("Planning Materiel"):
		return []
	return [{"materiel": m.materiel, "quantite": cint(m.quantite) or 1} for m in frappe.get_all(
		"Planning Materiel", filters={"parent": nom, "parenttype": "Planning Item"}, fields=["materiel", "quantite"])]


# ---------------------------------------------------------------------- #
#  Heures restantes d'un cours (cours liés compris : un seul enseignement)
# ---------------------------------------------------------------------- #
def heures_cours(teaching_unit, academic_year=None, cache=None):
	"""{"CM": {prevues, planifiees, reste}, …, "reste": total} : volume de la grille et heures programmées."""
	from udshed.utils.planning_conflits import groupe_du_cours

	cache = cache if cache is not None else {}
	tu = frappe.db.get_value("Teaching Unit", teaching_unit,
							 ["academic_year", "nombre_dheure_cm", "nombre_dheure_td", "nombre_dheure_tp"], as_dict=True) or {}
	annee = academic_year or tu.get("academic_year")
	planifiees = {"CM": 0.0, "TD": 0.0, "TP": 0.0}
	for s in frappe.get_all("Planning Item", filters={"cours": ["in", list(groupe_du_cours(teaching_unit))],
													  "academic_year": annee, "status": ["!=", "Annulée"]},
							fields=["type", "period"]):
		code = CODE_DU_TYPE.get(types_seance.normaliser_planning(s.type))
		if code:
			planifiees[code] += pc._period_hours(s.period, cache)
	res, reste = {}, 0.0
	for code, champ, _type in TYPES_GRILLE:
		prevues = frappe.utils.flt(tu.get(champ))
		r = max(prevues - planifiees[code], 0.0)
		res[code] = {"prevues": prevues, "planifiees": round(planifiees[code], 2), "reste": round(r, 2)}
		reste += r
	res["reste"] = round(reste, 2)
	res["prevues"] = sum(res[c]["prevues"] for c, *_r in TYPES_GRILLE)
	return res


def _h(valeur):
	return pc._format_hours(valeur)


def resume_heures(h):
	"""« reste 12 h (CM 8, TD 4) », « terminé », ou "" sans volume dans la grille."""
	if not h["prevues"]:
		return ""
	if not h["reste"]:
		return _("terminé")
	detail = ", ".join(f"{c} {_h(h[c]['reste'])}" for c, *_r in TYPES_GRILLE if h[c]["reste"])
	return _("reste {0} h ({1})").format(_h(h["reste"]), detail)


def _enseignants_par_type(teaching_unit):
	"""{"CM": [teacher…], …} d'après la grille (type de cours de chaque enseignant)."""
	res = {}
	for r in frappe.get_all("Course Teacher Item", filters={"parent": teaching_unit, "parenttype": "Teaching Unit"},
							fields=["enseignant", "type_de_cours"], order_by="idx asc"):
		code = CODE_DU_TYPE.get(types_seance.normaliser_planning(r.type_de_cours), "CM")
		if r.enseignant and r.enseignant not in res.setdefault(code, []):
			res[code].append(r.enseignant)
	return res


# ---------------------------------------------------------------------- #
#  Liste des cours de la fenêtre (champ « Cours »)
# ---------------------------------------------------------------------- #
@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def cours_query(doctype, txt, searchfield, start, page_len, filters):
	"""Cours proposables pour une séance de la classe, avec les heures restantes et les enseignants ; ceux qui
	restent à programmer d'abord. Comprend les cours liés (cours commun planifié via une autre grille) et le cours
	de la séance ouverte (`courant`) : une séance affichée dans la grille garde toujours son cours, même vue par
	enseignant ou depuis une classe qui n'est pas celle de son cours."""
	filters = filters or {}
	annee, filiere, niveau = filters.get("academic_year"), filters.get("filiere"), filters.get("niveau")
	_lecture(annee, filiere, niveau)
	noms = set()
	if filiere and niveau:
		noms.update(frappe.get_all("Course Field of study level item", filters={
			"parenttype": "Teaching Unit", "filiere": filiere, "niveau": niveau}, pluck="parent"))
		noms.update(pc._cours_lies_a_la_classe(annee, filiere, niveau))
	courant = filters.get("courant")
	if courant:
		noms.add(courant)
	if not noms:
		return []
	tu = frappe.qb.DocType("Teaching Unit")
	q = (frappe.qb.from_(tu).select(tu.name, tu.intitule_cours, tu.course)
		 .where(tu.name.isin(list(noms)) & (tu.academic_year == annee)))
	if txt:
		q = q.where(tu.intitule_cours.like(f"%{txt}%") | tu.name.like(f"%{txt}%") | tu.course.like(f"%{txt}%"))
	cache, lignes = {}, []
	for nom, intitule, code in q.distinct().run():
		h = heures_cours(nom, filters.get("academic_year"), cache)
		profs = sorted({t for ts in _enseignants_par_type(nom).values() for t in ts})
		noms = ", ".join(pc._format_teacher(t, {}) for t in profs[:2]) + (" …" if len(profs) > 2 else "")
		description = " · ".join(x for x in (intitule or intitule_cours(nom), resume_heures(h), noms) if x)
		termine = bool(h["prevues"]) and not h["reste"]
		lignes.append((termine, (intitule or "").lower(), nom, description))
	lignes.sort()
	return [(nom, description) for _t, _i, nom, description in lignes][cint(start):cint(start) + cint(page_len or 20)]


# ---------------------------------------------------------------------- #
#  Salles avec leur disponibilité
# ---------------------------------------------------------------------- #
def intitule_cours(teaching_unit):
	"""Intitulé d'un cours de la grille, sinon celui du catalogue."""
	tu = frappe.db.get_value("Teaching Unit", teaching_unit, ["intitule_cours", "course"], as_dict=True) or {}
	return tu.get("intitule_cours") or frappe.db.get_value("Course", tu.get("course"), "intitule") or teaching_unit


def occupation_salles(day, period, exclure=None):
	"""{salle: occupant} sur ce créneau : séances (hors annulées et en ligne) et événements."""
	from udshed.utils import evenements
	from udshed.utils.planning_conflits import periodes_qui_se_chevauchent

	jour = getdate(day)
	occupe = {}
	filtres = [["date", ">=", jour], ["date", "<", add_days(jour, 1)], ["period", "in", periodes_qui_se_chevauchent(period)],
			   ["salle", "is", "set"], ["status", "!=", "Annulée"], ["mode", "!=", "En ligne"]]
	if exclure:
		filtres.append(["name", "!=", exclure])
	for s in frappe.get_all("Planning Item", filters=filtres, fields=["salle", "cours", "type"]):
		if not types_seance.sans_enseignant(s.type):
			occupe[s.salle] = intitule_cours(s.cours)
	for ev in evenements.bloquants(jour, period):
		for salle in evenements.salles_occupees(ev):
			occupe[salle] = ev.titre
	return occupe


@frappe.whitelist()
def salles(batiment, day_of_week=None, half_day=None, planning_item=None):
	"""Salles d'un bâtiment ; avec un créneau, les libres d'abord et l'occupant des autres."""
	planning_permission.assert_can_view_planning(require_filters=False)
	rooms = frappe.get_all("Room", filters={"parent": batiment, "parenttype": "Building"},
						   fields=["name", "code", "etage", "type_de_salle", "capacite"], order_by="code asc")
	occupe = occupation_salles(pc.parse_date(day_of_week), pc._resolve_period(half_day), planning_item) \
		if day_of_week and half_day else None
	res = []
	for r in rooms:
		base = " ".join(x for x in (r.code, r.etage) if x) or r.name
		if r.capacite:
			base += f" · {r.capacite} pl."
		if occupe is None:
			res.append({"value": r.name, "label": base, "libre": None})
		elif r.name in occupe:
			res.append({"value": r.name, "label": _("{0} — occupée : {1}").format(base, occupe[r.name]), "libre": 0})
		else:
			res.append({"value": r.name, "label": _("{0} — libre").format(base), "libre": 1})
	res.sort(key=lambda r: (r["libre"] == 0,))
	return res


# ---------------------------------------------------------------------- #
#  Aide au choix : valeurs proposées pour un cours sur une case
# ---------------------------------------------------------------------- #
def _type_propose(h, est_stage):
	if est_stage:
		return types_seance.STAGE
	for code, _champ, type_ in TYPES_GRILLE:
		if h[code]["reste"]:
			return type_
	for code, _champ, type_ in TYPES_GRILLE:
		if h[code]["prevues"]:
			return type_
	return types_seance.CM


@frappe.whitelist()
def infos_cours(academic_year, cours, filiere=None, niveau=None, day_of_week=None, half_day=None, planning_item=None):
	"""Heures restantes, type proposé, enseignant de chaque type (s'il y en a plusieurs) et salle habituelle."""
	_lecture(academic_year, filiere, niveau)
	from udshed.utils.planning_conflits import groupe_du_cours

	h = heures_cours(cours, academic_year)
	est_stage = bool(frappe.db.get_value("Teaching Unit", cours, "est_un_stage"))
	par_type = _enseignants_par_type(cours)
	tous = {t for ts in par_type.values() for t in ts}
	# Plusieurs enseignants dans la grille : celui du type choisi est proposé ; un seul : la séance garde l'UE.
	enseignants = {c: ts[0] for c, ts in par_type.items() if ts} if len(tous) > 1 else {}
	derniere = frappe.get_all(
		"Planning Item",
		filters={"cours": ["in", list(groupe_du_cours(cours))], "status": ["!=", "Annulée"], "salle": ["is", "set"],
				 "mode": ["!=", "En ligne"], "name": ["!=", planning_item or ""]},
		fields=["batiment", "salle", "mode"], order_by="date desc, creation desc", limit=1)
	salle = derniere[0] if derniere else None
	libre = None
	if salle and day_of_week and half_day:
		libre = salle.salle not in occupation_salles(pc.parse_date(day_of_week), pc._resolve_period(half_day), planning_item)
	return {
		"heures": h, "resume": resume_heures(h), "est_stage": est_stage,
		"type": _type_propose(h, est_stage), "enseignants": enseignants,
		"noms": {t: pc._format_teacher(t, {}) for t in tous},
		"salle": {"batiment": salle.batiment, "salle": salle.salle, "mode": salle.mode,
				  "code": frappe.db.get_value("Room", salle.salle, "code"), "libre": libre} if salle else None,
	}


# ---------------------------------------------------------------------- #
#  Contrôle avant enregistrement (mêmes règles que Planning Item.validate)
# ---------------------------------------------------------------------- #
@frappe.whitelist()
def verifier(academic_year, cours, course_type, day_of_week, half_day, mode="En présentiel", salle=None,
			 enseignant=None, pendant_stage=0, planning_item=None, filiere=None, niveau=None):
	"""Messages qui empêcheraient l'enregistrement de cette séance ; liste vide = créneau libre."""
	from udshed.utils.planning_conflits import conflits

	_lecture(academic_year, filiere, niveau)
	if not (cours and day_of_week and half_day):
		return {"messages": []}
	period, jour = pc._resolve_period(half_day), pc.parse_date(day_of_week)
	type_ = types_seance.normaliser_planning(course_type) or types_seance.CM
	messages = []
	if frappe.db.get_value("Teaching Unit", cours, "est_un_stage"):
		type_ = types_seance.STAGE
	elif type_ == types_seance.STAGE:
		messages.append(_("Seul un cours marqué « Est un stage » peut avoir une séance de type « Stage »."))
	if jour.weekday() >= jours_planning.nombre():
		messages.append(_("Le dimanche n'est pas un jour planifiable."))
	sans_prof = types_seance.sans_enseignant(type_)
	if not sans_prof and not enseignant and not pc._unit_info(cours)["teachers"]:
		messages.append(_("Ce cours n'a pas d'enseignant assigné dans la grille."))
	if not enseignant and not sans_prof:
		enseignant = frappe.db.get_value("Course Teacher Item", {"parent": cours, "parenttype": "Teaching Unit"}, "enseignant")
	salle = None if (mode == "En ligne" or sans_prof) else (salle or None)
	for c in conflits(cours, jour, period, salle=salle, exclure=planning_item or None, type_seance=type_,
					  pendant_stage=bool(cint(pendant_stage)), enseignant=enseignant or None):
		messages.append(frappe.utils.strip_html(c["message"]))
	return {"messages": list(dict.fromkeys(messages))}


# ---------------------------------------------------------------------- #
#  Déplacer, copier, répéter, rétablir, annuler
# ---------------------------------------------------------------------- #
def _nouvelle(doc, jour, period, **valeurs):
	return frappe.get_doc({"doctype": "Planning Item", **{c: doc.get(c) for c in CHAMPS_SEANCE},
						   "date": jour, "period": period, "materiels": _materiels(doc.name), **valeurs})


@frappe.whitelist(methods=["POST"])
def deplacer(planning_item, day_of_week, half_day, filiere=None, niveau=None, copier=0):
	"""Déplace la séance (cahier de texte, pointage et matériel conservés) ou en crée une copie."""
	doc = frappe.get_doc("Planning Item", planning_item)
	_droit_sur(doc, filiere, niveau)
	jour, period = pc.parse_date(day_of_week), pc._resolve_period(half_day)
	if cint(copier):
		copie = _nouvelle(doc, jour, period).insert(ignore_permissions=True)
		return {"name": copie.name, "copie": 1}
	ancien = {"day_of_week": str(pc.parse_date(doc.date)), "half_day": doc.period}
	if ancien == {"day_of_week": str(jour), "half_day": period}:
		return {"name": doc.name, "ancien": ancien}
	doc.date, doc.period = jour, period
	doc.save(ignore_permissions=True)
	return {"name": doc.name, "ancien": ancien}


def instantane(doc):
	"""Ce qu'il faut pour rétablir une séance supprimée (même contenu, nouveau numéro)."""
	return {**{c: doc.get(c) for c in CHAMPS_RETABLIS}, "date": str(doc.date), "materiels": _materiels(doc.name)}


@frappe.whitelist(methods=["POST"])
def retablir(instantane_seance, filiere=None, niveau=None):
	"""Annule une suppression : la séance est recréée telle qu'elle était."""
	donnees = frappe.parse_json(instantane_seance) if isinstance(instantane_seance, str) else instantane_seance
	donnees = {c: donnees.get(c) for c in (*CHAMPS_RETABLIS, "materiels")}
	if not donnees.get("cours") or not frappe.db.exists("Teaching Unit", donnees["cours"]):
		frappe.throw(_("Séance impossible à rétablir : cours introuvable."))
	pc._verifier_droit_planifier(donnees["academic_year"], donnees["cours"], filiere, niveau)
	doc = frappe.get_doc({"doctype": "Planning Item", **donnees, "materiels": donnees.get("materiels") or []})
	doc.insert(ignore_permissions=True)
	return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def supprimer(noms, filiere=None, niveau=None):
	"""Supprime des séances qu'on vient de créer (annulation d'une copie, d'une création, d'une répétition)."""
	noms = frappe.parse_json(noms) if isinstance(noms, str) else (noms or [])
	supprimees = 0
	for nom in noms:
		if not frappe.db.exists("Planning Item", nom):
			continue
		doc = frappe.get_doc("Planning Item", nom)
		_droit_sur(doc, filiere, niveau)
		doc.delete(ignore_permissions=True)
		supprimees += 1
	return {"supprimees": supprimees}


@frappe.whitelist(methods=["POST"])
def repeter(planning_item, jusqu_au, filiere=None, niveau=None, appliquer=0):
	"""Même séance chaque semaine jusqu'à une date. Sans `appliquer` : aperçu, semaine par semaine."""
	from udshed.utils.planning_conflits import conflits

	doc = frappe.get_doc("Planning Item", planning_item)
	_droit_sur(doc, filiere, niveau)
	depart, fin = pc.parse_date(doc.date), getdate(jusqu_au)
	if fin <= depart:
		frappe.throw(_("Choisissez une date après celle de la séance."))
	sans_prof = types_seance.sans_enseignant(doc.type)
	enseignant = doc.enseignant or (None if sans_prof else frappe.db.get_value(
		"Course Teacher Item", {"parent": doc.cours, "parenttype": "Teaching Unit"}, "enseignant"))
	semaines = []
	jour = add_days(depart, 7)
	while jour <= fin and len(semaines) < MAX_SEMAINES:
		motifs = [frappe.utils.strip_html(c["message"]) for c in conflits(
			doc.cours, jour, doc.period, salle=None if doc.mode == "En ligne" else doc.salle, type_seance=doc.type,
			pendant_stage=bool(doc.pendant_stage), enseignant=enseignant)]
		semaines.append({"date": str(jour), "libre": not motifs, "motif": " ".join(dict.fromkeys(motifs))})
		jour = add_days(jour, 7)
	if not cint(appliquer):
		return {"semaines": semaines}
	creees, echecs = [], []
	for s in semaines:
		if not s["libre"]:
			continue
		frappe.db.savepoint("udshed_repeter")
		try:
			creees.append(_nouvelle(doc, s["date"], doc.period).insert(ignore_permissions=True).name)
		except frappe.ValidationError as exc:
			frappe.db.rollback(save_point="udshed_repeter")
			frappe.clear_messages()
			echecs.append({"date": s["date"], "motif": frappe.utils.strip_html(str(exc))})
	return {"semaines": semaines, "creees": creees, "echecs": echecs}
