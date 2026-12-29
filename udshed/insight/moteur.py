"""Moteur de calcul du module Insight (source unique de vérité).

Toutes les statistiques (avancement pédagogique et coût des vacations) sont
calculées ici, à partir de données chargées en quelques requêtes.

Règles
------
Cours (Teaching Unit)
  Le volume de référence (« cible ») est celui du cours DE L'ANNÉE :
  CM + TD + TP du Teaching Unit (modifiable dans la grille), jamais celui du
  catalogue Course. Le TPE (travail personnel) n'est pas une heure encadrée.

Séances (Planning Item)
  Types normalisés d'après `udshed.utils.types_seance` (source unique) :
  - heures de cours : CM, TD, TP ;
  - évaluations      : CC, EXAMEN, RATTRAPAGE (comptées à part, ni dans les
                      heures ni dans la paie) ;
  - hors heures      : TPE, STAGE (ni heures encadrées, ni évaluations) ; ils
                      restent comptés dans le nombre de séances et par type.
  - planifiée : toute séance non annulée ;
  - échue     : séance non annulée dont l'heure de fin est passée ;
  - pointée   : séance marquée « Fait » ;
  - annulée   : séance marquée « Annulée » (ignorée partout).
  Les durées sont exactes (minutes), sans troncature.

Cours liés (groupe de cours commun)
  Une séance planifiée via un cours du groupe compte pour CHAQUE cours du
  groupe (c'est le même enseignement) : progression identique à celle du
  planning. En revanche, les totaux d'heures et de séances ne comptent
  l'enseignement qu'UNE fois (déduplication par groupe) ; sinon les cours liés
  gonfleraient artificiellement les indicateurs.

Statut d'un cours
  sans_volume (cible nulle), non_planifie, en_cours, termine, depassement ;
  indicateurs : en_retard (réalisé < avancement attendu du semestre − 20 pts),
  planning_incomplet (planifié < cible), surplanifie (planifié > cible).

Finance (vacations)
  - seuls les enseignants dont le statut est explicitement « Vacataire » sont
    rémunérés ; les permanents (et tout statut vide ou autre, par prudence)
    ont un coût nul (heures de service) ;
  - taux horaire selon le barème (utils/bareme_vacations.py) : taux négocié
    de la convention, barème de la filière, de la faculté, général, puis
    tableau des réglages ; clé = titre de l'enseignant, à défaut déduite de
    son grade ; la classe est celle du cours porteur de la séance ; un taux
    manquant produit une alerte ;
  - plusieurs enseignants sur un même type (ex. deux CM) se partagent les
    heures : le tarif d'une heure est la moyenne de leurs tarifs ;
  - coût d'une séance = durée × tarif moyen du type, calculé UNE fois, puis
    réparti à parts égales entre les classes servies (tronc commun / cours
    liés) : les montants par classe, filière ou faculté s'additionnent ;
  - budget d'un enseignement (groupe de cours liés ou cours seul) = volume ×
    tarif, compté une fois, réparti de même entre ses classes.
"""

import calendar
import unicodedata
from datetime import date, datetime, timedelta

import frappe
from frappe import _
from frappe.utils import flt, getdate, now_datetime

from udshed.utils import types_seance as ts

# Types « horaires » : seuls ceux-là portent un volume encadré et une paie.
TYPES_COURS = ("CM", "TD", "TP")
TYPES_EVALUATION = ("CC", "EXAMEN", "RATTRAPAGE")
# Types programmés sans volume encadré ni évaluation (comptés comme séances).
TYPES_SANS_HEURES = ("TPE", "STAGE")
LIBELLES_TYPES = {
	"CM": "Cours magistral (CM)", "TD": "Travaux dirigés (TD)", "TP": "Travaux pratiques (TP)",
	"CC": "Contrôle continu", "EXAMEN": "Examen", "RATTRAPAGE": "Rattrapage",
	"TPE": "Travail personnel (TPE)", "STAGE": "Stage", "AUTRE": "Autre",
}
CHAMP_HEURES = {"CM": "nombre_dheure_cm", "TD": "nombre_dheure_td", "TP": "nombre_dheure_tp"}
CODES_PLANNING = {
	ts.CM: "CM", ts.TD: "TD", ts.TP: "TP", ts.CC: "CC",
	ts.EXAMEN_NORMAL: "EXAMEN", ts.EXAMEN_RATTRAPAGE: "RATTRAPAGE",
	ts.TPE: "TPE", ts.STAGE: "STAGE",
}
STATUT_FAIT = "Fait"
STATUT_ANNULE = "Annulée"
SEUIL_RETARD = 0.20
MOIS = ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
        "septembre", "octobre", "novembre", "decembre"]
