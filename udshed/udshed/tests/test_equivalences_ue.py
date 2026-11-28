# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Équivalences entre UE d'une année à l'autre et report des dettes à la réinscription.

2025-2026 (L1) : U1 = M1 + M2 (3 cr chacune). L'étudiant n'a pas validé U1.
2026-2027 : la grille change ; U1 est remplacée par une UE dont les matières sont différentes.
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


class TestEquivalencesUE(IntegrationTestCase):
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
		self.y1 = make_academic_year("2025", "2026")
		self.y2 = make_academic_year("2026", "2027")
		self.fos = make_field_of_study(make_faculty(), None, make_teacher())
		self.l1 = make_level(self.fos, "Licence 1", 1)
		make_level(self.fos, "Licence 2", 2)
		self.u1 = make_teaching_unit_value(self.y1)
		self.m1 = make_teaching_unit(make_course(), self.y1, self.fos, self.l1, credits=3, unite_de_valeur=self.u1)
		self.m2 = make_teaching_unit(make_course(), self.y1, self.fos, self.l1, credits=3, unite_de_valeur=self.u1)
		# Nouvelle grille : UE de remplacement, autre code, autres matières.
		self.u1n = make_teaching_unit_value(self.y2)
		self.m6 = make_teaching_unit(make_course(), self.y2, self.fos, self.l1, credits=2, unite_de_valeur=self.u1n)
		self.m7 = make_teaching_unit(make_course(), self.y2, self.fos, self.l1, credits=4, unite_de_valeur=self.u1n)
		self.etudiant = make_student(self.fos, self.l1).name
		self.notes = {}
		self._notes = patch.object(resultat_ue, "_meilleure_note",
								   side_effect=lambda student, tu, *a, **k: self.notes.get(tu))
		self._notes.start()
		self.noter(m1=6, m2=7)  # U1 non validée en 2025-2026

	def tearDown(self):
		self._notes.stop()
		deliberation.vider_cache()
		frappe.db.rollback()
		self._commits.__exit__(None, None, None)

	def noter(self, **notes_20):
		for nom, note in notes_20.items():
			self.notes[getattr(self, nom).name] = {"note_pct": note * 5, "note_finale": note, "est_rattrapage": False}

	def reportees(self):
		sans = []
		lignes = reregistration._dettes_reportees(self.etudiant, self.fos.name, "Licence 1", self.l1.name,
												  self.y1.name, self.y2.name, sans)
		return lignes, sans

	def declarer(self, ancienne, nouvelle, filiere=None):
		return frappe.get_doc({"doctype": "Equivalence UE", "filiere": filiere or self.fos.name, "type_equivalence": "UE",
							   "ancienne_ue": ancienne.name, "nouvelle_ue": nouvelle.name}).insert(ignore_permissions=True)

	def test_sans_correspondance_la_dette_reste_sur_l_ancienne_grille(self):
		lignes, sans = self.reportees()
		self.assertEqual({l["teaching_unit"] for l in lignes}, {self.m1.name, self.m2.name})
		self.assertEqual(len(sans), 2)

	def test_ue_remplacee_l_etudiant_refait_toute_la_nouvelle_ue(self):
		self.declarer(self.u1, self.u1n)
		lignes, sans = self.reportees()
		self.assertEqual(sans, [])
		self.assertEqual({l["teaching_unit"] for l in lignes}, {self.m6.name, self.m7.name})
		self.assertTrue(all(l["unite"] == self.u1n.name for l in lignes))
		self.assertIn("reprise par l'UE", lignes[0]["motif"])

	def test_meme_code_reprise_automatique(self):
		meme = make_teaching_unit_value(self.y2, code=self.u1.code)
		m8 = make_teaching_unit(make_course(), self.y2, self.fos, self.l1, credits=6, unite_de_valeur=meme)
		self.assertEqual(acquis.ue_equivalente(self.u1.name, self.y2.name, self.fos.name, "Licence 1"), meme.name)
		lignes, _sans = self.reportees()
		self.assertEqual([l["teaching_unit"] for l in lignes], [m8.name])

	def test_remplacements_successifs(self):
		y3 = make_academic_year("2027", "2028")
		u1nn = make_teaching_unit_value(y3)
		make_teaching_unit(make_course(), y3, self.fos, self.l1, credits=6, unite_de_valeur=u1nn)
		self.declarer(self.u1, self.u1n)
		self.declarer(self.u1n, u1nn)
		self.assertEqual(acquis.ue_equivalente(self.u1.name, y3.name, self.fos.name, "Licence 1"), u1nn.name)

	def test_valider_la_nouvelle_ue_solde_l_ancienne(self):
		self.declarer(self.u1, self.u1n)
		avant = acquis.bilan_niveau(self.etudiant, self.fos.name, self.l1.name, self.y1.name)
		self.assertEqual(avant["valides"], 0)
		self.noter(m6=12, m7=13)
		resultat_ue.calculer_resultat_ue(self.etudiant, self.u1n.name, self.y2.name, "Semestre 1",
										 self.fos.name, self.l1.name)
		apres = acquis.bilan_niveau(self.etudiant, self.fos.name, self.l1.name, self.y1.name)
		self.assertEqual((apres["valides"], apres["dettes"]), (6, []))
		self.assertEqual(apres["unites"][0]["source"], "equivalence")

	def test_controles(self):
		with self.assertRaises(frappe.ValidationError):
			self.declarer(self.u1n, self.u1)  # la nouvelle grille doit être postérieure
		self.declarer(self.u1, self.u1n)
		with self.assertRaises(frappe.ValidationError):
			self.declarer(self.u1, self.u1n)  # une seule UE de remplacement par année
		autre = make_field_of_study(make_faculty(), None, make_teacher())
		with self.assertRaises(frappe.ValidationError):
			self.declarer(self.u1, self.u1n, filiere=autre.name)  # UE hors de la filière
