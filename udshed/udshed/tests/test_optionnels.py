# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""UE et matières optionnelles de la grille.

L1 2025-2026 : U1 = M1 (3 cr) + M2 (3 cr, optionnelle) ; U2 (UE optionnelle) = M4 (4 cr) ; M3 (4 cr) hors UE.
Les notes sont injectées (remplacement de `_meilleure_note`).
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.api import reregistration, resultat_ue
from udshed.udshed._fixture_factory import (
	make_academic_year,
	make_course,
	make_faculty,
	make_field_of_study,
	make_level,
	make_student,
	make_teacher,
	make_teaching_unit,
	make_teaching_unit_value,
	suppress_commits,
)
from udshed.utils import acquis, deliberation


class TestOptionnels(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls._sans_limite = patch("frappe.core.doctype.user.user.throttle_user_creation")
		cls._sans_limite.start()

	@classmethod
	def tearDownClass(cls):
		cls._sans_limite.stop()
		super().tearDownClass()

	def setUp(self):
		self._commits = suppress_commits()
		self._commits.__enter__()
		self.y = make_academic_year("2025", "2026")
		self.fos = make_field_of_study(make_faculty(), None, make_teacher())
		self.l1 = make_level(self.fos, "Licence 1", 1)
		make_level(self.fos, "Licence 2", 2)
		self.u1 = make_teaching_unit_value(self.y)
		self.u2 = make_teaching_unit_value(self.y)
		frappe.db.set_value("Teaching Unit Value", self.u2.name, "optionnelle", 1)
		self.m1 = make_teaching_unit(make_course(), self.y, self.fos, self.l1, credits=3, unite_de_valeur=self.u1)
		self.m2 = make_teaching_unit(make_course(), self.y, self.fos, self.l1, credits=3, unite_de_valeur=self.u1)
		frappe.db.set_value("Teaching Unit", self.m2.name, "optionnelle", 1)
		self.m4 = make_teaching_unit(make_course(), self.y, self.fos, self.l1, credits=4, unite_de_valeur=self.u2)
		self.etudiant = make_student(self.fos, self.l1).name
		self.notes = {}
		self._notes = patch.object(resultat_ue, "_meilleure_note",
								   side_effect=lambda student, tu, *a, **k: self.notes.get(tu))
		self._notes.start()

	def tearDown(self):
		self._notes.stop()
		deliberation.vider_cache()
		frappe.db.rollback()
		self._commits.__exit__(None, None, None)

	def noter(self, **notes_20):
		for nom, note in notes_20.items():
			self.notes[getattr(self, nom).name] = {"note_pct": note * 5, "note_finale": note, "est_rattrapage": False}

	def u1_resultat(self):
		return resultat_ue.calculer_ue_etudiant(self.etudiant, self.u1.name, self.y.name, "Semestre 1",
												self.fos.name, self.l1.name)

	# ------------------------------------------------------------------ matière optionnelle
	def test_matiere_optionnelle_sans_note_ne_bloque_pas(self):
		self.noter(m1=12)
		r = self.u1_resultat()
		self.assertEqual((r["statut"], r["note_ue_20"]), ("Validé", 12))

	def test_matiere_optionnelle_basse_ignoree(self):
		self.noter(m1=11, m2=4)  # la prendre ferait tomber l'UE à 7,5
		r = self.u1_resultat()
		self.assertEqual((r["statut"], r["note_ue_20"]), ("Validé", 11))

	def test_matiere_optionnelle_haute_retenue(self):
		self.noter(m1=8, m2=14)  # la retenir fait passer l'UE à 11
		r = self.u1_resultat()
		self.assertEqual((r["statut"], r["note_ue_20"]), ("Validé", 11))
		self.assertIn("optionnelle", r["commentaire"])

	# ------------------------------------------------------------------ UE optionnelle
	def test_ue_optionnelle_non_validee_ni_exigee_ni_dette(self):
		self.noter(m1=12, m4=3)
		b = acquis.bilan_niveau(self.etudiant, self.fos.name, self.l1.name, self.y.name)
		self.assertEqual((b["valides"], b["total"]), (6, 6))  # U2 hors du total exigé
		self.assertNotIn(self.m4.name, [d["teaching_unit"] for d in b["dettes"]])
		decision = reregistration._admission_decision(self.etudiant, self.fos.name, "Licence 1", "Licence 2", self.y.name)
		self.assertEqual((decision["credits_validated"], decision["total_credits"]), (6, 6))

	def test_ue_optionnelle_validee_credits_acquis(self):
		self.noter(m1=12, m4=13)
		b = acquis.bilan_niveau(self.etudiant, self.fos.name, self.l1.name, self.y.name)
		self.assertEqual((b["valides"], b["total"]), (10, 10))
