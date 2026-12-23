# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Séances hors du planning horaire de leur classe, et leur réalignement.

Une séance (Planning Item) ne retient pas « lundi matin » : elle pointe vers une ligne précise de
créneau (Planning Period) d'un planning horaire (Calendar Planing). Quand le planning d'un niveau
change, ses séances gardent les créneaux de l'ancien planning.

Une séance est **hors planning** quand son créneau n'appartient à aucun planning admis pour elle :
- le planning de chacune des classes qui suivent le cours (tronc commun, cours liés compris) ;
- le planning d'une session d'examen en cours ce jour-là pour l'une de ces classes.
Une séance dont le créneau a disparu (ligne supprimée) est aussi hors planning.

Réaligner = donner aux séances **à venir** (à partir d'aujourd'hui, non pointées « Fait ») le créneau
correspondant du planning actuel. Les séances passées gardent leurs heures réelles (pointage, heures
faites, cahier de texte). Chaque séance est enregistrée normalement : les conflits sont contrôlés.
"""

import frappe
from frappe import _
from frappe.utils import getdate, today

from udshed.utils.planning_conflits import _minutes_heure, classes_du_cours

STATUT_FAIT = "Fait"


# ---------------------------------------------------------------------- #
#  Créneaux et correspondance
# ---------------------------------------------------------------------- #
def creneaux(calendrier):
	"""Créneaux d'un planning horaire, triés par heure : [{name, libelle, debut, fin, heures}]."""
	if not calendrier:
		return []
	rows = frappe.get_all("Planning Period", filters={"parent": calendrier, "parenttype": "Calendar Planing"},
						  fields=["name", "libelle", "heure_de_debut", "heure_de_fin"])
	return sorted((_creneau(r) for r in rows), key=lambda c: (c["debut"] if c["debut"] is not None else 9999,
															   c["fin"] if c["fin"] is not None else 9999,
															   c["name"]))


def _creneau(r):
	debut, fin = _minutes_heure(r.get("heure_de_debut")), _minutes_heure(r.get("heure_de_fin"))
	return {"name": r.get("name"), "libelle": r.get("libelle") or "", "debut": debut, "fin": fin,
			"heures": f"{_hhmm(r.get('heure_de_debut'))} - {_hhmm(r.get('heure_de_fin'))}"}


def _hhmm(valeur):
	m = _minutes_heure(valeur)
	return f"{m // 60:02d}:{m % 60:02d}" if m is not None else "--:--"


def proposer(ancien, nouveaux):
	"""Créneau de `nouveaux` qui correspond le mieux à `ancien` (même dict que `creneaux`) :
	mêmes heures, sinon le plus long recouvrement (à égalité, le début le plus proche). None si
	aucun créneau ne recouvre l'ancien."""
	if not ancien or ancien.get("debut") is None or ancien.get("fin") is None:
		return None
	for n in nouveaux:
		if n["debut"] == ancien["debut"] and n["fin"] == ancien["fin"]:
			return n["name"]
	meilleur, cle = None, None
	for n in nouveaux:
		if n["debut"] is None or n["fin"] is None:
			continue
		recouvrement = min(n["fin"], ancien["fin"]) - max(n["debut"], ancien["debut"])
		if recouvrement <= 0:
			continue
		k = (recouvrement, -abs(n["debut"] - ancien["debut"]))
		if cle is None or k > cle:
			meilleur, cle = n["name"], k
	return meilleur


def correspondant(period, calendrier):
	"""Créneau de `calendrier` qui correspond au créneau `period` (même règle que `proposer`)."""
	return correspondant_parmi(period, creneaux(calendrier))


def correspondant_parmi(period, nouveaux):
	"""Créneau de `nouveaux` (dicts de `creneaux`) qui correspond au créneau `period`."""
	row = frappe.db.get_value("Planning Period", period, ["name", "libelle", "heure_de_debut", "heure_de_fin"],
							  as_dict=True) if period else None
	return proposer(_creneau(row), nouveaux) if row else None


# ---------------------------------------------------------------------- #
#  Repérage
# ---------------------------------------------------------------------- #
class _Contexte:
	"""Caches d'un repérage : plannings des niveaux, classes des cours, sessions d'examen."""

	def __init__(self):
		# Les noms de niveau sont des entiers : tout est comparé en texte.
		self.calendrier_niveau = {str(n): c for n, c in frappe.get_all("Field of study Level",
																	 fields=["name", "calendrier"], as_list=True)}
		self.classes = {}
		sessions = frappe.get_all("Session Examen", filters={"calendar": ("is", "set")},
								  fields=["name", "calendar", "date_debut", "date_de_fin"])
		niveaux = {}
		for r in frappe.get_all("Session Examen Field of study Level",
								filters={"parent": ("in", [s.name for s in sessions] or [""])},
								fields=["parent", "niveau"]):
			niveaux.setdefault(r.parent, set()).add(str(r.niveau))
		self.sessions = [(getdate(s.date_debut), getdate(s.date_de_fin), s.calendar, niveaux.get(s.name, set()))
						 for s in sessions if s.date_debut and s.date_de_fin]

	def niveaux_du_cours(self, cours):
		if cours not in self.classes:
			self.classes[cours] = {str(n) for _f, n in classes_du_cours(cours)}
		return self.classes[cours]

	def calendriers_admis(self, cours, jour):
		niveaux = self.niveaux_du_cours(cours)
		admis = {self.calendrier_niveau.get(n) for n in niveaux} - {None}
		jour = getdate(jour)
		for debut, fin, calendrier, concernes in self.sessions:
			if debut <= jour <= fin and concernes & niveaux:
				admis.add(calendrier)
		return admis