# Correspondance grade -> titre de rémunération quand le titre n'est pas renseigné.
TITRE_PAR_GRADE = {"Pr": "Professeur", "Dr": "Chargé de Cours"}


def _sans_accents(texte):
	return unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode().lower()


def type_seance(libelle):
	"""« Traveaux Dirigés (TD) », « Travaux Dirigés (TD) », « TD »… -> code normalisé.

	S'appuie sur `udshed.utils.types_seance` (source unique des libellés) puis
	retombe sur une comparaison insensible à la casse et aux accents pour les
	variantes non répertoriées (données anciennes, saisies manuelles, import).
	"""
	canonique = ts.normaliser_planning(libelle)
	if canonique in CODES_PLANNING:
		return CODES_PLANNING[canonique]
	t = _sans_accents(libelle)
	if "stage" in t:
		return "STAGE"
	if "tpe" in t or "personnel" in t:
		return "TPE"
	if "rattrapage" in t:
		return "RATTRAPAGE"
	if "(cc)" in t or "controle" in t or "controlle" in t:
		return "CC"
	if "examen" in t:
		return "EXAMEN"
	for code in TYPES_COURS:
		if f"({code.lower()})" in t or t.strip() == code.lower():
			return code
	if t.startswith("cours"):
		return "CM"
	return "AUTRE"


def _minutes(valeur):
	if isinstance(valeur, timedelta):
		return valeur.total_seconds() / 60
	if hasattr(valeur, "hour"):
		return valeur.hour * 60 + valeur.minute
	parties = str(valeur or "0:0").split(":")
	try:
		return int(parties[0]) * 60 + int(parties[1])
	except (ValueError, IndexError):
		return 0


def _pct(numerateur, denominateur):
	return round(100.0 * numerateur / denominateur, 1) if denominateur else 0.0


# ---------------------------------------------------------------------------
# Bornes des semestres
# ---------------------------------------------------------------------------
def bornes_annee(academic_year):
	"""(début, fin) de l'année académique d'après ses mois et années."""
	doc = frappe.db.get_value(
		"Academic Year", academic_year, ["start_month", "start_year", "end_month", "end_year"], as_dict=True
	)
	if not doc or not doc.start_year or not doc.end_year:
		return None
	def mois(nom, defaut):
		# Correspondance exacte après normalisation (« Févriér » -> « fevrier ») :
		# comparer des préfixes confondrait juin et juillet.
		cle = _sans_accents(nom).strip()
		return MOIS.index(cle) + 1 if cle in MOIS else defaut
	m_debut, m_fin = mois(doc.start_month, 9), mois(doc.end_month, 6)
	debut = date(int(doc.start_year), m_debut, 1)
	fin = date(int(doc.end_year), m_fin, calendar.monthrange(int(doc.end_year), m_fin)[1])
	return (debut, fin) if fin > debut else None


def bornes_semestre(academic_year, semestre, cache=None):
	"""Semestre 1 = première moitié de l'année, semestre 2 = seconde moitié."""
	cache = {} if cache is None else cache
	if academic_year not in cache:
		cache[academic_year] = bornes_annee(academic_year)
	annee = cache[academic_year]
	if not annee:
		return None
	debut, fin = annee
	milieu = debut + (fin - debut) / 2
	if semestre == "Semestre 1":
		return debut, milieu
	if semestre == "Semestre 2":
		return milieu, fin
	return debut, fin


def avancement_attendu(bornes, aujourd_hui=None):
	"""Part de la période écoulée (0 à 1)."""
	if not bornes:
		return None
	debut, fin = bornes
	aujourd_hui = aujourd_hui or getdate()
	if aujourd_hui <= debut:
		return 0.0
	if aujourd_hui >= fin:
		return 1.0
	return (aujourd_hui - debut).days / max(1, (fin - debut).days)


