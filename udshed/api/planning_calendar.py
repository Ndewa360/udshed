import frappe
from frappe import _
from frappe.query_builder import DocType
from datetime import date, datetime, time, timedelta

import udshed.api.course as course
import udshed.api.planning_permission as planning_permission
from udshed.utils import jours_planning, types_seance
from udshed.utils.types_seance import PROGRESS_TYPES


def parse_date(value):
	if isinstance(value, datetime):
		return value.date()
	if isinstance(value, date):
		return value
	texte = str(value).strip()
	if "T" in texte:
		texte = texte.split("T", 1)[0]
	elif " " in texte:
		texte = texte.split(" ", 1)[0]
	return datetime.strptime(texte[:10], "%Y-%m-%d").date()


def _throw(message, exception=frappe.ValidationError):
	frappe.throw(_(message), exception)


def _log():
	frappe.log_error(title="planning_calendar", message=frappe.get_traceback())


def _cause(exc):
	"""Détail lisible d'une exception inattendue, sans balises HTML."""
	return frappe.utils.strip_html(str(exc)) or exc.__class__.__name__


def _heure_texte(valeur):
	"""« HH:MM:SS » d'une heure Frappe (timedelta, time ou texte) ; None si vide."""
	if valeur in (None, ""):
		return None
	from udshed.utils.planning_conflits import _minutes_heure

	m = _minutes_heure(valeur)
	return f"{m // 60:02d}:{m % 60:02d}:00"


def _resolve_period(half_day):
	if not half_day:
		_throw("Aucun créneau horaire sélectionné.")
	if frappe.db.exists("Planning Period", half_day):
		return half_day
	period = frappe.db.get_value("Planning Period", {"libelle": half_day}, "name")
	if period:
		return period
	_throw("Créneau horaire introuvable : {0}".format(half_day))
	return None


def _unit_info(unit_name):
	if not unit_name or not frappe.db.exists("Teaching Unit", unit_name):
		_throw("Unité d'enseignement introuvable.")
	teachers = frappe.get_all(
		"Course Teacher Item",
		filters={"parent": unit_name},
		pluck="enseignant",
		distinct=True,
	)
	levels = frappe.get_all(
		"Course Field of study level item",
		filters={"parent": unit_name},
		fields=["filiere", "niveau", "course_poid"],
	)
	return {
		"name": unit_name,
		"intitule": frappe.db.get_value("Teaching Unit", unit_name, "intitule_cours") or unit_name,
		"teachers": [teacher for teacher in teachers if teacher],
		"levels": levels,
	}


def _level_label(niveau):
	if not niveau:
		return ""
	label = frappe.db.get_value("Field of study Level", niveau, "level")
	return label or niveau


