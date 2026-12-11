"""Détection des conflits de planning (source unique de vérité).

Utilisée par :
  - le contrôleur « Planning Item » (validate) : aucun chemin d'écriture
    (API, formulaire Desk, import, duplication) ne peut enregistrer deux
    cours sur le même créneau d'une même classe ;
  - la duplication de semaine, qui classe les créneaux libres / occupés.

Un créneau = (date, période horaire). Deux séances sont en conflit sur un
même créneau si elles partagent :
  - une classe (filière + niveau ; l'année académique est implicite : les
    dates sont absolues) ;
  - un enseignant ;
  - une salle.
Deux séances d'un même cours (tronc commun) ou de cours liés manuellement
sont considérées comme une seule séance commune : elles occupent toutes les
classes du groupe.

Séance TPE (travail personnel de l'étudiant) : ni enseignant ni salle à
réserver ; elle n'occupe que la classe (aucun conflit d'enseignant ou de salle).
Période de stage (Periode Stage) : la classe est en stage ; une séance n'y est
acceptée que si elle est explicitement autorisée (`pendant_stage`).
Événement (Evenement, jour férié compris) : aucune séance n'est acceptée sur la plage occupée, ni pour
les classes concernées, ni dans les salles réservées, ni pour les enseignants qui y interviennent — sans dérogation possible, contrairement au stage
(règles d'occupation : udshed/utils/evenements.py).
"""

from datetime import time, timedelta

import frappe
from frappe import _
from frappe.utils import add_days, getdate

# Source unique des types de séance (udshed/utils/types_seance.py). Réexportés
# ici pour ne pas casser les appelants historiques.
from udshed.utils import evenements
from udshed.utils.types_seance import TPE as TYPE_TPE  # noqa: F401
from udshed.utils.types_seance import est_stage, est_tpe, sans_enseignant  # noqa: F401


def stages_de_la_classe(classes, jour):
	"""Périodes de stage en cours ce jour-là pour l'une des classes (filière, niveau)."""
	if not classes or not frappe.db.table_exists("Periode Stage"):
		return []
	jour = getdate(jour)
	res = []
	for filiere, niveau in sorted(classes):
		res += frappe.get_all("Periode Stage", filters={"filiere": filiere, "niveau": niveau,
													  "date_debut": ["<=", jour], "date_fin": [">=", jour]},
							  fields=["name", "libelle", "filiere", "niveau", "date_debut", "date_fin"])
	return res


def classes_du_cours(teaching_unit):
	"""Classes (filière, niveau) qui suivent ce cours, cours liés compris."""
	if not teaching_unit:
		return set()
	unites = cours_lies(teaching_unit) | {teaching_unit}
	rows = frappe.get_all(
		"Course Field of study level item",
		filters={"parent": ["in", list(unites)], "parenttype": "Teaching Unit"},
		fields=["filiere", "niveau"],
	)
	return {(r.filiere, str(r.niveau)) for r in rows if r.filiere and r.niveau}


def enseignants_du_cours(teaching_unit):
	if not teaching_unit:
		return set()
	return set(
		frappe.get_all(
			"Course Teacher Item",
			filters={"parent": teaching_unit, "parenttype": "Teaching Unit"},
			pluck="enseignant",
		)
	) - {None, ""}


def cours_lies(teaching_unit):
	"""Cours déclarés « identiques » au cours donné (même groupe de liaison).

	Le champ `groupe_cours_commun` est ajouté par la fonctionnalité de liaison
	manuelle ; s'il est absent (base non migrée), aucun lien n'est retourné.
	"""
	if not teaching_unit or not frappe.get_meta("Teaching Unit").has_field("groupe_cours_commun"):
		return set()
	groupe = frappe.db.get_value("Teaching Unit", teaching_unit, "groupe_cours_commun")
	if not groupe:
		return set()
	return set(
		frappe.get_all(
			"Teaching Unit",
			filters={"groupe_cours_commun": groupe, "name": ["!=", teaching_unit]},
			pluck="name",
		)
	)


def groupe_du_cours(teaching_unit):
	"""Le cours et tous les cours liés : un même enseignement sous plusieurs intitulés."""
	if not teaching_unit:
		return set()
	return cours_lies(teaching_unit) | {teaching_unit}