# ---------------------------------------------------------------------------
# Chargement des données
# ---------------------------------------------------------------------------
class Donnees:
	"""Données brutes d'une année académique, chargées en lot."""

	def __init__(self, academic_year, semestre=None):
		self.academic_year = academic_year
		self.semestre = semestre
		self.cours = {}          # tu -> dict (classes, heures, groupe…)
		self.classes = {}        # (filiere, niveau) -> dict (libellés, faculté)
		self.enseignants = {}    # teacher -> dict (nom, statut, titre)
		self.affectations = {}   # tu -> [(teacher, type)]
		self.seances = []        # dicts
		self.tarifs = {}         # titre -> prix horaire (barème général des réglages)
		self.bareme = None       # utils.bareme_vacations.Bareme
		self.taux_negocies = {}  # teacher -> taux de la convention (taux négocié)
		self._charger()

	def _charger(self):
		avec_groupe = frappe.db.has_column("Teaching Unit", "groupe_cours_commun")
		avec_stage = frappe.db.has_column("Teaching Unit", "est_un_stage")
		condition_semestre = "AND tu.semestre = %(semestre)s" if self.semestre else ""
		lignes = frappe.db.sql(
			f"""
			SELECT tu.name, tu.course, tu.intitule_cours, tu.semestre,
			       tu.nombre_dheure_cm, tu.nombre_dheure_td, tu.nombre_dheure_tp,
			       {"tu.groupe_cours_commun" if avec_groupe else "NULL"} AS groupe,
			       {"tu.est_un_stage" if avec_stage else "0"} AS est_un_stage,
			       l.filiere, l.niveau, fs.name_of_field, fs.faculte, fl.level, fl.cycle, fac.faculty_name
			FROM `tabTeaching Unit` tu
			INNER JOIN `tabCourse Field of study level item` l ON l.parent = tu.name AND l.parenttype = 'Teaching Unit'
			INNER JOIN `tabField of study` fs ON fs.name = l.filiere
			LEFT JOIN `tabField of study Level` fl ON fl.name = l.niveau
			LEFT JOIN `tabFaculty` fac ON fac.name = fs.faculte
			WHERE tu.academic_year = %(annee)s {condition_semestre}
			""",
			{"annee": self.academic_year, "semestre": self.semestre},
			as_dict=True,
		)
		for l in lignes:
			classe = (l.filiere, str(l.niveau))
			self.classes.setdefault(classe, {
				"filiere": l.filiere, "niveau": str(l.niveau),
				"filiere_libelle": l.name_of_field or l.filiere,
				"niveau_libelle": l.level or str(l.niveau),
				"faculte": l.faculte, "faculte_libelle": l.faculty_name or l.faculte or _("(sans faculté)"),
				"cycle": l.cycle,
				"libelle": f"{l.name_of_field or l.filiere} — {l.level or l.niveau}",
			})
			c = self.cours.setdefault(l.name, {
				"name": l.name, "code": l.course, "intitule": l.intitule_cours or l.course,
				"semestre": l.semestre, "groupe": l.groupe or None, "classes": [],
				"stage": bool(l.get("est_un_stage")),
				"heures": {t: flt(l.get(CHAMP_HEURES[t])) for t in TYPES_COURS},
			})
			if classe not in c["classes"]:
				c["classes"].append(classe)

		noms = list(self.cours)
		if noms:
			for a in frappe.get_all(
				"Course Teacher Item",
				filters={"parent": ["in", noms], "parenttype": "Teaching Unit"},
				fields=["parent", "enseignant", "type_de_cours"],
			):
				if a.enseignant:
					self.affectations.setdefault(a.parent, []).append((a.enseignant, type_seance(a.type_de_cours)))
		ids = sorted({e for lst in self.affectations.values() for e, _t in lst})
		if ids:
			for t in frappe.get_all(
				"Teacher", filters={"name": ["in", ids]},
				fields=["name", "full_name", "first_name", "last_name", "grade", "titre", "status"],
			):
				nom = t.full_name or " ".join(filter(None, [t.grade, t.first_name, t.last_name])) or t.name
				titre = t.titre or TITRE_PAR_GRADE.get(t.grade)
				self.enseignants[t.name] = {
					"name": t.name, "nom": nom, "titre": titre, "grade": t.grade,
					"vacataire": (t.status or "").strip().lower() == "vacataire",
					"statut": t.status or "",
				}

		setting = frappe.get_single("Udshed Setting")
		for ligne in setting.get("configuration_des_paiements_par_grade") or []:
			if ligne.grade and ligne.grade not in self.tarifs:
				self.tarifs[ligne.grade] = flt(ligne.prix_heure)
		self.devise = setting.get("devise") or frappe.db.get_default("currency") or "XAF"
		from udshed.utils.bareme_vacations import Bareme

		self.bareme = Bareme(self.academic_year)
		if frappe.db.has_column("Convention Vacation", "taux_negocie"):
			for c in frappe.get_all("Convention Vacation", filters={"academic_year": self.academic_year, "taux_negocie": 1,
																	"statut": ["!=", "Résiliée"]},
									fields=["teacher", "taux_horaire"]):
				self.taux_negocies[c.teacher] = flt(c.taux_horaire)

		# Groupes : membres d'un même enseignement (cours liés), dans l'année.
		self.groupes = {}
		for nom, c in self.cours.items():
			self.groupes.setdefault(c["groupe"] or nom, []).append(nom)
		self.groupe_de = {nom: (c["groupe"] or nom) for nom, c in self.cours.items()}

		if not noms:
			return
		items = frappe.get_all(
			"Planning Item",
			filters={"academic_year": self.academic_year, "cours": ["in", noms]},
			fields=["name", "cours", "type", "date", "period", "status"],
		)
		periodes = {}
		ids_periodes = sorted({i.period for i in items if i.period})
		if ids_periodes:
			for p in frappe.get_all(
				"Planning Period", filters={"name": ["in", ids_periodes]},
				fields=["name", "heure_de_debut", "heure_de_fin"],
			):
				periodes[p.name] = (_minutes(p.heure_de_debut), _minutes(p.heure_de_fin))
		maintenant = now_datetime()
		for i in items:
			debut_min, fin_min = periodes.get(i.period, (0, 0))
			jour = getdate(i.date) if i.date else None
			fin_dt = datetime.combine(jour, datetime.min.time()) + timedelta(minutes=fin_min) if jour else None
			annulee = (i.status or "") == STATUT_ANNULE
			self.seances.append({
				"name": i.name, "cours": i.cours, "type": type_seance(i.type), "date": jour,
				"minutes": max(0.0, fin_min - debut_min),
				"annulee": annulee,
				"echue": bool(fin_dt and fin_dt <= maintenant and not annulee),
				"faite": (i.status or "") == STATUT_FAIT,
			})

	# -- outils --------------------------------------------------------------
	def classes_du_groupe(self, tu):
		classes = []
		for membre in self.groupes.get(self.groupe_de.get(tu, tu), [tu]):
			for c in self.cours[membre]["classes"]:
				if c not in classes:
					classes.append(c)
		return classes

	def classe_porteuse(self, tu):
		"""Classe (dict) du cours sur lequel une séance est planifiée : elle fixe le barème."""
		c = self.cours.get(tu)
		return self.classes.get(c["classes"][0]) if c and c["classes"] else None

	def tarif_detail(self, teacher, tu=None, type_code=None):
		"""(taux horaire effectif, alerte éventuelle, règle appliquée) ; 0 pour un permanent.

		`tu`, `type_code` : cours porteur et type de la séance (barème de sa filière, coefficient du type)."""
		info = self.enseignants.get(teacher)
		if not info or not info["vacataire"]:
			return 0.0, None, None
		if teacher in self.taux_negocies:
			return self.taux_negocies[teacher], None, _("Taux négocié (convention)")
		taux, regle = self.bareme.taux(info["titre"], type_code, self.classe_porteuse(tu) if tu else None)
		if regle is None:
			return 0.0, info["titre"] or _("(titre non renseigné)"), None
		return taux, None, regle

	def tarif(self, teacher, tu=None, type_code=None):
		"""(taux horaire effectif, alerte éventuelle) d'un enseignant ; 0 pour un permanent."""
		taux, alerte, _regle = self.tarif_detail(teacher, tu, type_code)
		return taux, alerte

	def profs(self, tu, type_code):
		"""Enseignants assurant `type_code` pour cet enseignement : ceux du cours et
		de ses cours liés (la séance commune peut être assurée par l'un d'eux)."""
		vus = []
		for membre in self.groupes.get(self.groupe_de.get(tu, tu), [tu]):
			for e, t in self.affectations.get(membre, []):
				if t == type_code and e not in vus:
					vus.append(e)
		return vus

	def tarif_moyen(self, tu, type_code):
		"""Tarif d'une heure de `type_code` (moyenne des enseignants qui se la partagent)."""
		profs = self.profs(tu, type_code)
		if not profs:
			return 0.0
		return sum(self.tarif(e, tu, type_code)[0] for e in profs) / len(profs)

	def enseignants_du_groupe(self, tu):
		"""Noms des enseignants de l'enseignement (cours et cours liés)."""
		vus = []
		for membre in self.groupes.get(self.groupe_de.get(tu, tu), [tu]):
			for e, _t in self.affectations.get(membre, []):
				if e not in vus:
					vus.append(e)
		return sorted({self.enseignants.get(e, {}).get("nom", e) for e in vus})

	def budget_cours(self, tu, types=None):
		c = self.cours[tu]
		return sum(c["heures"][t] * self.tarif_moyen(tu, t) for t in (types or TYPES_COURS))


