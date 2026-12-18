# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Occupation du planning par les événements (source unique de vérité).

Un événement « Planifié » couvre une plage : un ou plusieurs jours, en journée entière ou sur une
plage horaire (la même chaque jour). Sur cette plage il occupe :
  - les CLASSES visées (tout l'établissement, ou des facultés, filières, niveaux), si la case
    « Bloque le planning des classes » est cochée ;
  - les SALLES réservées (une salle, plusieurs, ou un bâtiment entier), toujours ;
  - les ENSEIGNANTS de l'établissement qui y interviennent (conférenciers, accompagnateurs…), toujours.

Ce module sert :
  - au contrôle des séances (udshed.utils.planning_conflits) : aucune séance ne peut être programmée
    sur un espace occupé ;
  - à l'enregistrement d'un événement : séances déjà programmées à supprimer, après confirmation ;
  - à l'affichage : calendrier, PDF, e-mails, duplication, salles libres, espace étudiant.
"""

from datetime import time, timedelta

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate
from udshed.modules import si_module

TOUS = "Tout l'établissement"
CHOIX = "Classes choisies"
SALLES = "Salles seulement"
FERIE = "Jour férié"
# Nom donné aux intervenants selon le type d'événement (un jour férié n'en a pas).
INTERVENANTS = {"Conférence": "Conférenciers", "Sortie scolaire": "Accompagnateurs", "Autre": "Intervenants"}

CHAMPS = ["name", "academic_year", "type_evenement", "titre", "date_debut", "date_fin", "journee_entiere",
		  "heure_debut", "heure_fin", "portee", "occupe_planning", "lieu", "statut"]


# ---------------------------------------------------------------------- #
#  Heures
# ---------------------------------------------------------------------- #
def minutes(valeur):
	"""Minutes depuis minuit (timedelta, time ou « HH:MM[:SS] ») ; None si vide ou illisible."""
	if valeur in (None, ""):
		return None
	if isinstance(valeur, timedelta):
		return int(valeur.total_seconds() // 60)
	if isinstance(valeur, time):
		return valeur.hour * 60 + valeur.minute
	parties = str(valeur).split(":")
	try:
		return int(parties[0]) * 60 + int(parties[1])
	except (IndexError, ValueError):
		return None


def hhmm(valeur):
	m = minutes(valeur)
	return "" if m is None else f"{m // 60:02d}:{m % 60:02d}"


def jjmmaaaa(date):
	return getdate(date).strftime("%d/%m/%Y")


def chevauche(ev, debut, fin):
	"""L'événement recoupe-t-il cette plage horaire ? Horaires inconnus : on considère que oui."""
	if cint(ev.get("journee_entiere")):
		return True
	e1, e2, d, f = minutes(ev.get("heure_debut")), minutes(ev.get("heure_fin")), minutes(debut), minutes(fin)
	if None in (e1, e2, d, f) or f <= d:
		return True
	return e1 < f and d < e2


def _heures_periode(period, cache=None):
	cache = cache if cache is not None else {}
	if period not in cache:
		cache[period] = frappe.db.get_value("Planning Period", period, ["heure_de_debut", "heure_de_fin"]) or (None, None)
	return cache[period]


# ---------------------------------------------------------------------- #
#  Lecture
# ---------------------------------------------------------------------- #
def completer(evenements):
	"""Ajoute à des lignes d'événements leurs publics, leurs salles et leurs intervenants."""
	noms = [e.name for e in evenements]
	publics, salles, intervenants = {}, {}, {}
	if noms:
		for r in frappe.get_all("Evenement Public", filters={"parent": ["in", noms], "parenttype": "Evenement"},
								fields=["parent", "faculte", "filiere", "niveau"], order_by="idx asc"):
			publics.setdefault(r.parent, []).append(r)
		for r in frappe.get_all("Evenement Salle", filters={"parent": ["in", noms], "parenttype": "Evenement"},
								fields=["parent", "batiment", "salle"], order_by="idx asc"):
			salles.setdefault(r.parent, []).append(r)
		for r in frappe.get_all("Evenement Intervenant", filters={"parent": ["in", noms], "parenttype": "Evenement"},
								fields=["parent", "enseignant", "nom", "fonction"], order_by="idx asc"):
			intervenants.setdefault(r.parent, []).append(r)
	for e in evenements:
		e.publics, e.salles = publics.get(e.name, []), salles.get(e.name, [])
		e.intervenants = intervenants.get(e.name, [])
	return evenements


def charger(debut, fin=None):
	"""Événements planifiés qui touchent la période [debut, fin] (jours inclus)."""
	if not frappe.db.table_exists("Evenement"):
		return []
	debut, fin = getdate(debut), getdate(fin or debut)
	lignes = frappe.db.sql(
		"""select {0} from `tabEvenement`
		where statut = 'Planifié' and date_debut <= %s and ifnull(date_fin, date_debut) >= %s
		order by date_debut, titre""".format(", ".join(f"`{c}`" for c in CHAMPS)),
		(fin, debut), as_dict=True)
	return completer(lignes)


def _faculte(filiere):
	return frappe.get_cached_value("Field of study", filiere, "faculte") if filiere else None


def concerne(ev, filiere, niveau):
	"""La classe fait-elle partie du public de l'événement (qu'il bloque ou non son planning) ?"""
	portee = ev.get("portee") or TOUS
	if portee == SALLES:
		return False
	if portee == TOUS:
		return True
	for p in ev.get("publics") or []:
		if p.get("niveau"):
			if str(p.get("niveau")) == str(niveau or "") and p.get("filiere") == filiere:
				return True
		elif p.get("filiere"):
			if p.get("filiere") == filiere:
				return True
		elif p.get("faculte") and filiere and p.get("faculte") == _faculte(filiere):
			return True
	return False


def bloque_classes(ev):
	return bool(cint(ev.get("occupe_planning"))) and (ev.get("portee") or TOUS) != SALLES


def salles_occupees(ev):
	"""Salles réservées par l'événement ; une ligne sans salle réserve tout le bâtiment."""
	res = set()
	for r in ev.get("salles") or []:
		if r.get("salle"):
			res.add(r.get("salle"))
		elif r.get("batiment"):
			res.update(frappe.get_all("Room", filters={"parent": r.get("batiment"), "parenttype": "Building"}, pluck="name"))
	return res


def enseignants_occupes(ev):
	"""Enseignants de l'établissement qui interviennent dans l'événement."""
	return {r.get("enseignant") for r in ev.get("intervenants") or [] if r.get("enseignant")}


@si_module("planning", defaut=list)
def bloquants(jour, period):
	"""Événements planifiés ce jour-là et qui recoupent le créneau."""
	debut, fin = _heures_periode(period)
	return [ev for ev in charger(jour) if chevauche(ev, debut, fin)]


# ---------------------------------------------------------------------- #
#  Libellés
# ---------------------------------------------------------------------- #
def libelle_public(ev):
	portee = ev.get("portee") or TOUS
	if portee != CHOIX:
		return _(portee)
	noms = []
	for p in ev.get("publics") or []:
		if p.get("filiere"):
			nom = frappe.get_cached_value("Field of study", p.get("filiere"), "name_of_field") or p.get("filiere")
			if p.get("niveau"):
				nom += " " + str(frappe.db.get_value("Field of study Level", p.get("niveau"), "level") or p.get("niveau"))
			noms.append(nom)
		elif p.get("faculte"):
			noms.append(frappe.get_cached_value("Faculty", p.get("faculte"), "faculty_name") or p.get("faculte"))
	return ", ".join(dict.fromkeys(noms))


def libelle_lieu(ev):
	lieux = [ev.get("lieu")] if ev.get("lieu") else []
	for r in ev.get("salles") or []:
		if r.get("salle"):
			lieux.append(_("Salle {0}").format(frappe.db.get_value("Room", r.get("salle"), "code") or r.get("salle")))
		elif r.get("batiment"):
			lieux.append(_("Bâtiment {0}").format(
				frappe.db.get_value("Building", r.get("batiment"), "batiment") or r.get("batiment")))
	return ", ".join(dict.fromkeys(lieux))


def noms_intervenants(ev):
	"""« Dr Paul Mbarga », « Mme Ewane (Orange) » : enseignants comme sur les séances, extérieurs avec leur organisme."""
	from udshed.api.planning_calendar import _format_teacher

	noms = []
	for r in ev.get("intervenants") or []:
		nom = _format_teacher(r.get("enseignant"), {}) if r.get("enseignant") else (r.get("nom") or "").strip()
		if nom:
			noms.append(f"{nom} ({r.get('fonction')})" if r.get("fonction") else nom)
	return noms


def libelle_horaire(ev):
	if cint(ev.get("journee_entiere")):
		return _("Journée entière")
	return f"{hhmm(ev.get('heure_debut'))} – {hhmm(ev.get('heure_fin'))}"


# ---------------------------------------------------------------------- #
#  Affichage d'une semaine
# ---------------------------------------------------------------------- #
def _classes_enseignant(teacher, academic_year):
	parents = frappe.get_all("Course Teacher Item", filters={"enseignant": teacher, "parenttype": "Teaching Unit"},
							 pluck="parent")
	parents = frappe.get_all("Teaching Unit", filters={"name": ["in", parents or [""]], "academic_year": academic_year},
							 pluck="name")
	return {(r.filiere, str(r.niveau)) for r in frappe.get_all(
		"Course Field of study level item", filters={"parent": ["in", parents or [""]], "parenttype": "Teaching Unit"},
		fields=["filiere", "niveau"]) if r.filiere and r.niveau}


def semaine(debut, fin, filiere=None, niveau=None, teacher=None, academic_year=None):
	"""Événements à afficher sur le planning d'une classe ou d'un enseignant (SANS contrôle d'accès).

	Enseignant : ceux où il intervient et ceux d'au moins une de ses classes ; ils ne bloquent sa case que s'il
	y intervient ou s'ils concernent tout l'établissement (ses autres classes restent disponibles)."""
	debut, fin = getdate(debut), getdate(fin)
	classes = None
	if teacher and not (filiere and niveau):
		classes = _classes_enseignant(teacher, academic_year)
	elif not (filiere and niveau):
		return []
	res = []
	for ev in charger(debut, fin):
		tous = (ev.portee or TOUS) == TOUS
		intervient = classes is not None and teacher in enseignants_occupes(ev)
		if classes is None:
			if not concerne(ev, filiere, niveau):
				continue
		elif not intervient and not tous and not any(concerne(ev, f, n) for f, n in classes):
			continue
		d, f = max(getdate(ev.date_debut), debut), min(getdate(ev.date_fin or ev.date_debut), fin)
		res.append({
			"name": ev.name, "titre": ev.titre, "type_evenement": ev.type_evenement,
			"jours": [str(add_days(d, i)) for i in range((f - d).days + 1)],
			"date_debut": str(ev.date_debut), "date_fin": str(ev.date_fin or ev.date_debut),
			"journee_entiere": cint(ev.journee_entiere), "heure_debut": hhmm(ev.heure_debut),
			"heure_fin": hhmm(ev.heure_fin), "horaire": libelle_horaire(ev),
			"lieu": libelle_lieu(ev), "public": libelle_public(ev),
			"intervenants": noms_intervenants(ev), "titre_intervenants": INTERVENANTS.get(ev.type_evenement, ""),
			"bloque": intervient or (bloque_classes(ev) and (classes is None or tous)),
		})
	return res


def de_la_case(evenements, jour, debut, fin):
	"""Parmi les événements de `semaine()`, ceux qui occupent ce jour et cette plage horaire."""
	return [e for e in evenements if str(getdate(jour)) in e["jours"] and chevauche(e, debut, fin)]


def hors_creneaux(evenements, creneaux):
	"""Événements dont l'horaire ne tombe dans aucun créneau affiché (soirée…) : signalés à part."""
	return [e for e in evenements if not any(chevauche(e, c.get("heure_de_debut"), c.get("heure_de_fin")) for c in creneaux)]


def resume(e):
	"""« Conférence : L'IA (14/12/2026, 18:00 – 20:00, Amphi, Dr Mbarga) » pour un événement de `semaine()`."""
	dates = jjmmaaaa(e["jours"][0])
	if len(e["jours"]) > 1:
		dates += " → " + jjmmaaaa(e["jours"][-1])
	details = [dates, e["horaire"], e["lieu"], *e["intervenants"]]
	return f"{_(e['type_evenement'])} : {e['titre']} ({', '.join(x for x in details if x)})"


# ---------------------------------------------------------------------- #
#  Séances déjà programmées sur l'espace de l'événement
# ---------------------------------------------------------------------- #
def _effectuees(noms):
	"""Séances qui ont eu lieu (pointées, appel fait, cahier rempli, surveillance effectuée) : jamais supprimées,
	elles portent les heures des enseignants et les présences."""
	if not noms:
		return set()
	res = set(frappe.get_all("Planning Item", filters={"name": ["in", noms], "status": "Fait"}, pluck="name"))
	res.update(frappe.get_all("Planning Item", filters={"name": ["in", noms], "cahier_rempli_le": ["is", "set"]}, pluck="name"))
	res.update(frappe.get_all("Appel Seance", filters={"planning_item": ["in", noms]}, pluck="planning_item"))
	res.update(frappe.get_all("Surveillance Examen", filters={"planning_item": ["in", noms], "statut": "Effectuée"},
							  pluck="planning_item"))
	return {str(n) for n in res}


def seances_touchees(ev):
	"""(à supprimer, conservées) : séances programmées sur les classes, les salles ou les enseignants de l'événement."""
	from udshed.utils.planning_conflits import classes_du_cours, enseignants_de_la_seance
	from udshed.utils.types_seance import code_court, sans_enseignant

	if ev.get("statut") == "Annulé" or not ev.get("date_debut"):
		return [], []
	if not cint(ev.get("journee_entiere")) and None in (minutes(ev.get("heure_debut")), minutes(ev.get("heure_fin"))):
		return [], []
	bloque, salles, profs = bloque_classes(ev), salles_occupees(ev), enseignants_occupes(ev)
	if not bloque and not salles and not profs:
		return [], []
	debut, fin = getdate(ev.get("date_debut")), getdate(ev.get("date_fin") or ev.get("date_debut"))
	periodes, classes, retenues = {}, {}, []
	for s in frappe.get_all("Planning Item", filters=[["date", ">=", debut], ["date", "<", add_days(fin, 1)],
													  ["status", "!=", "Annulée"]],
							fields=["name", "cours", "date", "period", "type", "mode", "salle", "enseignant"],
							order_by="date asc"):
		h1, h2 = _heures_periode(s.period, periodes)
		if not chevauche(ev, h1, h2):
			continue
		if s.cours not in classes:
			classes[s.cours] = classes_du_cours(s.cours)
		par_classe = bloque and ((ev.get("portee") or TOUS) == TOUS or any(concerne(ev, f, n) for f, n in classes[s.cours]))
		par_salle = s.salle in salles and s.mode != "En ligne" and not sans_enseignant(s.type)
		par_prof = bool(profs) and not sans_enseignant(s.type) and bool(profs & enseignants_de_la_seance(s))
		if par_classe or par_salle or par_prof:
			retenues.append((s, h1, h2, "classe" if par_classe else ("salle" if par_salle else "enseignant")))
	faites = _effectuees([s.name for s, *_r in retenues])
	a_supprimer, conservees = [], []
	for s, h1, h2, motif in sorted(retenues, key=lambda r: (getdate(r[0].date), minutes(r[1]) or 0)):
		ligne = {
			"name": str(s.name), "date": str(getdate(s.date)), "jour": _jour(s.date),
			"horaire": f"{hhmm(h1)} – {hhmm(h2)}" if h1 is not None else "",
			"cours": frappe.db.get_value("Teaching Unit", s.cours, "intitule_cours") or s.cours,
			"type": code_court(s.type), "classes": sorted(_libelle_classe(f, n) for f, n in classes[s.cours]),
			"salle": frappe.db.get_value("Room", s.salle, "code") if s.salle else "",
			"enseignant": _enseignants(s), "motif": motif,
			"_classes": classes[s.cours],
		}
		(conservees if str(s.name) in faites else a_supprimer).append(ligne)
	return a_supprimer, conservees


def _jour(date):
	from udshed.utils.jours_planning import SEMAINE

	return f"{SEMAINE[getdate(date).weekday()][1]} {jjmmaaaa(date)}"


def _libelle_classe(filiere, niveau):
	return f"{filiere} {frappe.db.get_value('Field of study Level', niveau, 'level') or niveau}"


def _enseignants(seance):
	from udshed.utils.planning_conflits import enseignants_de_la_seance
	from udshed.utils.types_seance import sans_enseignant

	if sans_enseignant(seance.type):
		return ""
	return ", ".join(frappe.get_cached_value("Teacher", t, "full_name") or t for t in sorted(enseignants_de_la_seance(seance)))


def supprimer_seances(noms, evenement):
	"""Retire du planning les séances confirmées. Les surveillances prévues sont annulées, les enseignants et
	étudiants prévenus selon la même règle que pour une séance annulée (moins de 72 h avant)."""
	from udshed.notifications.evenements import seance_remplacee

	for nom in noms:
		if not frappe.db.exists("Planning Item", nom):
			continue
		doc = frappe.get_doc("Planning Item", nom)
		for s in frappe.get_all("Surveillance Examen", filters={"planning_item": nom}, pluck="name"):
			frappe.db.set_value("Surveillance Examen", s, {"planning_item": None, "statut": "Annulée"})
		seance_remplacee(doc, evenement)
		doc.delete(ignore_permissions=True)


# ---------------------------------------------------------------------- #
#  Périmètre de celui qui planifie l'événement
# ---------------------------------------------------------------------- #
def classes_gerables(user=None):
	"""None = tout l'établissement ; sinon {(filière, niveau)} que l'utilisateur peut bloquer."""
	from udshed.api.planning_permission import get_scope
	from udshed.utils import perimetre

	user = user or frappe.session.user
	roles = set(frappe.get_roles(user))
	if user == "Administrator" or roles & perimetre.ROLES_ETABLISSEMENT:
		return None
	filieres, niveaux = set(), set()
	if perimetre.ROLE_AGENT in roles:
		filieres.update(perimetre.filieres_agent(user))
	if roles & perimetre.ROLES_DOYEN:
		filieres.update(frappe.get_all("Field of study", filters={"faculte": ["in", perimetre.facultes_dirigees(user) or [""]]},
									   pluck="name"))
	if "Planning Manager" in roles:
		niveaux.update(str(n) for n in get_scope(user)["niveaux"])
	return {(r.parent, str(r.name)) for r in frappe.get_all(
		"Field of study Level", filters={"parenttype": "Field of study"}, fields=["name", "parent"])
		if r.parent in filieres or str(r.name) in niveaux}


def exiger_perimetre(ev):
	"""Un responsable limité à certaines classes ne bloque pas le planning des autres."""
	gerables = classes_gerables()
	if gerables is None or not bloque_classes(ev):
		return
	if (ev.get("portee") or TOUS) == TOUS:
		frappe.throw(_("Votre rôle ne permet pas de bloquer le planning de tout l'établissement : choisissez vos classes."),
					 frappe.PermissionError)
	for r in frappe.get_all("Field of study Level", filters={"parenttype": "Field of study"}, fields=["name", "parent"]):
		if concerne(ev, r.parent, r.name) and (r.parent, str(r.name)) not in gerables:
			frappe.throw(_("La classe {0} n'est pas dans votre périmètre.").format(_libelle_classe(r.parent, r.name)),
						 frappe.PermissionError)


def exiger_seances_gerables(lignes):
	gerables = classes_gerables()
	if gerables is None:
		return
	refus = [s for s in lignes if not (s["_classes"] & gerables)]
	if refus:
		frappe.throw(_("Ces séances d'autres classes occupent déjà l'espace demandé et vous ne pouvez pas les supprimer :")
					 + recapitulatif(refus), frappe.PermissionError, title=_("Créneau indisponible"))


def recapitulatif(lignes, maximum=30):
	"""Liste HTML des séances (message d'erreur sans interface : import, API)."""
	e = frappe.utils.escape_html
	items = "".join("<li>{0} — {1} ({2}) — {3}</li>".format(
		e(f"{s['jour']} {s['horaire']}"), e(s["cours"]), e(s["type"]), e(", ".join(s["classes"]))) for s in lignes[:maximum])
	if len(lignes) > maximum:
		items += "<li>{0}</li>".format(_("… et {0} autre(s)").format(len(lignes) - maximum))
	return f"<ul>{items}</ul>"
