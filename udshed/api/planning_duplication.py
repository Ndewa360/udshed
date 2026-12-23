"""Duplication du planning d'une classe d'une semaine à une autre.

Principe : chaque séance de la semaine source est recopiée au même jour et au
même créneau de la semaine cible, uniquement si ce créneau est réellement
libre. Les règles de conflit sont celles du planning (udshed.utils.planning_conflits) :
  - créneau déjà occupé dans la classe (par exemple par un cours de tronc
    commun programmé par une autre classe) : la séance n'est pas recopiée ;
  - tronc commun / cours lié déjà programmé sur ce créneau : rien à faire ;
  - enseignant indisponible : non recopiée ;
  - seule la salle est prise : séance recopiée SANS salle (à réattribuer).

La prévisualisation renvoie aussi un récapitulatif complet de la semaine
cible : créneaux libres, occupés (tronc commun / autre cours) et à créer.
"""

from datetime import timedelta

import frappe
from frappe import _

from udshed.api import planning_calendar
from udshed.api.planning_period import _get_period_impl
from udshed.utils import realignement
from udshed.utils import evenements, jours_planning, planning_conflits
from udshed.utils.types_seance import TYPES_COURS


def _lundi(valeur):
	jour = planning_calendar.parse_date(valeur)
	return jour - timedelta(days=jour.weekday())


def _est_commun(teaching_unit):
	"""Tronc commun (plusieurs classes) ou cours lié à un cours d'une autre grille."""
	return len(planning_conflits.classes_du_cours(teaching_unit)) > 1


def _seances(academic_year, lundi, filiere, niveau):
	"""Séances de la classe pour la semaine (tronc commun et cours liés compris), sans doublon."""
	vues = {}
	for row in planning_calendar.get_week_planning(academic_year, lundi, filiere=filiere, niveau=niveau) or []:
		vues.setdefault(row["name"], row)
	return list(vues.values())