# ---------------------------------------------------------------------------
# Calcul
# ---------------------------------------------------------------------------
def calculer(donnees, classes_retenues=None, enseignant=None, type_filtre=None, aujourd_hui=None):
	"""Calcule toutes les statistiques pour un sous-ensemble de classes.

	`classes_retenues` : ensemble de (filière, niveau) à analyser (None = toutes).
	`enseignant` : limite aux cours qu'il assure (directement ou via un cours lié)
	et, en finance, à SA rémunération.
	`type_filtre` : code d'un type horaire à isoler (CM, TD, TP). Les évaluations
	et les types sans heures (TPE, Stage) ne se filtrent pas ici.
	"""
	d = donnees
	retenue = (lambda c: True) if classes_retenues is None else (lambda c: c in classes_retenues)
	# Types pris en compte pour le budget : le filtre s'il vise un type horaire,
	# sinon tous les types horaires.
	types_budget = (type_filtre,) if type_filtre in TYPES_COURS else TYPES_COURS

	cours_retenus = [nom for nom, c in d.cours.items() if any(retenue(cl) for cl in c["classes"])]
	if enseignant:
		cours_retenus = [
			nom for nom in cours_retenus
			if any(e == enseignant for m in d.groupes[d.groupe_de[nom]] for e, _t in d.affectations.get(m, []))
		]
	retenus = set(cours_retenus)

	cache_bornes = {}
	stats = {}
	for nom in cours_retenus:
		c = d.cours[nom]
		types_cibles = [type_filtre] if type_filtre in TYPES_COURS else ([] if type_filtre else list(TYPES_COURS))
		attendu = avancement_attendu(bornes_semestre(d.academic_year, c["semestre"], cache_bornes), aujourd_hui)
		stats[nom] = {
			"name": nom, "code": c["code"], "intitule": c["intitule"], "semestre": c["semestre"],
			"classes": [d.classes[cl]["libelle"] for cl in c["classes"]],
			"classes_cles": [cl for cl in c["classes"] if retenue(cl)],
			"lie": len(d.groupes[d.groupe_de[nom]]) > 1,
			"tronc_commun": len(c["classes"]) > 1,
			"stage": c["stage"],
			"enseignants": d.enseignants_du_groupe(nom),
			"cible": sum(c["heures"][t] for t in types_cibles),
			"planifie": 0.0, "echu": 0.0, "pointe": 0.0,
			"seances": 0, "annulees": 0, "evaluations": 0,
			"types": {t: 0 for t in LIBELLES_TYPES},
			"attendu": attendu,
			"budget": 0.0, "engage": 0.0, "realise": 0.0,
			"sans_duree": 0,
		}

	# Séances : chaque séance compte pour tous les cours retenus de son groupe.
	semaines = {}
	alertes_tarifs = {}
	# Finance et évolution : la finance est additive par CLASSE RETENUE, les
	# heures comptent une séance physique une seule fois (comme les agrégats).
	parts_classes = {}   # classe -> {"budget", "engage", "realise"}

	def part(classe, champ, montant):
		if retenue(classe):
			parts_classes.setdefault(classe, {"budget": 0.0, "engage": 0.0, "realise": 0.0})[champ] += montant

	for s in d.seances:
		if s["cours"] not in d.cours:
			continue
		if type_filtre and s["type"] != type_filtre:
			continue
		concernes = [m for m in d.groupes[d.groupe_de[s["cours"]]] if m in retenus]
		if not concernes:
			continue
		heures = s["minutes"] / 60.0
		est_cours = s["type"] in TYPES_COURS
		for m in concernes:
			st = stats[m]
			if s["annulee"]:
				st["annulees"] += 1
				continue
			st["seances"] += 1
			st["types"][s["type"]] += 1
			if not est_cours:
				if s["type"] in TYPES_EVALUATION:
					st["evaluations"] += 1
				continue
			# Une séance « de cours » sans période (donc sans durée) ne peut pas
			# alimenter les heures : on la signale sans fausser les indicateurs.
			if s["minutes"] <= 0:
				st["sans_duree"] += 1
				continue
			st["planifie"] += heures
			if s["echue"]:
				st["echu"] += heures
			if s["faite"]:
				st["pointe"] += heures
		if s["annulee"] or not est_cours or s["minutes"] <= 0:
			continue

		# Coût de la séance, calculé une fois, réparti aux classes SERVIES du
		# périmètre (pas à toutes les classes du groupe) : les montants restent
		# cohérents avec ce que l'on affiche.
		if enseignant:
			profs = d.profs(s["cours"], s["type"])
			cout = heures * d.tarif(enseignant, s["cours"], s["type"])[0] / len(profs) if enseignant in profs else 0.0
		else:
			cout = heures * d.tarif_moyen(s["cours"], s["type"])
		classes = d.classes_du_groupe(s["cours"])
		classes_p = [cl for cl in classes if retenue(cl)]
		part_retenue = sum(cout / len(classes) for _ in classes_p)
		for cl in classes_p:
			part(cl, "engage", cout / len(classes))
			if s["echue"]:
				part(cl, "realise", cout / len(classes))
		for m in concernes:
			# Part du cours = ses classes retenues / classes servies (les classes
			# d'un groupe sont disjointes : une classe ne suit qu'un cours du groupe).
			partage = len(stats[m]["classes_cles"]) / len(classes)
			stats[m]["engage"] += cout * partage
			if s["echue"]:
				stats[m]["realise"] += cout * partage

		if s["date"]:
			lundi = s["date"] - timedelta(days=s["date"].weekday())
			sem = semaines.setdefault(lundi, {"planifie": 0.0, "echu": 0.0, "engage": 0.0, "realise": 0.0})
			# Heures : une séance physique compte une fois (cohérent avec l'agrégat).
			sem["planifie"] += heures
			sem["engage"] += part_retenue
			if s["echue"]:
				sem["echu"] += heures
				sem["realise"] += part_retenue

	# Budgets : un par enseignement (groupe), réparti entre ses classes.
	vus = set()
	for nom in cours_retenus:
		g = d.groupe_de[nom]
		if g in vus:
			continue
		vus.add(g)
		membres = d.groupes[g]
		if enseignant:
			def budget_membre(m):
				total = 0.0
				for t in types_budget:
					profs = d.profs(m, t)
					if enseignant in profs:
						total += d.cours[m]["heures"][t] * d.tarif(enseignant, m, t)[0] / len(profs)
				return total
		else:
			budget_membre = lambda m: d.budget_cours(m, types_budget)  # noqa: E731
		budget = max((budget_membre(m) for m in membres), default=0.0)
		classes = d.classes_du_groupe(nom)
		for cl in classes:
			part(cl, "budget", budget / len(classes))
		for m in membres:
			if m in stats:
				stats[m]["budget"] += budget * len(stats[m]["classes_cles"]) / len(classes)

	# Alertes de tarification (enseignants des cours retenus, sur les types visés).
	for nom in cours_retenus:
		for e, t in d.affectations.get(nom, []):
			if t not in types_budget:
				continue
			_tarif, manquant = d.tarif(e, nom, t)
			if manquant:
				alertes_tarifs.setdefault(manquant, set()).add(d.enseignants.get(e, {}).get("nom", e))

	# Statuts des cours.
	for st in stats.values():
		cible, planifie, echu = st["cible"], st["planifie"], st["echu"]
		if cible <= 0:
			st["statut"] = "sans_volume"
		elif planifie <= 0:
			st["statut"] = "non_planifie"
		elif echu > cible + 1e-6:
			st["statut"] = "depassement"
		elif echu >= cible - 1e-6:
			st["statut"] = "termine"
		else:
			st["statut"] = "en_cours"
		st["completion"] = _pct(echu, cible)
		st["couverture"] = _pct(planifie, cible)
		st["planning_incomplet"] = cible > 0 and planifie + 1e-6 < cible
		st["surplanifie"] = cible > 0 and planifie > cible + 1e-6
		st["en_retard"] = bool(
			cible > 0 and st["attendu"] is not None and st["statut"] in ("non_planifie", "en_cours")
			and echu / cible < st["attendu"] - SEUIL_RETARD
		)
		st["attendu_pct"] = round(100 * st["attendu"], 1) if st["attendu"] is not None else None

	return {
		"stats": stats,
		"parts_classes": parts_classes,
		"semaines": semaines,
		"alertes_tarifs": {k: sorted(v) for k, v in alertes_tarifs.items()},
	}