def _seances(niveaux=None, academic_year=None):
	"""Séances des cours au programme de `niveaux` (tous si None), avec leur créneau."""
	conditions, valeurs = ["c.parenttype = 'Teaching Unit'"], {}
	if niveaux is not None:
		if not niveaux:
			return []
		conditions.append("c.niveau in %(niveaux)s")
		valeurs["niveaux"] = tuple(niveaux)
	if academic_year:
		conditions.append("pi.academic_year = %(annee)s")
		valeurs["annee"] = academic_year
	return frappe.db.sql(f"""
		select distinct pi.name, pi.cours, pi.date, pi.period, pi.status, pi.academic_year, c.niveau,
			pp.parent as calendrier, pp.libelle, pp.heure_de_debut, pp.heure_de_fin
		from `tabPlanning Item` pi
		join `tabCourse Field of study level item` c on c.parent = pi.cours
		left join `tabPlanning Period` pp on pp.name = pi.period
		where {" and ".join(conditions)}
		order by pi.date, pp.heure_de_debut""", valeurs, as_dict=True)


def _a_venir(seance, jour=None):
	return getdate(seance.date) >= getdate(jour or today()) and seance.status != STATUT_FAIT


def seances_hors_planning(niveaux=None, academic_year=None, contexte=None):
	"""Séances hors planning des classes `niveaux` (toutes si None). Chaque ligne porte `niveau` (la
	classe au programme de laquelle est le cours) et `a_venir`."""
	ctx = contexte or _Contexte()
	resultat = []
	for s in _seances(niveaux, academic_year):
		if s.calendrier and s.calendrier in ctx.calendriers_admis(s.cours, s.date):
			continue
		s.a_venir = _a_venir(s)
		s.commun = len(ctx.niveaux_du_cours(s.cours)) > 1
		resultat.append(s)
	return resultat


def diagnostic(niveaux=None, academic_year=None):
	"""Nombre de séances hors planning par classe : [{niveau, filiere, classe, calendrier, a_venir,
	passees}], classes concernées seulement."""
	par_niveau = {}
	for s in seances_hors_planning(niveaux, academic_year):
		d = par_niveau.setdefault(str(s.niveau), {"a_venir": set(), "passees": set()})
		d["a_venir" if s.a_venir else "passees"].add(s.name)
	lignes = []
	for niveau, d in par_niveau.items():
		info = frappe.db.get_value("Field of study Level", niveau, ["parent", "level", "calendrier"], as_dict=True)
		if not info:
			continue
		lignes.append({"niveau": niveau, "filiere": info.parent, "classe": f"{info.parent} — {info.level}",
					   "calendrier": info.calendrier, "a_venir": len(d["a_venir"]), "passees": len(d["passees"])})
	return sorted(lignes, key=lambda x: (-x["a_venir"], x["classe"]))


# ---------------------------------------------------------------------- #
#  Analyse et réalignement d'une classe
# ---------------------------------------------------------------------- #
def _classe(niveau):
	info = frappe.db.get_value("Field of study Level", niveau, ["name", "parent", "level", "calendrier"], as_dict=True)
	if not info:
		frappe.throw(_("Niveau introuvable : {0}").format(niveau))
	return info


def analyser(niveau, academic_year=None):
	"""Séances hors planning de la classe, regroupées par ancien créneau, avec la correspondance
	proposée vers le planning actuel du niveau."""
	info = _classe(niveau)
	nouveaux = creneaux(info.calendrier)
	groupes = {}
	for s in seances_hors_planning([niveau], academic_year):
		g = groupes.get(s.period)
		if not g:
			ancien = _creneau(s) if s.calendrier else {"name": s.period, "libelle": "", "debut": None, "fin": None,
													   "heures": "--:-- - --:--"}
			g = groupes[s.period] = {
				"period": s.period, "libelle": ancien["libelle"], "heures": ancien["heures"],
				"calendrier": s.calendrier, "introuvable": not s.calendrier,
				"propose": proposer(ancien, nouveaux), "a_venir": 0, "passees": 0, "communes": 0,
				"premiere": str(s.date), "derniere": str(s.date),
			}
		g["a_venir" if s.a_venir else "passees"] += 1
		g["communes"] += 1 if (s.commun and s.a_venir) else 0
		g["derniere"] = str(s.date)
	liste = sorted(groupes.values(), key=lambda g: (g["heures"], g["period"] or ""))
	return {
		"niveau": niveau, "classe": f"{info.parent} — {info.level}", "calendrier": info.calendrier,
		"creneaux": [{"name": c["name"], "libelle": c["libelle"], "heures": c["heures"]} for c in nouveaux],
		"groupes": liste,
		"a_venir": sum(g["a_venir"] for g in liste),
		"passees": sum(g["passees"] for g in liste),
	}


