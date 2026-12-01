import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from udshed.grade_calculation import (
	CC,
	CCTP,
	EXAM,
	EXAMTP,
	TP,
	calculer_note_ue,
	combinaison_detectee,
	composantes_requises,
	determiner_statut_ue,
	formule_matiere,
	get_student_cycle,
	methode_cc,
	moyenne_cc,
)

NOTE_MAX = 20
TYPE_NORMALE = "Examen de session normal"
TYPE_RATTRAPAGE = "Examen de rattrapage"

# Composantes saisies hors CC : (libellé de formule, champ, drapeau de saisie)
COMPOSANTES_SIMPLES = [
	(CCTP, "note_cctp", "cctp_saisi"),
	(EXAMTP, "note_examtp", "examtp_saisi"),
	(TP, "note_tp", "tp_saisi"),
	("Rapport", "note_rapport", "rapport_saisi"),
	("Competence", "note_competence", "competence_saisi"),
]
# Champs pouvant être marqués absents (ABS = 0).
CHAMPS_ABSENCE = {"note_examen", "note_examen_rattrapage", "note_cctp", "note_examtp", "note_tp", "note_rapport",
				  "note_competence"}
# Composantes reprises de la session normale sur la note de rattrapage.
CHAMPS_REPRIS = [("note_examen", "examen_saisi"), ("note_cctp", "cctp_saisi"), ("note_examtp", "examtp_saisi"),
				 ("note_tp", "tp_saisi"), ("note_rapport", "rapport_saisi"), ("note_competence", "competence_saisi")]