def _analyser(academic_year, filiere, niveau, semaine_source, semaine_cible, inclure_evaluations):
	faculty = frappe.db.get_value("Field of study", filiere, "faculte")
	planning_calendar.planning_permission.assert_can_plan(academic_year, faculty, filiere, niveau)
	source, cible = _lundi(semaine_source), _lundi(semaine_cible)
	if source == cible:
		frappe.throw(_("Les semaines source et cible doivent être différentes."))
	decalage = cible - source
	jours = jours_planning.libelles()  # lundi → samedi, ou dimanche selon les réglages

	periodes = _get_period_impl(niveau, cible, academic_year) or []
	ordre_periodes = {p["name"]: i for i, p in enumerate(periodes)}
	creneaux_cible = [realignement._creneau(p) for p in periodes]
	heures = {p["name"]: realignement._creneau(p)["heures"] for p in periodes}

	seances = []
	# Les séances annulées de la semaine source ne sont pas recopiées.
	source_seances = [s for s in _seances(academic_year, source, filiere, niveau) if s.get("status") != "Annulée"]
	for s in sorted(source_seances,
	                key=lambda r: (str(r["date"]), ordre_periodes.get(r["period"], 99))):
		jour = planning_calendar.parse_date(s["date"]) + decalage
		element = {
			"source": s["name"],
			"cours": s["cours"],
			"intitule": s.get("intitule_label") or s.get("course_label") or s["cours"],
			"type": s["type"],
			"mode": s.get("mode") or "En présentiel",
			"enseignant": s.get("enseignant_id") or None,
			"batiment": s.get("batiment_name") or None,
			"salle": s.get("salle_name") or None,
			"date": str(jour),
			"jour": jours[jour.weekday()] if jour.weekday() < len(jours) else str(jour),
			"period": s["period"],
			"commun": _est_commun(s["cours"]),
			# Séance autorisée pendant un stage : doit le rester après duplication.
			"pendant_stage": bool(s.get("pendant_stage")),
			"motif": "",
		}
		if periodes and s["period"] not in ordre_periodes:
			# Créneau d'un autre planning (ancien planning de la classe) : la copie prend le créneau
			# correspondant du planning de la semaine cible, sinon elle serait invisible.
			equivalent = realignement.correspondant_parmi(s["period"], creneaux_cible)
			if not equivalent:
				element["action"] = "conflit"
				element["motif"] = _("Créneau absent du planning horaire de la classe : à programmer à la main.")
				seances.append(element)
				continue
			element["period"] = equivalent
			element["motif"] = _("Créneau adapté au planning horaire de la classe ({0}).").format(heures[equivalent])
		if not inclure_evaluations and s["type"] not in TYPES_COURS:
			element["action"] = "ignoree"
			element["motif"] = _("Évaluation (non dupliquée par défaut).")
			seances.append(element)
			continue

		salle = element["salle"] if element["mode"] != "En ligne" else None
		liste = planning_conflits.conflits(
			s["cours"], jour, element["period"], salle=salle, type_seance=s["type"],
			enseignant=element["enseignant"], pendant_stage=element["pendant_stage"],
		)
		groupe = planning_conflits.cours_lies(s["cours"]) | {s["cours"]}
		if any(c["type"] == "stage" for c in liste):
			element["action"] = "conflit"
			element["motif"] = next(c["message"] for c in liste if c["type"] == "stage")
		elif any(c["type"] in ("ferie", "evenement") for c in liste):
			element["action"] = "conflit"
			element["motif"] = next(c["message"] for c in liste if c["type"] in ("ferie", "evenement"))
		elif any(c["cours"] in groupe for c in liste):
			element["action"] = "deja_planifiee"
			element["motif"] = _("Déjà programmée sur ce créneau (cours commun planifié par une autre classe).")
		elif any(c["type"] == "classe" for c in liste):
			element["action"] = "conflit"
			element["motif"] = next(c["message"] for c in liste if c["type"] == "classe")
		elif any(c["type"] == "enseignant" for c in liste):
			element["action"] = "conflit"
			element["motif"] = next(c["message"] for c in liste if c["type"] == "enseignant")
		elif any(c["type"] == "salle" for c in liste):
			element["action"] = "sans_salle"
			element["motif"] = _("Salle {0} déjà occupée : séance créée sans salle (à réattribuer).").format(element["salle"])
		else:
			element["action"] = "a_creer"
		seances.append(element)

	# Récapitulatif de la semaine cible, créneau par créneau.
	occupants = {}
	for s in _seances(academic_year, cible, filiere, niveau):
		if s.get("status") == "Annulée":
			continue  # une séance annulée libère son créneau
		cle = (str(planning_calendar.parse_date(s["date"])), s["period"])
		occupants.setdefault(cle, []).append(s)
	a_creer = {(e["date"], e["period"]): e for e in seances if e["action"] in ("a_creer", "sans_salle")}
	evts = planning_calendar.evenements_de_la_semaine(academic_year, cible, filiere, niveau)
	recap = []
	for periode in periodes:
		ligne = {"period": periode["name"], "libelle": periode.get("libelle") or "",
		         "heures": f"{str(periode.get('heure_de_debut'))[:5]} - {str(periode.get('heure_de_fin'))[:5]}", "jours": []}
		for i in range(len(jours)):
			jour = str(cible + timedelta(days=i))
			cle = (jour, periode["name"])
			if cle in occupants:
				s = occupants[cle][0]
				commun = _est_commun(s["cours"])
				ligne["jours"].append({
					"etat": "occupe_commun" if commun else "occupe",
					"texte": s.get("intitule_label") or s["cours"],
				})
			elif cle in a_creer:
				ligne["jours"].append({"etat": a_creer[cle]["action"], "texte": a_creer[cle]["intitule"]})
			elif bloquants := [e for e in evenements.de_la_case(evts, jour, periode.get("heure_de_debut"), periode.get("heure_de_fin"))
							   if e["bloque"]]:
				ligne["jours"].append({"etat": "evenement", "texte": bloquants[0]["titre"]})
			else:
				ligne["jours"].append({"etat": "libre", "texte": ""})
		recap.append(ligne)

	actions = [e["action"] for e in seances]
	etats = [c["etat"] for ligne in recap for c in ligne["jours"]]
	return {
		"semaine_source": str(source),
		"semaine_cible": str(cible),
		"jours": [f"{nom} {(cible + timedelta(days=i)).strftime('%d/%m')}" for i, nom in enumerate(jours)],
		"seances": seances,
		"recapitulatif": recap,
		"stats": {
			"a_creer": actions.count("a_creer"),
			"sans_salle": actions.count("sans_salle"),
			"deja_planifiees": actions.count("deja_planifiee"),
			"conflits": actions.count("conflit"),
			"ignorees": actions.count("ignoree"),
			"creneaux_libres": etats.count("libre"),
			"creneaux_tronc_commun": etats.count("occupe_commun"),
			"creneaux_occupes": etats.count("occupe"),
		},
	}