def appliquer(niveau, correspondance, academic_year=None):
	"""Donne aux séances à venir de la classe le créneau choisi dans `correspondance`
	({ancien créneau: nouveau créneau}, valeur vide = laisser tel quel). Renvoie le bilan :
	{realignees, ignorees, echecs: [{seance, date, cours, motif}]}."""
	info = _classe(niveau)
	permis = {c["name"] for c in creneaux(info.calendrier)}
	correspondance = {k: v for k, v in (correspondance or {}).items() if k and v}
	hors = [v for v in correspondance.values() if v not in permis]
	if hors:
		frappe.throw(_("Créneau absent du planning « {0} » : {1}").format(info.calendrier, ", ".join(hors)))

	bilan = {"realignees": 0, "ignorees": 0, "echecs": []}
	vues = set()
	for s in seances_hors_planning([niveau], academic_year):
		if s.name in vues or not s.a_venir:
			continue
		vues.add(s.name)
		cible = correspondance.get(s.period)
		if not cible:
			bilan["ignorees"] += 1
			continue
		doc = frappe.get_doc("Planning Item", s.name)
		doc.period = cible
		sauvegarde = "realignement"
		frappe.db.savepoint(sauvegarde)
		ancien_mute = frappe.flags.mute_messages
		frappe.flags.mute_messages = True
		try:
			doc.save(ignore_permissions=True)
			bilan["realignees"] += 1
		except frappe.ValidationError as e:
			frappe.db.rollback(save_point=sauvegarde)
			bilan["echecs"].append({"seance": s.name, "date": str(s.date), "cours": _intitule(s.cours),
									"motif": _texte_erreur(e)})
		finally:
			frappe.flags.mute_messages = ancien_mute
	frappe.clear_messages()
	return bilan


def _intitule(cours):
	return frappe.db.get_value("Teaching Unit", cours, "intitule_cours") or cours


def _texte_erreur(e):
	import re

	texte = str(e) or e.__class__.__name__
	return re.sub(r"<[^>]+>", " ", texte).strip()


# ---------------------------------------------------------------------- #
#  Protection des créneaux encore utilisés
# ---------------------------------------------------------------------- #
def seances_du_creneau(periods):
	"""Nombre de séances par créneau parmi `periods`."""
	if not periods:
		return {}
	return dict(frappe.db.sql("""select period, count(*) from `tabPlanning Item` where period in %s
		group by period""", (tuple(periods),)))


# ---------------------------------------------------------------------- #
#  Prévenir les responsables
# ---------------------------------------------------------------------- #
ROLES_SECOURS = ("Planning Manager",)


def responsables(niveau):
	"""Coordonnateur et gestionnaire de planning du niveau ; à défaut, les gestionnaires de planning."""
	from udshed.notifications.attentes import _user_enseignant

	info = frappe.db.get_value("Field of study Level", niveau, ["coordonateur", "gestionnaire_de_planning"],
							   as_dict=True) or {}
	users = {_user_enseignant(info.get("coordonateur")), _user_enseignant(info.get("gestionnaire_de_planning"))}
	users.discard(None)
	if not users:
		users = set(frappe.get_all("Has Role", filters={"role": ("in", ROLES_SECOURS), "parenttype": "User"},
								   pluck="parent", distinct=True)) - {"Administrator", "Guest"}
	return sorted(users)


def prevenir(lignes=None):
	"""Prévient les responsables des classes qui ont des séances à venir hors planning. Une seule fois
	par classe et par planning (un nouveau changement de planning donne lieu à un nouveau message).
	Renvoie le nombre de classes signalées."""
	from udshed.notifications import emettre

	signalees = 0
	for ligne in diagnostic() if lignes is None else lignes:
		if not ligne["a_venir"]:
			continue
		message = _(
			"{0} : {1} séance(s) à venir utilisent des créneaux qui ne font pas partie du planning horaire "
			"« {2} » de la classe. Elles n'apparaissent pas aux bons horaires : réalignez-les depuis Gestion "
			"des niveaux (bouton « Réaligner »).").format(ligne["classe"], ligne["a_venir"], ligne["calendrier"])
		emettre("seances_hors_planning", responsables(ligne["niveau"]),
				_("Séances hors planning : {0}").format(ligne["classe"]), message,
				reference=("Field of study", ligne["filiere"]), lien="/app/gestion-des-niveaux",
				cle=f"hors_planning:{ligne['niveau']}:{ligne['calendrier']}")
		signalees += 1
	return signalees


def tache_quotidienne():
	"""Tâche quotidienne : signale les classes qui ont des séances à venir hors planning."""
	from udshed.modules import module_actif

	if not module_actif("planning"):
		return
	try:
		prevenir()
	except Exception:
		frappe.log_error(title="udshed: séances hors planning")
