# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Saisie groupée : une matière enseignée à plusieurs classes, chaque note dans la matière de la classe de l'étudiant.

- Tronc commun : une matière `tc` rattachée aux classes A et B (enseignant P).
- Matières liées : `la` (classe A, enseignant P) et `lb` (classe B, autre intitulé), même groupe de cours liés.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.api import saisie_groupee
from udshed.udshed._fixture_factory import (
	make_academic_reregistration,
	make_academic_year,
	make_calendar_planing,
	make_course,
	make_faculty,
	make_field_of_study,
	make_level,
	make_student,
	make_teacher,
	make_teaching_unit,
	make_user_with_role,
	seed_formule,
	seed_grille_grades,
)
from udshed.utils import liaisons


class TestSaisieGroupee(IntegrationTestCase):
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
		frappe.set_user("Administrator")
		seed_grille_grades()
		seed_formule("Licence", ["Controle Continu(CC)", "Examen"], [40, 60])
		frappe.db.set_single_value("Udshed Setting", "exiger_programmation", 0)
		make_calendar_planing()
		self.annee = make_academic_year("2026", "2027")
		faculte = make_faculty()
		self.a, self.b = make_field_of_study(faculte), make_field_of_study(faculte)
		self.na, self.nb = make_level(self.a, "Licence 1", 1), make_level(self.b, "Licence 1", 1)
		self.prof = make_teacher()
		self.tc = make_teaching_unit(make_course(), self.annee, self.a, self.na)
		self.tc.append("course_levels", {"filiere": self.b.name, "niveau": self.nb.name, "course_poid": 4})
		self.tc.append("table_enseignant", {"enseignant": self.prof.name, "type_de_cours": "Cours Magistral (CM)"})
		self.tc.save(ignore_permissions=True)
		self.la = make_teaching_unit(make_course(), self.annee, self.a, self.na)
		self.la.append("table_enseignant", {"enseignant": self.prof.name, "type_de_cours": "Cours Magistral (CM)"})
		self.la.save(ignore_permissions=True)
		self.lb = make_teaching_unit(make_course(), self.annee, self.b, self.nb)
		liaisons.lier_cours([self.la.name, self.lb.name])
		self.ea = make_student(self.a, self.na)
		self.eb = make_student(self.b, self.nb)
		make_academic_reregistration(self.a, "Licence 1", self.annee, [self.tc, self.la], student=self.ea)
		make_academic_reregistration(self.b, "Licence 1", self.annee, [self.tc, self.lb], student=self.eb)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def en_prof(self):
		frappe.set_user(frappe.db.get_value("Teacher", self.prof.name, "user"))

	def blocs(self, matiere, notes):
		"""{étudiant: note} -> blocs à enregistrer, à partir de ce que l'écran a chargé."""
		res = []
		for b in saisie_groupee.charger(matiere, "cc")["blocs"]:
			rows = [{"student": l["student"], "cc": notes[l["student"]]} for l in b["lignes"] if l["student"] in notes]
			res.append({"teaching_unit": b["teaching_unit"], "filiere": b["filiere"], "niveau": b["niveau"], "rows": rows})
		return res

	def note(self, student, tu):
		return frappe.db.get_value("Session Examen Note", {"student": student, "teaching_unit": tu},
								   ["name", "note_cc_moyenne", "filiere", "niveau"], as_dict=True)

	def test_matieres_proposees_une_fois_par_groupe(self):
		self.en_prof()
		matieres = {m["teaching_unit"]: m for m in saisie_groupee.matieres(self.annee.name)}
		self.assertIn(self.tc.name, matieres)
		self.assertIn(self.la.name, matieres, "matière liée : proposée par la matière que le prof enseigne")
		self.assertNotIn(self.lb.name, matieres, "un groupe n'apparaît qu'une fois")
		self.assertEqual(len(matieres[self.tc.name]["classes"]), 2)

	def test_tronc_commun_chaque_classe_avec_ses_etudiants(self):
		self.en_prof()
		blocs = saisie_groupee.charger(self.tc.name, "cc")["blocs"]
		self.assertEqual({(b["filiere"], b["niveau"]) for b in blocs}, {(self.a.name, "Licence 1"), (self.b.name, "Licence 1")})
		par_classe = {b["filiere"]: [l["student"] for l in b["lignes"]] for b in blocs}
		self.assertEqual(par_classe, {self.a.name: [self.ea.name], self.b.name: [self.eb.name]})
		self.assertTrue(all(b["modifiable"] for b in blocs))
		bilan = saisie_groupee.enregistrer(self.tc.name, "cc", self.blocs(self.tc.name, {self.ea.name: 12, self.eb.name: 15}))["bilan"]
		self.assertEqual([b["enregistrees"] for b in bilan], [1, 1], bilan)
		na, nb = self.note(self.ea.name, self.tc.name), self.note(self.eb.name, self.tc.name)
		self.assertEqual((na.filiere, nb.filiere), (self.a.name, self.b.name), "chaque note reste dans sa classe")

	def test_matieres_liees_note_dans_la_matiere_de_la_classe(self):
		self.en_prof()
		blocs = saisie_groupee.charger(self.la.name, "cc")["blocs"]
		self.assertEqual({b["teaching_unit"] for b in blocs}, {self.la.name, self.lb.name})
		saisie_groupee.enregistrer(self.la.name, "cc", self.blocs(self.la.name, {self.ea.name: 11, self.eb.name: 14}))
		self.assertTrue(self.note(self.ea.name, self.la.name))
		self.assertTrue(self.note(self.eb.name, self.lb.name), "l'étudiant de B est noté dans la matière de B")
		self.assertFalse(self.note(self.eb.name, self.la.name))

	def test_droits(self):
		autre = make_teacher()
		frappe.set_user(frappe.db.get_value("Teacher", autre.name, "user"))
		with self.assertRaises(frappe.PermissionError):
			saisie_groupee.charger(self.tc.name, "cc")
		# La scolarité consulte sans saisir : le bilan refuse chaque classe.
		frappe.set_user(make_user_with_role("Registration Manager").name)
		blocs = saisie_groupee.charger(self.tc.name, "cc")["blocs"]
		self.assertFalse(any(b["modifiable"] for b in blocs))
		bilan = saisie_groupee.enregistrer(self.tc.name, "cc", [
			{"teaching_unit": b["teaching_unit"], "filiere": b["filiere"], "niveau": b["niveau"],
			 "rows": [{"student": l["student"], "cc": 10} for l in b["lignes"]]} for b in blocs])["bilan"]
		self.assertTrue(all(b.get("erreur") for b in bilan))
		self.assertFalse(self.note(self.ea.name, self.tc.name))
		# Une classe étrangère à la matière est refusée.
		self.en_prof()
		with self.assertRaises(frappe.ValidationError):
			saisie_groupee.enregistrer(self.tc.name, "cc", [{"teaching_unit": self.tc.name, "filiere": "AUTRE",
															 "niveau": "Licence 1", "rows": [{"student": self.ea.name, "cc": 9}]}])
