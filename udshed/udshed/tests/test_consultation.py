# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Espace étudiant : grille d'enseignement et planning de SA classe, au format des pages d'édition,
en lecture seule ; export Excel de la grille (semestres 1 et 2) et PDF du planning de sa classe."""

import io
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from udshed.api import consultation
from udshed.udshed._fixture_factory import (
	make_academic_year,
	make_calendar_planing,
	make_course,
	make_faculty,
	make_field_of_study,
	make_level,
	make_planning_item,
	make_student,
	make_teacher,
	make_teaching_unit,
	make_user_with_role,
)


class TestConsultationEtudiant(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls._sans_limite = patch("frappe.core.doctype.user.user.throttle_user_creation")
		cls._sans_limite.start()
		cls.annee = make_academic_year("2026", "2027")
		frappe.db.set_single_value("Udshed Setting", "current_year", cls.annee.name)
		cls.cal = make_calendar_planing()
		cls.filiere = make_field_of_study(make_faculty(), cls.cal, make_teacher())
		cls.l1 = make_level(cls.filiere, "Licence 1", 1)
		cls.l2 = make_level(frappe.get_doc("Field of study", cls.filiere.name), "Licence 2", 2)
		cls.tu_s1 = make_teaching_unit(make_course(), cls.annee, cls.filiere, cls.l1)
		cls.tu_s2 = make_teaching_unit(make_course(), cls.annee, cls.filiere, cls.l1)
		frappe.db.set_value("Teaching Unit", cls.tu_s2.name, "semestre", "Semestre 2")
		cls.tu_autre = make_teaching_unit(make_course(), cls.annee, cls.filiere, cls.l2)
		cls.student = make_student(cls.filiere, cls.l1)
		cls.user = make_user_with_role("Student")
		frappe.db.set_value("Student", cls.student.name, "utilisateur", cls.user.name)
		rer = frappe.get_doc({"doctype": "Academic Reregistration", "student": cls.student.name,
							  "academic_year": cls.annee.name, "filiere": cls.filiere.name, "niveau": "Licence 1",
							  "semestre": "Les deux", "statut": "Validée",
							  "cours_inscrits": [{"teaching_unit": cls.tu_s1.name, "inscrire": 1}]})
		rer.flags.ignore_validate = True  # première inscription (comme udshed.api.inscription._auto_enroll_student_bulk)
		rer.flags.ignore_mandatory = True
		rer.insert(ignore_permissions=True)

	@classmethod
	def tearDownClass(cls):
		cls._sans_limite.stop()
		super().tearDownClass()

	def en_tant_que_etudiant(self, fn, *a, **k):
		frappe.set_user(self.user.name)
		try:
			return fn(*a, **k)
		finally:
			frappe.set_user("Administrator")

	def test_grille_des_deux_semestres_de_sa_classe(self):
		g = self.en_tant_que_etudiant(consultation.ma_grille)
		self.assertEqual([s["semestre"] for s in g["semestres"]], ["Semestre 1", "Semestre 2"])
		codes = {s["semestre"]: [c["teaching_unit"] for ue in s["grid"] for c in ue["courses"]] for s in g["semestres"]}
		self.assertIn(self.tu_s1.name, codes["Semestre 1"])
		self.assertIn(self.tu_s2.name, codes["Semestre 2"])
		self.assertNotIn(self.tu_autre.name, codes["Semestre 1"] + codes["Semestre 2"])  # autre classe

	def test_export_excel_semestre_1_puis_semestre_2(self):
		from openpyxl import load_workbook

		self.en_tant_que_etudiant(consultation.exporter_ma_grille)
		ws = load_workbook(io.BytesIO(frappe.response["filecontent"])).active
		textes = [str(c.value) for row in ws.iter_rows() for c in row if c.value]
		s1 = next(i for i, t in enumerate(textes) if "Semestre 1" in t)
		s2 = next(i for i, t in enumerate(textes) if "Semestre 2" in t)
		self.assertLess(s1, s2)
		self.assertIn(frappe.db.get_value("Teaching Unit", self.tu_s2.name, "course"), textes)

	def test_planning_de_sa_classe_et_pdf(self):
		lundi = frappe.utils.add_days(nowdate(), -frappe.utils.getdate(nowdate()).weekday())
		mine = make_planning_item(self.tu_s1, self.annee, self.cal, type_dexamen="Cours Magistral (CM)", date=f"{lundi} 08:00:00")
		autre = make_planning_item(self.tu_autre, self.annee, self.cal, type_dexamen="Cours Magistral (CM)",
								   date=f"{frappe.utils.add_days(lundi, 1)} 08:00:00")
		p = self.en_tant_que_etudiant(consultation.mon_planning, lundi)
		noms = [i["name"] for i in p["items"]]
		self.assertIn(mine.name, noms)
		self.assertNotIn(autre.name, noms)
		self.assertTrue(p["periodes"])
		with patch("udshed.api.planning_calendar_pdf._pdf", side_effect=lambda html: html), \
				patch("udshed.utils.documents._vers_pdf", side_effect=lambda html: html):
			self.en_tant_que_etudiant(consultation.telecharger_mon_planning, lundi)
		self.assertTrue(frappe.local.response.filecontent)
		# Le planning du personnel reste fermé à l'étudiant.
		from udshed.api.planning_calendar import get_week_planning

		with self.assertRaises(frappe.PermissionError):
			self.en_tant_que_etudiant(get_week_planning, self.annee.name, lundi, self.filiere.name, self.l2.name)