def enseignants_du_groupe(teaching_unit):
	"""Enseignants de tous les cours du groupe (cours liés compris)."""
	if not teaching_unit:
		return set()
	return set(
		frappe.get_all(
			"Course Teacher Item",
			filters={"parent": ["in", list(groupe_du_cours(teaching_unit))], "parenttype": "Teaching Unit"},
			pluck="enseignant",
		)
	) - {None, ""}


def _libelle_classe(filiere, niveau):
	label = frappe.db.get_value("Field of study Level", niveau, "level") or niveau
	return f"{filiere} {label}"


def _intitule(teaching_unit):
	return frappe.db.get_value("Teaching Unit", teaching_unit, "intitule_cours") or teaching_unit


def _minutes_heure(valeur):
	"""Minutes depuis minuit d'une heure Frappe (timedelta, time ou « HH:MM[:SS] »)."""
	if isinstance(valeur, timedelta):
		return int(valeur.total_seconds() // 60)
	if isinstance(valeur, time):
		return valeur.hour * 60 + valeur.minute
	parties = str(valeur or "").split(":")
	try:
		return int(parties[0]) * 60 + int(parties[1]) if len(parties) >= 2 else 0
	except (TypeError, ValueError):
		return 0


def periodes_qui_se_chevauchent(period):
	"""Créneaux dont l'intervalle horaire recoupe celui de `period`.

	Deux périodes peuvent avoir des noms distincts et se superposer partiellement
	(08:00-12:00 et 10:00-12:00) : une égalité sur `period` laissait passer deux
	séances simultanées d'une même classe, d'un même enseignant ou d'une même salle.
	"""
	if not period:
		return []
	row = frappe.db.get_value("Planning Period", period, ["heure_de_debut", "heure_de_fin"], as_dict=True)
	if not row:
		return [period]
	debut, fin = _minutes_heure(row.heure_de_debut), _minutes_heure(row.heure_de_fin)
	if fin <= debut:
		return [period]
	res = {period}
	for p in frappe.get_all("Planning Period", fields=["name", "heure_de_debut", "heure_de_fin"]):
		d, f = _minutes_heure(p.heure_de_debut), _minutes_heure(p.heure_de_fin)
		if f > d and d < fin and debut < f:
			res.add(p.name)
	return sorted(res)


def seances_du_creneau(jour, period, exclure=None):
	"""Séances déjà planifiées à cette date sur un créneau qui se chevauche."""
	jour = getdate(jour)
	periodes = periodes_qui_se_chevauchent(period)
	filters = [
		["date", ">=", jour],
		["date", "<", add_days(jour, 1)],
		["period", "in", periodes or [""]],
	]
	if exclure:
		filters.append(["name", "!=", exclure])
	# Une séance annulée libère le créneau (classe, enseignant, salle).
	filters.append(["status", "!=", "Annulée"])
	return frappe.get_all("Planning Item", filters=filters,
						  fields=["name", "cours", "salle", "type", "mode", "period", "enseignant"])


def enseignants_de_la_seance(seance):
	"""Intervenants d'une séance : celui de la séance s'il est renseigné, sinon ceux de l'UE."""
	if seance.get("enseignant"):
		return {seance.enseignant}
	return enseignants_du_cours(seance.cours)


def conflits(cours, jour, period, salle=None, exclure=None, classes=None, type_seance=None,
			 pendant_stage=False, enseignant=None):
	"""Liste des conflits d'une séance projetée (vide = créneau libre).

	Chaque conflit : {type: classe|enseignant|salle|stage|ferie|evenement, item, cours, message, classes}.
	`classes` permet de restreindre la vérification de classe à un sous-ensemble
	(par défaut : toutes les classes du cours, cours liés compris).
	"""
	mes_classes = classes if classes is not None else classes_du_cours(cours)
	sans_prof = sans_enseignant(type_seance)
	mes_enseignants = set() if sans_prof else ({enseignant} if enseignant else enseignants_du_cours(cours))
	mon_groupe = cours_lies(cours) | {cours}
	resultat = []
	du_creneau = evenements.bloquants(jour, period)
	for ev in du_creneau:
		touchees = sorted(c for c in mes_classes if evenements.concerne(ev, *c)) if evenements.bloque_classes(ev) else []
		if not touchees:
			continue
		if ev.type_evenement == evenements.FERIE:
			resultat.append({
				"type": "ferie", "item": ev.name, "cours": None, "classes": touchees,
				"message": _("Jour férié : « {0} ». Aucune séance ne peut être programmée ce jour-là.").format(ev.titre),
			})
		else:
			resultat.append({
				"type": "evenement", "item": ev.name, "cours": None, "classes": touchees,
				"message": _("Créneau occupé par l'événement « {0} » ({1}) pour la classe {2}.").format(
					ev.titre, evenements.libelle_horaire(ev), ", ".join(_libelle_classe(f, n) for f, n in touchees)),
			})
	# Une séance de stage se déroule précisément pendant la période de stage de la
	# classe : elle n'entre pas en conflit avec elle.
	if not pendant_stage and not est_stage(type_seance):
		for st in stages_de_la_classe(mes_classes, jour):
			resultat.append({
				"type": "stage", "item": st.name, "cours": None, "classes": [(st.filiere, st.niveau)],
				"message": _("La classe {0} est en stage du {1} au {2} (« {3} »). Cochez « Autorisée pendant le stage » "
							 "pour programmer quand même cette séance.").format(
					_libelle_classe(st.filiere, st.niveau), frappe.format(st.date_debut, {"fieldtype": "Date"}),
					frappe.format(st.date_fin, {"fieldtype": "Date"}), st.libelle or st.name),
			})
	if sans_prof:
		salle = None
	for ev in du_creneau if mes_enseignants else []:
		pris = mes_enseignants & evenements.enseignants_occupes(ev)
		if pris:
			resultat.append({
				"type": "enseignant", "item": ev.name, "cours": None, "classes": [],
				"message": _("L'enseignant {0} intervient dans l'événement « {1} » ({2}) sur ce créneau.").format(
					", ".join(sorted(pris)), ev.titre, evenements.libelle_horaire(ev)),
			})
	for ev in du_creneau if salle else []:
		if salle in evenements.salles_occupees(ev):
			resultat.append({
				"type": "salle", "item": ev.name, "cours": None, "classes": [],
				"message": _("La salle {0} est réservée par l'événement « {1} » ({2}).").format(
					salle, ev.titre, evenements.libelle_horaire(ev)),
			})
	for seance in seances_du_creneau(jour, period, exclure):
		autre_sans_prof = sans_enseignant(seance.get("type"))
		# Une séance en ligne ne réserve aucune salle : une valeur résiduelle en
		# base (données antérieures au nettoyage) ne doit pas bloquer une salle.
		if seance.get("mode") == "En ligne":
			seance.salle = None
		autre = seance.cours
		if autre in mon_groupe:
			# Même cours (ou cours lié) déjà planifié sur ce créneau : c'est une
			# séance commune en double, pas une autre matière.
			communes = mes_classes & classes_du_cours(autre)
			resultat.append({
				"type": "classe",
				"item": seance.name,
				"cours": autre,
				"classes": sorted(communes),
				"message": _("« {0} » est déjà planifié sur ce créneau (séance commune).").format(_intitule(autre)),
			})
			continue
		communes = mes_classes & classes_du_cours(autre)
		if communes:
			resultat.append({
				"type": "classe",
				"item": seance.name,
				"cours": autre,
				"classes": sorted(communes),
				"message": _("Conflit de planning : la classe {0} est déjà occupée par « {1} » sur ce créneau.").format(
					", ".join(_libelle_classe(f, n) for f, n in sorted(communes)), _intitule(autre)
				),
			})
		profs = set() if autre_sans_prof else mes_enseignants & enseignants_de_la_seance(seance)
		if profs:
			resultat.append({
				"type": "enseignant",
				"item": seance.name,
				"cours": autre,
				"classes": [],
				"message": _("Conflit de planning : l'enseignant {0} est déjà programmé sur ce créneau (« {1} »).").format(
					", ".join(sorted(profs)), _intitule(autre)
				),
			})
		if salle and not autre_sans_prof and seance.salle == salle:
			resultat.append({
				"type": "salle",
				"item": seance.name,
				"cours": autre,
				"classes": [],
				"message": _("Conflit de salle : « {0} » est déjà utilisée par « {1} » sur ce créneau.").format(
					salle, _intitule(autre)
				),
			})
	return resultat


def verifier_conflits(cours, jour, period, salle=None, exclure=None, type_seance=None,
					  pendant_stage=False, enseignant=None):
	"""Lève une ValidationError listant tous les conflits, s'il y en a."""
	liste = conflits(cours, jour, period, salle=salle, exclure=exclure, type_seance=type_seance,
					 pendant_stage=pendant_stage, enseignant=enseignant)
	if liste:
		frappe.throw("<br>".join(dict.fromkeys(c["message"] for c in liste)), title=_("Créneau indisponible"))