class SessionExamenNote(Document):
	"""Note d'un étudiant dans une matière pour une session.

	Règles :
	- la formule est celle de la MATIÈRE (cycle de l'étudiant + type de matière), jamais devinée ;
	- tant qu'une évaluation prévue n'est ni saisie ni marquée ABS, la note est « en attente »
	  (note_complete = 0) : pas de note finale, pas de grade, elle ne compte pas dans l'unité ;
	- une note de rattrapage reprend, à chaque calcul, les composantes de la note de la session normale
	  (CC, TP, CCTP, EXAMTP, rapport, compétence, examen) ; l'examen retenu est le meilleur des deux.
	"""

	# ------------------------------------------------------------------ #
	#  Formule
	# ------------------------------------------------------------------ #
	def formule(self):
		if not self.student:
			return None
		if not hasattr(self, "_formule_cache"):
			self._formule_cache = formule_matiere(get_student_cycle(self.student), self.type_ue)
		return self._formule_cache

	# Compatibilité (anciens appels)
	def _formule_note(self):
		return self.formule()

	def formule_manquante(self):
		return self.formule() is None

	def type_session(self):
		if not hasattr(self, "_type_session"):
			self._type_session = (frappe.db.get_value("Session Examen", self.session_examen, "type_dexamen")
								  if self.session_examen else None)
		return self._type_session

	def est_rattrapage(self):
		return self.type_session() == TYPE_RATTRAPAGE

	# ------------------------------------------------------------------ #
	#  Absences (ABS)
	# ------------------------------------------------------------------ #
	def absences_set(self):
		try:
			return set(json.loads(self.absences or "[]"))
		except (TypeError, ValueError):
			return set()

	def marquer_absent(self, champ, absent=True):
		abs_ = self.absences_set()
		if absent:
			abs_.add(champ)
		else:
			abs_.discard(champ)
		self.absences = json.dumps(sorted(abs_)) if abs_ else None

	def est_absent(self, champ):
		return champ in self.absences_set()

	# ------------------------------------------------------------------ #
	#  Cycle de vie
	# ------------------------------------------------------------------ #
	def validate(self):
		# Année close : la note ne change plus que par une correction approuvée.
		from udshed.utils.correction_note import verifier_modification

		verifier_modification(self)
		self.remplir_filiere_niveau()
		if self.teaching_unit:
			self.type_ue = frappe.db.get_value("Teaching Unit", self.teaching_unit, "type_ue") or self.type_ue or "Sans TP"
		if self.est_rattrapage():
			self.synchroniser_depuis_normale()
		self.deriver_drapeaux_saisie()
		self.valider_saisie()
		self.calculer_note_cc_moyenne()
		self.calculer_note_examen_active()
		self.calculer_note_finale()
		self.determiner_grade()

	def on_update(self):
		"""Résultat de l'unité recalculé ; note de rattrapage resynchronisée ; étudiant prévenu à la publication."""
		if self.flags.in_import:
			return
		if getattr(frappe.flags, "in_migrate", False) or getattr(frappe.flags, "in_install", False):
			return

		self.declencher_calcul_ue()
		if self.type_session() == TYPE_NORMALE:
			self.resynchroniser_rattrapages()

		avant = self.get_doc_before_save()
		if not avant or avant.statut == "Publié" or self.statut != "Publié":
			return

		try:
			from udshed.api.note_notification import notifier_publication_note

			notifier_publication_note(self.session_examen, self.student, self.teaching_unit, differe=True)
		except Exception:
			frappe.log_error(
				frappe.get_traceback(),
				"udshed: planification notification publication note {}".format(self.name),
			)

	def declencher_calcul_ue(self):
		"""Calcule le résultat de l'unité dès l'enregistrement (une erreur n'empêche jamais la saisie)."""
		from udshed.api.resultat_ue import recalculer_ue_depuis_note

		try:
			recalculer_ue_depuis_note(
				teaching_unit=self.teaching_unit,
				student=self.student,
				session_examen=self.session_examen,
				filiere=self.filiere,
				niveau=self.niveau,
			)
		except Exception:
			frappe.log_error(
				frappe.get_traceback(),
				"udshed: calcul Resultat UE depuis la note {}".format(self.name),
			)

	# ------------------------------------------------------------------ #
	#  Rattrapage : la session normale est la source des autres composantes
	# ------------------------------------------------------------------ #
	def _contexte_session(self):
		return frappe.db.get_value("Session Examen", self.session_examen, ["academic_year", "semestre"], as_dict=True)

	def note_normale(self):
		"""Note de la session normale correspondante (même année, semestre, étudiant, matière)."""
		ctx = self._contexte_session()
		if not ctx:
			return None
		nom = frappe.db.sql(
			"""select n.name from `tabSession Examen Note` n
			join `tabSession Examen` s on s.name = n.session_examen
			where s.type_dexamen = %s and s.academic_year = %s and ifnull(s.semestre, '') = ifnull(%s, '')
			and n.student = %s and n.teaching_unit = %s and n.name != %s
			order by n.note_complete desc, n.modified desc limit 1""",
			(TYPE_NORMALE, ctx.academic_year, ctx.semestre, self.student, self.teaching_unit, self.name or ""),
		)
		return frappe.get_doc("Session Examen Note", nom[0][0]) if nom else None

	def synchroniser_depuis_normale(self):
		normale = self.note_normale()
		if not normale:
			return
		self.set("notes_cc", [])
		for cc in normale.notes_cc:
			self.append("notes_cc", {"cc_label": cc.cc_label, "cc_weight": cc.cc_weight, "note_cc": cc.note_cc,
									 "absent": cc.absent})
		absences_normale = normale.absences_set()
		for champ, drapeau in CHAMPS_REPRIS:
			self.set(champ, normale.get(champ))
			self.set(drapeau, normale.get(drapeau))
			self.marquer_absent(champ, champ in absences_normale)

	def resynchroniser_rattrapages(self):
		"""Une correction de la note normale se répercute sur la note de rattrapage."""
		ctx = self._contexte_session()
		if not ctx:
			return
		noms = frappe.db.sql_list(
			"""select n.name from `tabSession Examen Note` n join `tabSession Examen` s on s.name = n.session_examen
			where s.type_dexamen = %s and s.academic_year = %s and ifnull(s.semestre, '') = ifnull(%s, '')
			and n.student = %s and n.teaching_unit = %s""",
			(TYPE_RATTRAPAGE, ctx.academic_year, ctx.semestre, self.student, self.teaching_unit),
		)
		ancien = frappe.flags.correction_note_autorisee
		frappe.flags.correction_note_autorisee = True
		try:
			for nom in noms:
				frappe.get_doc("Session Examen Note", nom).save(ignore_permissions=True)
		finally:
			frappe.flags.correction_note_autorisee = ancien

	# ------------------------------------------------------------------ #
	#  Identification
	# ------------------------------------------------------------------ #
	def remplir_filiere_niveau(self):
		"""Complète filière et niveau depuis la Teaching Unit si absents."""
		if not self.teaching_unit:
			return
		if not self.filiere or not self.niveau:
			levels = frappe.get_all(
				"Course Field of study level item",
				filters={"parent": self.teaching_unit},
				fields=["filiere", "niveau"],
				limit_page_length=1,
			)
			if levels:
				if not self.filiere:
					self.filiere = levels[0].filiere
				if not self.niveau:
					self.niveau = levels[0].niveau

	def deriver_drapeaux_saisie(self):
		"""Drapeaux *saisi cohérents avec les valeurs (une valeur > 0 ou un ABS vaut saisie)."""
		self.cc_saisi = 1 if self.notes_cc else 0
		absences = self.absences_set()
		for champ, drapeau in [("note_examen", "examen_saisi"), ("note_examen_rattrapage", "rattrapage_saisi")] + [
			(c, d) for _l, c, d in COMPOSANTES_SIMPLES
		]:
			if champ in absences:
				self.set(champ, 0)
				self.set(drapeau, 1)
			elif self.get(champ):
				self.set(drapeau, 1)

	# ------------------------------------------------------------------ #
	#  Validation de la saisie
	# ------------------------------------------------------------------ #
	def valider_saisie(self):
		champs = [
			("note_cc_moyenne", "CC"),
			("note_examen", "Examen"),
			("note_examen_rattrapage", "Rattrapage"),
			("note_examen_active", "Examen retenue"),
			("note_tp", "TP"),
			("note_cctp", "CCTP"),
			("note_examtp", "EXAMTP"),
			("note_rapport", "Rapport"),
			("note_competence", "Compétence"),
		]
		for champ, libelle in champs:
			valeur = self.get(champ)
			if valeur is not None:
				if valeur < 0:
					frappe.throw(_("La note <b>{0}</b> ({1}) ne peut pas être négative.").format(valeur, libelle))
				if valeur > NOTE_MAX:
					frappe.throw(
						_("La note <b>{0}</b> ({1}) dépasse le maximum autorisé ({2}/20).").format(
							valeur, libelle, NOTE_MAX
						)
					)

		for row in self.notes_cc:
			if row.absent:
				row.note_cc = 0
			if row.note_cc is not None:
				if row.note_cc < 0:
					frappe.throw(_("La note CC <b>{0}</b> ne peut pas être négative.").format(row.note_cc))
				if row.note_cc > NOTE_MAX:
					frappe.throw(
						_("La note CC <b>{0}</b> ({1}) dépasse le maximum autorisé ({2}/20).").format(
							row.note_cc, row.cc_label or "CC", NOTE_MAX
						)
					)

	# ------------------------------------------------------------------ #
	#  Moyenne CC (méthode des Paramètres, sauf si la formule en fixe une)
	# ------------------------------------------------------------------ #
	def calculer_note_cc_moyenne(self):
		from udshed.utils import colonnes_cc

		self._cc_complet = False
		if not self.notes_cc:
			self.note_cc_moyenne = None
			self.cc_saisi = 0
			return

		reglees = colonnes_cc.colonnes(self.teaching_unit)
		coefs = {c.libelle: c.coefficient for c in reglees}
		valeurs = [
			(0 if row.absent else flt(row.note_cc), coefs.get(row.cc_label, row.cc_weight if row.cc_weight is not None else 1))
			for row in self.notes_cc
		]
		methode, n = methode_cc(self.formule())
		moyenne = moyenne_cc(valeurs, methode, n)
		self.note_cc_moyenne = round(moyenne, 2) if moyenne is not None else None
		self.cc_saisi = 1
		self._cc_complet = self.cc_complet(reglees)

	def cc_complet(self, reglees=None):
		"""Chaque colonne CC réglée de la matière a une note (ou ABS) ; sans réglage, au moins un CC."""
		from udshed.utils import colonnes_cc

		if not self.notes_cc:
			return False
		if reglees is None:
			reglees = colonnes_cc.colonnes(self.teaching_unit)
		saisis = {row.cc_label for row in self.notes_cc}
		return all(c.libelle in saisis for c in reglees) if reglees else True

	# ------------------------------------------------------------------ #
	#  Note d'examen retenue
	# ------------------------------------------------------------------ #
	def calculer_note_examen_active(self):
		"""Note retenue = max(note examen, note rattrapage). Les deux notes sont conservées."""
		examen = flt(self.note_examen) if self.examen_saisi else None
		rattrapage = flt(self.note_examen_rattrapage) if self.rattrapage_saisi else None

		if rattrapage is not None:
			self.note_examen_active = round(max(examen or 0, rattrapage), 2)
		elif examen is not None:
			self.note_examen_active = round(examen, 2)
		else:
			self.note_examen_active = None

	# ------------------------------------------------------------------ #
	#  Note finale (formule de la matière, note complète uniquement)
	# ------------------------------------------------------------------ #
	def _note_composante(self, composante):
		if composante == CC:
			if not hasattr(self, "_cc_complet"):
				self._cc_complet = self.cc_complet()
			return self.note_cc_moyenne if self.cc_saisi and self._cc_complet else None
		if composante == EXAM:
			if self.est_rattrapage():
				# Au rattrapage, la note de rattrapage doit être saisie (ou ABS).
				return self.note_examen_active if self.rattrapage_saisi else None
			return self.note_examen_active if self.examen_saisi else None
		for label, champ, drapeau in COMPOSANTES_SIMPLES:
			if composante == label:
				return flt(self.get(champ)) if self.get(drapeau) else None
		return None

	def _ctx_composantes(self):
		return {c: self._note_composante(c) for c in (CC, CCTP, EXAM, EXAMTP, TP, "Rapport", "Competence")}

	def composantes_manquantes(self):
		"""Évaluations prévues par la formule de la matière et non encore saisies."""
		formula = self.formule()
		if not formula:
			return []
		ctx = self._ctx_composantes()
		return [c for c in composantes_requises(formula) if ctx.get(c) is None]

	def calculer_note_finale(self):
		formula = self.formule()
		self.note_complete = 0
		self.note_finale = None
		self.note_pct = 0
		if not formula or self.composantes_manquantes():
			return
		note_finale, note_pct = calculer_note_ue(self._ctx_composantes(), formula)
		if note_finale is None:
			return
		self.note_finale = note_finale
		self.note_pct = note_pct
		self.note_complete = 1

	# ------------------------------------------------------------------ #
	#  Compatibilité : composantes renseignées / combinaison détectée
	# ------------------------------------------------------------------ #
	def composantes_remplies(self):
		ctx = self._ctx_composantes()
		return [c for c, v in ctx.items() if v is not None]

	def combinaison_detectee(self):
		return combinaison_detectee(self.composantes_remplies())

	# ------------------------------------------------------------------ #
	#  Grade / point / mention
	# ------------------------------------------------------------------ #
	def determiner_grade(self):
		"""Grade, point, mention et capitalisation d'une note complète (0/20 compris)."""
		if not self.note_complete or self.note_finale is None:
			self.grade = None
			self.point = None
			self.mention = None
			self.type_resultat = None
			self.capitalise = 0
			return

		statut = determiner_statut_ue(self.note_finale, get_student_cycle(self.student))
		if statut["grade"] is None:
			frappe.throw(
				_("Aucun grade trouvé pour la note <b>{0}%</b>. Vérifiez la grille des grades dans Udshed Setting.").format(
					self.note_pct
				)
			)

		self.grade = statut["grade"]
		self.point = statut["point"]
		self.mention = statut["mention"]
		self.type_resultat = statut["type_resultat"]
		self.capitalise = 1 if statut["capitalise"] else 0
