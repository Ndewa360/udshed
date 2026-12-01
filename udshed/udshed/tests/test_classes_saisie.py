# Copyright (c) 2026, Udshed and contributors
# For license information, please see license.txt

"""Étudiants affichés dans la saisie des notes après un import d'inscriptions.

Deux filières au même niveau (Licence 1), une matière propre à chacune et une matière commune (tronc
commun). Défaut corrigé : les lignes de cours créées par l'import prenaient la source « dette » (première
option du champ) et chaque étudiant apparaissait dans toutes les classes de ses matières.
"""

import csv
import io
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.api import inscription_import_export as module
from udshed.api import saisie_notes as sn
from udshed.udshed._fixture_factory import (
	_COMPTEUR,
	make_academic_year,
	make_course,
	make_faculty,
	make_field_of_study,
	make_level,
	make_teaching_unit,
	suppress_commits,
)

ENTETES = ["Matricule", "Nom", "Prénom", "Sexe", "Date de naissance", "Lieu de naissance",
		   "Email", "Téléphone", "Filière", "Niveau", "Année académique"]


class TestClassesSaisie(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		limite = frappe.local.conf.get("throttle_user_limit")
		frappe.local.conf["throttle_user_limit"] = 100000
		self.addCleanup(lambda: frappe.local.conf.pop("throttle_user_limit") if limite is None
						else frappe.local.conf.update(throttle_user_limit=limite))
		self.annee = make_academic_year("2026", "2027")
		frappe.db.set_single_value("Udshed Setting", "current_year", self.annee.name)
		fac = make_faculty()
		self.f1 = make_field_of_study(fac)
		self.n1 = make_level(self.f1, level="Licence 1")
		self.f2 = make_field_of_study(fac)
		self.n2 = make_level(self.f2, level="Licence 1")
		self.tu1 = make_teaching_unit(make_course(), self.annee, self.f1, self.n1)
		self.tu2 = make_teaching_unit(make_course(), self.annee, self.f2, self.n2)
		self.commune = make_teaching_unit(make_course(), self.annee, self.f1, self.n1)
		self.commune.append("course_levels", {"filiere": self.f2.name, "niveau": self.n2.name, "course_poid": 3})
		self.commune.save(ignore_permissions=True)
		p = patch.object(module, "_envoyer_email_matricule_async")
		p.start()
		self.addCleanup(p.stop)

	def tearDown(self):
		frappe.db.rollback()

	def _ligne(self, filiere):
		_COMPTEUR["n"] += 1
		n = _COMPTEUR["n"]
		return ["", f"CLASSE{n}", "Jean", "M", "15/03/2004", "Dschang", f"classe{n}@udshed.test", "655000000",
				filiere, "Licence 1", ""]

	def _importer(self, lignes):
		flux = io.StringIO()
		csv.writer(flux, delimiter=";").writerows([ENTETES, *lignes])
		doc = frappe.get_doc({"doctype": "File", "file_name": f"classes_{frappe.generate_hash(length=6)}.csv",
							  "content": ("﻿" + flux.getvalue()).encode("utf-8"), "is_private": 1}).insert()
		with suppress_commits():
			return module.importer_inscriptions(doc.file_url, annee_academique=self.annee.name, valider=1)

	def _nb(self, filiere, tu):
		return len(sn._get_etudiants(self.annee.name, filiere.name, "Licence 1", tu.name))

	def test_chaque_classe_ne_voit_que_ses_etudiants(self):
		bilan = self._importer([self._ligne(self.f1.name) for _ in range(3)] + [self._ligne(self.f2.name) for _ in range(2)])
		self.assertEqual(bilan["importees"], 5)
		sources = frappe.db.sql_list("""select distinct c.source from `tabReregistration Course Item` c
			join `tabAcademic Reregistration` r on r.name = c.parent where r.academic_year = %s""", self.annee.name)
		self.assertEqual(sources, ["niveau_actuel"])
		self.assertEqual(self._nb(self.f1, self.tu1), 3)
		self.assertEqual(self._nb(self.f2, self.tu2), 2)
		self.assertEqual(self._nb(self.f2, self.tu1), 0)
		# Matière commune : chaque filière ne voit que sa classe.
		self.assertEqual(self._nb(self.f1, self.commune), 3)
		self.assertEqual(self._nb(self.f2, self.commune), 2)

	def test_dette_notee_dans_la_classe_d_origine(self):
		self._importer([self._ligne(self.f1.name)])
		# Étudiant de F2 (inscrit en Licence 2) qui porte en dette la matière propre F1 et la matière commune.
		self._importer([self._ligne(self.f2.name)])
		reg = frappe.get_all("Academic Reregistration", filters={"academic_year": self.annee.name, "filiere": self.f2.name},
							 pluck="name")[0]
		doc = frappe.get_doc("Academic Reregistration", reg)
		for tu in (self.tu1, self.commune):
			doc.append("cours_inscrits", {"teaching_unit": tu.name, "inscrire": 1, "source": "dette", "verrouille": 1})
		doc.flags.ignore_validate = True
		doc.flags.ignore_mandatory = True
		doc.save(ignore_permissions=True)
		self.assertEqual(self._nb(self.f1, self.tu1), 2, "la dette sur une matière de F1 est notée en F1")
		self.assertEqual(self._nb(self.f1, self.commune), 1, "matière commune : l'étudiant reste dans sa filière")
		self.assertEqual(self._nb(self.f2, self.commune), 1)

	def test_patch_repare_les_lignes_marquees_dette(self):
		self._importer([self._ligne(self.f1.name), self._ligne(self.f2.name)])
		frappe.db.sql("""update `tabReregistration Course Item` set source = 'dette'""")
		self.assertEqual(self._nb(self.f2, self.tu1), 0, "une fausse dette (non verrouillée) n'est jamais affichée")
		from udshed.patches.source_cours_inscrits import execute

		execute()
		self.assertFalse(frappe.db.count("Reregistration Course Item", {"source": "dette", "verrouille": 0}))