# ---------------------------------------------------------------------------
# Agrégation
# ---------------------------------------------------------------------------
def agreger(donnees, resultat, cours_noms, classes=None):
	"""Totaux d'un ensemble de cours (heures) et de classes (finance).

	Les heures/séances sont dédupliquées par groupe de cours liés : un même
	enseignement dispensé à plusieurs classes n'est compté qu'une seule fois.
	La finance reste additive par classe (répartition calculée en amont).
	"""
	stats = resultat["stats"]
	lignes = [stats[n] for n in cours_noms if n in stats]
	# Déduplication par enseignement (groupe) pour les indicateurs horaires.
	representants = {}
	for nom in cours_noms:
		if nom not in stats:
			continue
		representants.setdefault(donnees.groupe_de.get(nom, nom), nom)
	lignes_h = [stats[n] for n in representants.values()]
	cible = sum(s["cible"] for s in lignes_h)
	planifie = sum(s["planifie"] for s in lignes_h)
	echu = sum(s["echu"] for s in lignes_h)
	pointe = sum(s["pointe"] for s in lignes_h)
	attendu_pondere = sum((s["attendu"] or 0) * s["cible"] for s in lignes_h if s["attendu"] is not None)
	statuts = {k: 0 for k in ("non_planifie", "en_cours", "termine", "depassement", "sans_volume")}
	# Statuts comptés par cours (comme le tableau), les heures/séances par groupe.
	for s in lignes:
		statuts[s["statut"]] += 1
	parts = resultat["parts_classes"]
	cles = classes if classes is not None else list(parts)
	budget = sum(parts.get(c, {}).get("budget", 0.0) for c in cles)
	engage = sum(parts.get(c, {}).get("engage", 0.0) for c in cles)
	realise = sum(parts.get(c, {}).get("realise", 0.0) for c in cles)
	return {
		"cours": len(lignes),
		"cible": round(cible, 2), "planifie": round(planifie, 2), "echu": round(echu, 2), "pointe": round(pointe, 2),
		"completion": _pct(echu, cible), "couverture": _pct(planifie, cible), "taux_pointage": _pct(pointe, echu),
		"attendu": round(100 * attendu_pondere / cible, 1) if cible else None,
		"seances": sum(s["seances"] for s in lignes_h),
		"annulees": sum(s["annulees"] for s in lignes_h),
		"evaluations": sum(s["evaluations"] for s in lignes_h),
		"sans_duree": sum(s["sans_duree"] for s in lignes_h),
		"statuts": statuts,
		"en_retard": sum(1 for s in lignes if s["en_retard"]),
		"planning_incomplet": sum(1 for s in lignes if s["planning_incomplet"]),
		"surplanifie": sum(1 for s in lignes if s["surplanifie"]),
		"budget": round(budget, 2), "engage": round(engage, 2), "realise": round(realise, 2),
		"taux_engage": _pct(engage, budget), "taux_realise": _pct(realise, budget),
	}