@frappe.whitelist()
def previsualiser_duplication(academic_year, filiere, niveau, semaine_source, semaine_cible, inclure_evaluations=0):
	"""Ce que donnerait la duplication, sans rien écrire."""
	return _analyser(academic_year, filiere, niveau, semaine_source, semaine_cible, frappe.utils.cint(inclure_evaluations))


@frappe.whitelist(methods=["POST"])
def dupliquer_semaine(academic_year, filiere, niveau, semaine_source, semaine_cible, inclure_evaluations=0):
	"""Recopie les séances libres de la semaine source vers la semaine cible.

	Chaque séance est réenregistrée via Planning Item (validate) : un créneau
	pris entre la prévisualisation et la duplication est simplement signalé.
	"""
	analyse = _analyser(academic_year, filiere, niveau, semaine_source, semaine_cible, frappe.utils.cint(inclure_evaluations))
	creees, echecs, reattribuer = [], [], []
	for e in analyse["seances"]:
		if e["action"] not in ("a_creer", "sans_salle"):
			continue
		sans_salle = e["action"] == "sans_salle"
		# Matériel pédagogique de la séance source : recopié à l'identique. Si le
		# créneau cible n'a plus assez d'unités libres, l'insertion échoue et la
		# séance est signalée (les autres continuent).
		materiels = []
		if frappe.db.table_exists("Planning Materiel"):
			materiels = [
				{"materiel": m.materiel, "quantite": frappe.utils.cint(m.quantite) or 1}
				for m in frappe.get_all(
					"Planning Materiel",
					filters={"parent": e["source"], "parenttype": "Planning Item"},
					fields=["materiel", "quantite"],
				)
			]
		frappe.db.savepoint("udshed_duplication")
		try:
			doc = frappe.get_doc({
				"doctype": "Planning Item",
				"cours": e["cours"],
				"type": e["type"],
				"date": e["date"],
				"period": e["period"],
				"academic_year": academic_year,
				"mode": e["mode"],
				"enseignant": e["enseignant"],
				"batiment": None if sans_salle else e["batiment"],
				"salle": None if sans_salle else e["salle"],
				"pendant_stage": frappe.utils.cint(e.get("pendant_stage")),
				"materiels": materiels,
			}).insert(ignore_permissions=True)
			creees.append(doc.name)
			if sans_salle:
				reattribuer.append({"name": doc.name, "intitule": e["intitule"], "date": e["date"],
									"motif": e["motif"]})
		except frappe.ValidationError as exc:
			# Créneau pris entre-temps : on annule cette seule séance et on continue.
			frappe.db.rollback(save_point="udshed_duplication")
			frappe.clear_messages()
			echecs.append({"intitule": e["intitule"], "date": e["date"], "motif": frappe.utils.strip_html(str(exc))})
	return {"creees": len(creees), "echecs": echecs, "sans_salle": reattribuer,
			"stats": analyse["stats"]}