def _minutes(value):
	if isinstance(value, timedelta):
		return int(value.total_seconds() // 60)
	if isinstance(value, time):
		return value.hour * 60 + value.minute
	texte = str(value or "").strip()
	if "T" in texte:
		texte = texte.split("T", 1)[1]
	parties = texte.split(":")
	if len(parties) >= 2 and parties[0].strip().isdigit() and parties[1].strip().isdigit():
		return int(parties[0]) * 60 + int(parties[1])
	return 0


def _period_hours(period, cache):
	if not period:
		return 0.0
	if period not in cache:
		row = frappe.db.get_value(
			"Planning Period", period, ["heure_de_debut", "heure_de_fin"], as_dict=True
		)
		cache[period] = max(0, _minutes(row.heure_de_fin) - _minutes(row.heure_de_debut)) / 60 if row else 0.0
	return cache[period]


def _period_start(period, cache):
	if not period:
		return 0
	if period not in cache:
		row = frappe.db.get_value("Planning Period", period, "heure_de_debut")
		cache[period] = _minutes(row)
	return cache[period]


def _format_hours(value):
	if not value:
		return "0"
	if float(value).is_integer():
		return str(int(value))
	return ("{0:.2f}".format(float(value)).rstrip("0").rstrip(".")).replace(".", ",")


def _attach_progress(rows):
	"""Avancement horaire de chaque séance (heures faites / volume prévu).

	Les cours liés sont un seul enseignement : les heures se cumulent sur tout
	le groupe ; le volume de référence est celui du cours affiché (celui de la
	grille consultée).
	"""
	from udshed.utils.planning_conflits import groupe_du_cours

	if not rows:
		return
	affiches = sorted({str(row.get("cours_affiche") or row.cours) for row in rows if row.cours})
	years = sorted({str(row.academic_year) for row in rows if row.academic_year})
	if not affiches or not years:
		return

	groupe_de = {}
	for nom in {str(row.cours) for row in rows if row.cours} | set(affiches):
		membres = groupe_du_cours(nom)
		cle = min(membres)
		for m in membres:
			groupe_de[m] = cle
	unites = sorted(groupe_de)

	totals = {}
	for unit in frappe.get_all(
		"Teaching Unit",
		filters={"name": ["in", affiches]},
		fields=["name", "nombre_dheure_cm", "nombre_dheure_td", "nombre_dheure_tp"],
	):
		totals[unit.name] = sum(
			frappe.utils.flt(unit.get(field) or 0)
			for field in ("nombre_dheure_cm", "nombre_dheure_td", "nombre_dheure_tp")
		)

	all_items = frappe.get_all(
		"Planning Item",
		filters={
			"cours": ["in", unites],
			"academic_year": ["in", years],
			"type": ["in", sorted(PROGRESS_TYPES)],
			"status": ["!=", "Annulée"],
		},
		fields=["name", "cours", "academic_year", "date", "period", "creation"],
	)
	duration_cache = {}
	start_cache = {}
	all_items.sort(
		key=lambda item: (
			parse_date(item.date) if item.date else date.min,
			_period_start(item.period, start_cache),
			item.creation or "",
		)
	)

	cumulative = {}
	heures_par_item = {}
	for item in all_items:
		key = (groupe_de.get(item.cours, item.cours), item.academic_year)
		previous = cumulative.get(key, 0.0)
		current = previous + _period_hours(item.period, duration_cache)
		cumulative[key] = current
		heures_par_item[item.name] = (previous, current)

	for row in rows:
		if row.name not in heures_par_item:
			continue
		previous, current = heures_par_item[row.name]
		total = totals.get(str(row.get("cours_affiche") or row.cours), 0.0)
		state = "normal"
		is_last = False
		extra = 0.0
		if total:
			if current > total:
				state = "depassement"
				extra = current - total
			elif previous < total <= current:
				state = "termine"
				is_last = True
			elif current >= total:
				state = "termine"
		row.update({
			"progress_done_hours": current,
			"progress_total_hours": total,
			"progress_label": (
				"{0}/{1} h".format(_format_hours(current), _format_hours(total))
				if total
				else "{0} h/—".format(_format_hours(current))
			),
			"progress_state": state,
			"progress_is_last": is_last,
			"progress_extra_hours": extra,
			"progress_extra_label": _format_hours(extra),
			"progress_pct": min(100.0, round(current / total * 100, 1)) if total else 0.0,
		})


@frappe.whitelist()
def classes_du_planning():
	"""Classes proposées dans le filtre « Classe » du planning (filière + niveau en un seul champ) :
	toutes pour l'administrateur ; celles dont l'utilisateur est coordonnateur ou gestionnaire de planning ;
	celles de son périmètre pour le personnel en consultation. Un simple enseignant consulte son propre planning
	(filtre Enseignant) : liste vide.

	[{value: ligne de niveau, label: « Filière — Niveau », description, filiere, faculty}]"""
	scope = planning_permission.get_scope()
	condition, params = "", {}
	if not scope["is_admin"]:
		if not ((scope["can_plan"] or scope.get("lecteur")) and scope["niveaux"]):
			return []
		condition, params = "and fsl.name in %(niveaux)s", {"niveaux": tuple(scope["niveaux"])}
	lignes = frappe.db.sql(f"""
		select fsl.name as value, fsl.level, fs.name as filiere, fs.name_of_field, fs.field_of_study_code as code,
			fs.faculte as faculty
		from `tabField of study Level` fsl
		join `tabField of study` fs on fs.name = fsl.parent
		where fsl.parenttype = 'Field of study' {condition}
		order by fs.name_of_field, fsl.idx""", params, as_dict=True)
	return [{
		"value": l.value,
		"label": "{0} — {1}".format(l.name_of_field or l.filiere, l.level or ""),
		"description": " · ".join(x for x in [l.code, l.faculty] if x),
		"filiere": l.filiere,
		"faculty": l.faculty,
	} for l in lignes]


@frappe.whitelist()
def get_week_planning(academic_year, week_start, filiere=None, niveau=None, teacher=None, faculty=None):
	scope = planning_permission.assert_can_view_planning(academic_year, faculty, filiere, niveau, teacher)
	f = scope["filters"]
	return semaine_planning(f["academic_year"], week_start, f["filiere"], f["niveau"], f["teacher"], f["faculty"])


def semaine_planning(academic_year, week_start, filiere=None, niveau=None, teacher=None, faculty=None):
	"""Séances de la semaine, au format de la page Planning. SANS contrôle d'accès : l'appelant l'a fait
	(get_week_planning pour le personnel, udshed.api.consultation pour l'étudiant et sa seule classe)."""
	try:
		PlanningItem = DocType("Planning Item")
		TeachingUnit = DocType("Teaching Unit")
		Course = DocType("Course")
		CourseNiveauFiliere = DocType("Course Field of study level item")
		CourseEnseignant = DocType("Course Teacher Item")
		FieldOfStudy = DocType("Field of study")
		Creneau = DocType("Planning Period")
		date_week_start = parse_date(week_start)

		query = (
			frappe.qb.from_(PlanningItem)
			.join(TeachingUnit)
			.on(PlanningItem.cours == TeachingUnit.name)
			.left_join(Course)
			.on(TeachingUnit.course == Course.name)
			.left_join(CourseNiveauFiliere)
			.on(CourseNiveauFiliere.parent == TeachingUnit.name)
			.left_join(FieldOfStudy)
			.on(FieldOfStudy.name == CourseNiveauFiliere.filiere)
			.left_join(CourseEnseignant)
			.on(CourseEnseignant.parent == TeachingUnit.name)
			# Heures et planning du créneau : la grille sait placer une séance dont le créneau n'est pas
			# dans le planning affiché (ancien planning, autre classe d'un enseignant).
			.left_join(Creneau)
			.on(Creneau.name == PlanningItem.period)
			.select(
				TeachingUnit.course,
				Course.intitule.as_("course_label"),
				TeachingUnit.intitule_cours.as_("intitule_label"),
				PlanningItem.salle,
				PlanningItem.batiment,
				PlanningItem.name,
				PlanningItem.type,
				PlanningItem.cours,
				PlanningItem.date,
				PlanningItem.period,
				PlanningItem.mode,
				PlanningItem.status,
				PlanningItem.pendant_stage,
				PlanningItem.academic_year,
				CourseNiveauFiliere.niveau,
				CourseNiveauFiliere.filiere,
				FieldOfStudy.faculte.as_("faculty"),
				CourseEnseignant.enseignant,
				PlanningItem.enseignant.as_("enseignant_seance"),
				Creneau.libelle.as_("periode_libelle"),
				Creneau.heure_de_debut.as_("periode_debut"),
				Creneau.heure_de_fin.as_("periode_fin"),
				Creneau.parent.as_("periode_calendrier"),
			)
			.where(
				(PlanningItem.academic_year == academic_year)
				& (PlanningItem.date >= date_week_start)
				& (PlanningItem.date < frappe.utils.add_days(date_week_start, jours_planning.nombre()))
			)
			.distinct()
		)
		condition_classe = None
		if faculty:
			condition_classe = FieldOfStudy.faculte == faculty
		if filiere:
			c = CourseNiveauFiliere.filiere == filiere
			condition_classe = c if condition_classe is None else condition_classe & c
		if niveau:
			c = CourseNiveauFiliere.niveau == niveau
			condition_classe = c if condition_classe is None else condition_classe & c
		if condition_classe is not None:
			# Séances des cours liés (même cours, autre intitulé, autre grille) :
			# elles occupent aussi cette classe et doivent y apparaître.
			lies = _cours_lies_a_la_classe(academic_year, filiere, niveau) if (filiere and niveau) else []
			query = query.where(condition_classe | PlanningItem.cours.isin(lies) if lies else condition_classe)
		if teacher:
			# Toutes les séances de l'enseignant, dans toutes ses classes, y
			# compris celles d'un cours lié (cours commun planifié via une
			# autre grille) : c'est le même enseignement, comme pour les conflits.
			cours_enseignant = _cours_de_lenseignant(academic_year, teacher)
			if not cours_enseignant:
				return []
			query = query.where(PlanningItem.cours.isin(cours_enseignant)
								| (PlanningItem.enseignant == teacher))

		data = query.run(as_dict=True)
		seen = {}
		for row in data:
			pid = row.name
			# L'intervenant de la séance fait foi (remplaçant, vacataire) ; à défaut,
			# les enseignants de l'UE, pour ne pas réécrire l'historique existant.
			enseignant = row.get("enseignant_seance") or row.enseignant
			if pid not in seen:
				row._teachers = []
				seen[pid] = row
			if enseignant and enseignant not in seen[pid]._teachers:
				seen[pid]._teachers.append(enseignant)

		teacher_cache = {}
		room_cache = {}
		classes_cache = {}
		for doc in seen.values():
			doc["teacher_ids"] = [t for t in (doc._teachers or []) if t]
			doc["teachers"] = [_format_teacher(t, teacher_cache) for t in doc["teacher_ids"]]
			doc["enseignant"] = doc["teachers"][0] if doc["teachers"] else ""
			doc["enseignant_id"] = doc["teacher_ids"][0] if doc["teacher_ids"] else ""
			del doc["_teachers"]
			doc["niveau_label"] = _level_label(doc.niveau)
			doc["salle_name"] = doc.salle or ""
			doc["batiment_name"] = doc.batiment or ""
			doc["salle"] = _room_code(doc.salle, room_cache)
			doc["batiment"] = _batiment_code(doc.batiment, room_cache)
			doc["cours_affiche"] = doc.cours
			# Toutes les classes qui suivent la séance (tronc commun, cours
			# liés) : une ligne par séance ne porte qu'UNE classe dans `niveau`.
			doc["classes"] = _classes_label(doc.cours, classes_cache)
			for champ in ("periode_debut", "periode_fin"):
				doc[champ] = _heure_texte(doc.get(champ))
		rows = list(seen.values())
		# Statut fixé à la main (pointage) : affiché et repris dans la fenêtre de modification.
		if rows and frappe.db.has_column("Planning Item", "pointage_manuel"):
			manuels = set(frappe.get_all(
				"Planning Item",
				filters={"name": ["in", [r.name for r in rows]], "pointage_manuel": 1},
				pluck="name",
			))
			for row in rows:
				row["pointage_manuel"] = 1 if row.name in manuels else 0
		# Matériel pédagogique réservé (affiché sur la carte et repris dans la fenêtre de modification).
		if rows and frappe.db.table_exists("Planning Materiel"):
			from udshed.utils.materiel import noms_par_seance

			noms = noms_par_seance([r.name for r in rows])
			choisis = {}
			for m in frappe.get_all("Planning Materiel", filters={"parenttype": "Planning Item",
																   "parent": ["in", [r.name for r in rows]]},
									fields=["parent", "materiel"]):
				choisis.setdefault(m.parent, []).append(m.materiel)
			for row in rows:
				row["materiels"] = noms.get(row.name, "")
				row["materiels_ids"] = choisis.get(row.name, [])
		if filiere and niveau:
			_afficher_selon_la_grille(rows, academic_year, filiere, niveau)
		_attach_progress(rows)
		return rows
	except (frappe.ValidationError, frappe.PermissionError):
		raise
	except Exception as exc:
		_log()
		_throw("Erreur lors du chargement du planning : {0}".format(_cause(exc)))


def _cours_de_lenseignant(academic_year, teacher):
	"""Cours (Teaching Unit) de l'année où l'enseignant intervient, élargis aux
	cours qui leur sont liés (groupe de cours commun)."""
	from udshed.utils.planning_conflits import groupe_du_cours

	propres = frappe.db.sql_list(
		"""
		SELECT DISTINCT tu.name FROM `tabTeaching Unit` tu
		INNER JOIN `tabCourse Teacher Item` ct ON ct.parent = tu.name AND ct.parenttype = 'Teaching Unit'
		WHERE tu.academic_year = %s AND ct.enseignant = %s
		""",
		(academic_year, teacher),
	)
	cours = set()
	for name in propres:
		cours |= groupe_du_cours(name)
	return sorted(cours)


def _classes_label(teaching_unit, cache):
	"""Libellés « Filière Niveau » de toutes les classes d'un cours (cours liés compris)."""
	if teaching_unit not in cache:
		from udshed.utils.planning_conflits import classes_du_cours

		cache[teaching_unit] = sorted(
			"{0} {1}".format(filiere, _level_label(niveau) or niveau).strip()
			for filiere, niveau in classes_du_cours(teaching_unit)
		)
	return list(cache[teaching_unit])


def _afficher_selon_la_grille(rows, academic_year, filiere, niveau):
	"""Séance d'un cours lié planifiée via une autre grille : on l'affiche avec
	le cours de LA grille consultée (code, intitulé), pas celui de l'autre classe.

	`cours` reste le cours réellement planifié (modification / suppression) ;
	`cours_affiche` est le cours de la classe consultée.
	"""
	from udshed.utils.planning_conflits import groupe_du_cours

	propres = set(
		frappe.db.sql_list(
			"""
			SELECT DISTINCT tu.name FROM `tabTeaching Unit` tu
			INNER JOIN `tabCourse Field of study level item` l ON l.parent = tu.name AND l.parenttype = 'Teaching Unit'
			WHERE tu.academic_year = %s AND l.filiere = %s AND l.niveau = %s
			""",
			(academic_year, filiere, niveau),
		)
	)
	label = _level_label(niveau)
	for row in rows:
		if row.cours in propres:
			continue
		equivalents = sorted(groupe_du_cours(row.cours) & propres)
		if not equivalents:
			continue
		tu = frappe.db.get_value("Teaching Unit", equivalents[0], ["name", "course", "intitule_cours"], as_dict=True)
		row["cours_affiche"] = tu.name
		row["cours_lie"] = 1
		row["cours_planifie_label"] = row.get("intitule_label") or row.cours
		row["course"] = tu.course
		row["intitule_label"] = tu.intitule_cours or tu.name
		row["course_label"] = frappe.db.get_value("Course", tu.course, "intitule") or tu.intitule_cours
		row["filiere"] = filiere
		row["niveau"] = niveau
		row["niveau_label"] = label


def _cours_lies_a_la_classe(academic_year, filiere, niveau):
	"""Cours d'autres grilles liés (groupe de cours commun) à un cours de la classe."""
	if not frappe.get_meta("Teaching Unit").has_field("groupe_cours_commun"):
		return []
	groupes = frappe.db.sql_list(
		"""
		SELECT DISTINCT tu.groupe_cours_commun
		FROM `tabTeaching Unit` tu
		INNER JOIN `tabCourse Field of study level item` l ON l.parent = tu.name AND l.parenttype = 'Teaching Unit'
		WHERE tu.academic_year = %s AND l.filiere = %s AND l.niveau = %s
		  AND IFNULL(tu.groupe_cours_commun, '') != ''
		""",
		(academic_year, filiere, niveau),
	)
	if not groupes:
		return []
	return frappe.get_all("Teaching Unit", filters={"groupe_cours_commun": ["in", groupes]}, pluck="name")


def _format_teacher(teacher, cache):
	if not teacher:
		return ""
	if teacher not in cache:
		row = frappe.db.get_value(
			"Teacher", teacher, ["grade", "first_name", "last_name"], as_dict=True
		)
		cache[teacher] = (
			" ".join(part for part in [row.grade or "", row.first_name or "", row.last_name or ""] if part).strip()
			if row
			else teacher
		)
	return cache[teacher]


def _room_code(room, cache):
	if not room:
		return ""
	if room not in cache:
		cache[room] = frappe.db.get_value("Room", room, "code") or ""
	return cache[room]


def _batiment_code(batiment, cache):
	if not batiment:
		return ""
	key = "b:" + batiment
	if key not in cache:
		cache[key] = frappe.db.get_value("Building", batiment, "code") or ""
	return cache[key]


def _verifier_droit_planifier(academic_year, teaching_unit, filiere=None, niveau=None):
	"""Contrôle d'accès pour la classe effectivement planifiée (tronc commun compris)."""
	faculty = frappe.db.get_value("Field of study", filiere, "faculte") if filiere else None
	return planning_permission.assert_can_plan(academic_year, faculty, filiere, niveau, teaching_unit)


@frappe.whitelist()
def periodes_stage(academic_year, week_start, filiere=None, niveau=None):
	"""Périodes de stage de la classe qui touchent la semaine (bande affichée au-dessus du planning)."""
	if not (filiere and niveau) or not frappe.db.table_exists("Periode Stage"):
		return []
	planning_permission.assert_can_view_planning(academic_year, None, filiere, niveau, None)
	debut = parse_date(week_start)
	fin = jours_planning.fin_semaine(debut)
	return frappe.get_all("Periode Stage", filters={"academic_year": academic_year, "filiere": filiere,
												  "niveau": niveau, "date_debut": ["<=", fin],
												  "date_fin": [">=", debut]},
						  fields=["name", "libelle", "type_travail", "date_debut", "date_fin"],
						  order_by="date_debut asc")


@frappe.whitelist()
def evenements_semaine(academic_year, week_start, filiere=None, niveau=None, teacher=None):
	"""Événements affichés sur le planning de la semaine (cases occupées)."""
	planning_permission.assert_can_view_planning(academic_year, None, filiere, niveau, teacher)
	return evenements_de_la_semaine(academic_year, week_start, filiere, niveau, teacher)


def evenements_de_la_semaine(academic_year, week_start, filiere=None, niveau=None, teacher=None):
	"""Même contenu, SANS contrôle d'accès : l'appelant l'a fait (PDF, e-mail, espace étudiant)."""
	from udshed.utils import evenements

	debut = parse_date(week_start)
	return evenements.semaine(debut, jours_planning.fin_semaine(debut), filiere, niveau, teacher, academic_year)


def _materiels(valeur):
	"""Liste des matériels choisis au planning (JSON ou liste de noms, éventuellement {materiel, quantite})."""
	if valeur in (None, ""):
		return None
	liste = frappe.parse_json(valeur) if isinstance(valeur, str) else valeur
	lignes = []
	for m in liste or []:
		nom, qte = (m.get("materiel"), m.get("quantite") or 1) if isinstance(m, dict) else (m, 1)
		if nom:
			lignes.append({"materiel": nom, "quantite": frappe.utils.cint(qte) or 1})
	return lignes


@frappe.whitelist()
def materiels_disponibles(day_of_week, half_day, planning_item=None):
	"""Matériel pédagogique libre sur ce créneau (dialogue du planning)."""
	from udshed.utils import materiel

	planning_permission.assert_can_view_planning(require_filters=False)
	return materiel.disponibles(parse_date(day_of_week), _resolve_period(half_day), planning_item)


@frappe.whitelist()
def create_planning(academic_year, cours, course_type, day_of_week, half_day, batiment=None, salle=None, mode="En présentiel", filiere=None, niveau=None, pendant_stage=0, materiels=None, enseignant=None):
	"""Crée une séance. `filiere` / `niveau` : classe affichée dans la page (celle
	que l'utilisateur planifie) ; les conflits sont contrôlés par Planning Item.
	Séance TPE ou séance pendant une période de stage : sans enseignant ni salle à réserver."""
	try:
		course_type = types_seance.normaliser_planning(course_type)
		period = _resolve_period(half_day)
		day_date = parse_date(day_of_week)
		teaching_unit = course.get_single_teaching_unit(cours, academic_year)
		unit_info = _unit_info(teaching_unit.name)
		est_stage = bool(teaching_unit.get("est_un_stage"))
		if est_stage:
			# Un cours marqué « Est un stage » se programme obligatoirement en type Stage.
			course_type = types_seance.STAGE
		elif course_type == types_seance.STAGE:
			_throw("Seul un cours marqué « Est un stage » peut être programmé avec le type « Stage ».")
		scope = _verifier_droit_planifier(academic_year, teaching_unit.name, filiere, niveau)
		if not unit_info["teachers"] and not types_seance.sans_enseignant(course_type):
			_throw("Le cours « {0} » n'a pas d'enseignant assigné.".format(unit_info["intitule"]))
		with planning_permission.as_coordinator(scope):
			planning = frappe.get_doc({
				"doctype": "Planning Item",
				"cours": teaching_unit.name,
				"type": course_type,
				"date": day_date,
				"period": period,
				"academic_year": academic_year,
				"batiment": batiment,
				"salle": salle,
				"mode": mode,
				"enseignant": enseignant or None,
				"pendant_stage": frappe.utils.cint(pendant_stage),
				"materiels": _materiels(materiels) or [],
			})
			planning.insert(ignore_permissions=True)
		return {"status": True, "data": planning.as_dict()}
	except (frappe.ValidationError, frappe.PermissionError):
		raise
	except Exception as exc:
		_log()
		_throw("Erreur lors de la création du planning : {0}".format(_cause(exc)))


@frappe.whitelist()
def update_planning(planning_item_name, academic_year, cours, course_type, day_of_week, half_day, batiment=None, salle=None, mode="En présentiel", filiere=None, niveau=None, statut=None, pendant_stage=None, materiels=None, enseignant=None):
	try:
		planning_item = frappe.get_doc("Planning Item", planning_item_name)
		course_type = types_seance.normaliser_planning(course_type)
		period = _resolve_period(half_day)
		day_date = parse_date(day_of_week)
		teaching_unit = course.get_single_teaching_unit(cours, academic_year)
		unit_info = _unit_info(teaching_unit.name)
		est_stage = bool(teaching_unit.get("est_un_stage"))
		if est_stage:
			# Un cours marqué « Est un stage » se programme obligatoirement en type Stage.
			course_type = types_seance.STAGE
		elif course_type == types_seance.STAGE:
			_throw("Seul un cours marqué « Est un stage » peut être programmé avec le type « Stage ».")
		# Droit sur la séance existante ET sur le cours de remplacement.
		_verifier_droit_planifier(planning_item.academic_year, planning_item.cours, filiere, niveau)
		scope = _verifier_droit_planifier(academic_year, teaching_unit.name, filiere, niveau)
		if not unit_info["teachers"] and not types_seance.sans_enseignant(course_type):
			_throw("Le cours « {0} » n'a pas d'enseignant assigné.".format(unit_info["intitule"]))
		if pendant_stage is not None:
			planning_item.pendant_stage = frappe.utils.cint(pendant_stage)
		planning_item.cours = teaching_unit.name
		planning_item.type = course_type
		planning_item.date = day_date
		planning_item.period = period
		planning_item.academic_year = academic_year
		planning_item.mode = mode
		planning_item.enseignant = enseignant or None
		if statut:
			from udshed.utils import pointage

			if statut == pointage.STATUT_AUTO:
				# « Planifiée » : la séance redevient gérée par le pointage du dimanche.
				planning_item.flags.pointage_automatique = True
				planning_item.pointage_manuel = 0
				planning_item.status = pointage.statut_automatique(day_date)
			elif statut in pointage.STATUTS:
				if statut == "Fait" and day_date > frappe.utils.getdate():
					_throw("Une séance future ne peut pas être pointée « Fait ».")
				# Choix explicite (même « Non fait » déjà en place) : fixé à la main.
				planning_item.status = statut
				planning_item.pointage_manuel = 1
			else:
				_throw("Statut de séance invalide : {0}".format(statut))
		planning_item.batiment = batiment
		planning_item.salle = salle
		choix = _materiels(materiels)
		if choix is not None:
			planning_item.set("materiels", choix)
		with planning_permission.as_coordinator(scope):
			planning_item.save(ignore_permissions=True)
		return {"status": True, "data": planning_item.as_dict()}
	except (frappe.ValidationError, frappe.PermissionError):
		raise
	except Exception as exc:
		_log()
		_throw("Erreur lors de la modification du planning : {0}".format(_cause(exc)))


@frappe.whitelist()
def delete_planning(planning_name, filiere=None, niveau=None):
	try:
		planning = frappe.get_doc("Planning Item", planning_name)
		scope = _verifier_droit_planifier(planning.academic_year, planning.cours, filiere, niveau)
		# Contenu de la séance, pour pouvoir annuler la suppression (udshed.api.planning_saisie.retablir).
		from udshed.api.planning_saisie import instantane

		copie = instantane(planning)
		with planning_permission.as_coordinator(scope):
			planning.delete(ignore_permissions=True)
		return {"supprimee": planning_name, "instantane": copie}
	except (frappe.ValidationError, frappe.PermissionError):
		raise
	except Exception as exc:
		_log()
		_throw("Erreur lors de la suppression du planning : {0}".format(_cause(exc)))


@frappe.whitelist()
def get_planning_type(field_of_study_level, week_start, academic_year):
	try:
		filiere = (
			frappe.db.get_value("Field of study Level", field_of_study_level, "parent")
			if field_of_study_level else None
		)
		faculty = frappe.db.get_value("Field of study", filiere, "faculte") if filiere else None
		planning_permission.assert_can_view_planning(
			academic_year, faculty, filiere, field_of_study_level or None, require_filters=False
		)
		return type_planning(field_of_study_level, week_start, academic_year)
	except (frappe.ValidationError, frappe.PermissionError):
		raise
	except Exception as exc:
		_log()
		_throw("Erreur lors de la détermination du type de planning : {0}".format(_cause(exc)))


def type_planning(field_of_study_level, week_start, academic_year):
	"""« Examen » si une session d'examen de la classe couvre la semaine, sinon « Cours » (SANS contrôle
	d'accès : l'appelant l'a fait)."""
	try:
		if not field_of_study_level:
			return "Cours"
		week_start_date = parse_date(week_start)
		session_exam = frappe.get_all(
			"Session Examen",
			filters=[
				["academic_year", "=", academic_year],
				["date_debut", "<=", week_start_date],
				["date_de_fin", ">=", week_start_date],
				["Session Examen Field of study Level", "niveau", "=", field_of_study_level],
			],
			fields=["name"],
			distinct=True,
		)
		return "Examen" if session_exam else "Cours"
	except (frappe.ValidationError, frappe.PermissionError):
		raise
	except Exception as exc:
		_log()
		_throw("Erreur lors de la détermination du type de planning : {0}".format(_cause(exc)))
