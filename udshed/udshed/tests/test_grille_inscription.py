# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Matières d'une inscription annuelle : règle unique (udshed/utils/grille_inscription.py).

L1 2025-2026 : unité U1 = M1 + M2, matière M3 hors unité. En 2026-2027 la grille reprend M1 et M3 (même cours)
en L1, et la L2 a sa matière L2A. Les notes sont injectées (remplacement de `_meilleure_note`).
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.api import resultat_ue, saisie_notes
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
from udshed.utils import deliberation, grille_inscription
from udshed.utils import inscriptions_annuelles as annuel


class TestGrilleInscription(IntegrationTestCase):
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
		self.l2 = make_level(self.fos, "Licence 2", 2)
		self.c1, self.c2, self.c3 = make_course(), make_course(), make_course()
		self.u1 = make_teaching_unit_value(self.y1)
		self.m1 = make_teaching_unit(self.c1, self.y1, self.fos, self.l1, credits=3, unite_de_valeur=self.u1)
		self.m2 = make_teaching_unit(self.c2, self.y1, self.fos, self.l1, credits=3, unite_de_valeur=self.u1)
		self.m3 = make_teaching_unit(self.c3, self.y1, self.fos, self.l1, credits=4)
		self.m1_y2 = make_teaching_unit(self.c1, self.y2, self.fos, self.l1, credits=3)
		self.m3_y2 = make_teaching_unit(self.c3, self.y2, self.fos, self.l1, credits=4)
		self.l2a = make_teaching_unit(make_course(), self.y2, self.fos, self.l2, credits=5)
		self.etudiant = make_student(self.fos, self.l1).name
		annuel.inscrire_annee(self.etudiant, self.y1.name, self.fos.name, "Licence 1", annuel.INSCRIPTION)
		self.notes = {}
		self._notes = patch.object(resultat_ue, "_meilleure_note",
								   side_effect=lambda student, tu, *a, **k: self.notes.get(tu))
		self._notes.start()

	def tearDown(self):
		self._notes.stop()
		deliberation.vider_cache()
		frappe.db.rollback()
		self._commits.__exit__(None, None, None)

	# ------------------------------------------------------------------ outils
	def noter(self, **notes_20):
		for nom, note in notes_20.items():
			self.notes[getattr(self, nom).name] = {"note_pct": note * 5, "note_finale": note, "est_rattrapage": False}

	def m3_echouee(self, note=6):
		frappe.get_doc({
			"doctype": "Resultat Academique", "student": self.etudiant, "teaching_unit": self.m3.name,
			"academic_year": self.y1.name, "semestre": "Semestre 1", "note_finale": note, "note_pct": note * 5,
			"statut": "Validé" if note >= 10 else "Non Validé",
		}).insert(ignore_permissions=True, ignore_mandatory=True)

	def cours(self, reg):
		return {c.teaching_unit: (c.source, c.inscrire, c.verrouille)
				for c in frappe.get_doc("Academic Reregistration", reg).cours_inscrits}

	def inscrits(self, niveau, tu):
		return [e["student"] for e in saisie_notes._get_etudiants(self.y2.name, self.fos.name, niveau, tu.name)]

	# ------------------------------------------------------------------ scolarité / import
	def test_reinscription_par_la_scolarite_reprend_les_dettes(self):
		self.noter(m1=14, m2=14)
		self.m3_echouee()
		reg, _a = annuel.inscrire_annee(self.etudiant, self.y2.name, self.fos.name, "Licence 2", annuel.SCOLARITE)
		self.assertEqual(self.cours(reg), {self.m3_y2.name: ("dette", 1, 1), self.l2a.name: ("niveau_actuel", 1, 0)})
		self.assertIn(self.etudiant, self.inscrits("Licence 1", self.m3_y2), "noté en L1 sur sa dette")
		self.assertIn(self.etudiant, self.inscrits("Licence 2", self.l2a))

	def test_redoublant_garde_ses_acquis(self):
		self.noter(m1=12, m2=12)
		resultat_ue.calculer_resultat_ue(self.etudiant, self.u1.name, self.y1.name, "Semestre 1",
										 self.fos.name, self.l1.name)
		self.m3_echouee()
		reg, _a = annuel.inscrire_annee(self.etudiant, self.y2.name, self.fos.name, "Licence 1", annuel.SCOLARITE)
		cours = self.cours(reg)
		self.assertNotIn(self.m1_y2.name, cours, "unité U1 validée : M1 acquise, pas reprise")
		self.assertEqual(cours[self.m3_y2.name][1:], (1, 1), "M3 non validée : reprise, cochée et verrouillée")

	def test_premiere_annee_sans_dette(self):
		autre = make_student(self.fos, self.l1).name
		reg, _a = annuel.inscrire_annee(autre, self.y2.name, self.fos.name, "Licence 1", annuel.INSCRIPTION)
		self.assertEqual(self.cours(reg), {self.m1_y2.name: ("niveau_actuel", 1, 0),
										   self.m3_y2.name: ("niveau_actuel", 1, 0)})

	# ------------------------------------------------------------------ portail
	def test_portail_matieres_cochees_par_defaut_et_choix_conserves(self):
		self.noter(m1=14, m2=14)  # L1 entièrement validée : aucune dette
		self.m3_echouee(note=14)
		lignes, _s, redouble = grille_inscription.calculer(self.etudiant, self.fos.name, "Licence 2", self.y2.name)
		self.assertFalse(redouble)
		self.assertEqual({l["teaching_unit"]: l["inscrire"] for l in lignes}, {self.l2a.name: 1})
		lignes, _s, _r = grille_inscription.calculer(self.etudiant, self.fos.name, "Licence 2", self.y2.name,
													 choix={self.l2a.name: 0})
		self.assertEqual(lignes[0]["inscrire"], 0, "matière décochée par l'étudiant")
		s2 = grille_inscription.calculer(self.etudiant, self.fos.name, "Licence 2", self.y2.name,
										 semestre="Semestre 2")[0]
		self.assertEqual(s2, [], "inscription au seul semestre 2 : pas de matière du semestre 1")

	# ------------------------------------------------------------------ propagation de la grille
	def test_matiere_ajoutee_puis_retiree_de_la_classe(self):
		reg, _a = annuel.inscrire_annee(self.etudiant, self.y2.name, self.fos.name, "Licence 2", annuel.SCOLARITE)
		ancien = frappe.get_doc({"doctype": "Academic Reregistration", "student": make_student(self.fos, self.l2).name,
								 "academic_year": self.y2.name, "filiere": self.fos.name, "niveau": "Licence 2",
								 "semestre": "Les deux", "statut": "Validée"})
		ancien.flags.ignore_validate = ancien.flags.ignore_mandatory = True
		ancien.insert(ignore_permissions=True)

		nouvelle = make_teaching_unit(make_course(), self.y2, self.fos, self.l2, credits=2)
		self.assertEqual(self.cours(reg)[nouvelle.name], ("niveau_actuel", 1, 0))
		self.assertEqual(self.cours(ancien.name), {}, "ancien format (toute la classe) : jamais restreint")
		self.assertIn(self.etudiant, self.inscrits("Licence 2", nouvelle))

		# Rattachée à la L1 au lieu de la L2 : retirée des inscrits de L2.
		tu = frappe.get_doc("Teaching Unit", nouvelle.name)
		tu.course_levels[0].niveau = self.l1.name
		tu.save(ignore_permissions=True)
		self.assertNotIn(nouvelle.name, self.cours(reg))

	def test_matiere_retiree_gardee_si_deja_notee(self):
		reg, _a = annuel.inscrire_annee(self.etudiant, self.y2.name, self.fos.name, "Licence 2", annuel.SCOLARITE)
		frappe.get_doc({"doctype": "Session Examen Note", "student": self.etudiant,
						"teaching_unit": self.l2a.name}).db_insert()
		tu = frappe.get_doc("Teaching Unit", self.l2a.name)
		tu.course_levels[0].niveau = self.l1.name
		tu.save(ignore_permissions=True)
		self.assertIn(self.l2a.name, self.cours(reg), "une note existe : la matière reste")

	# ------------------------------------------------------------------ mise en conformité
	def test_completer_ajoute_sans_retirer(self):
		self.noter(m1=14, m2=14)
		self.m3_echouee()
		# Inscription faite par l'ancienne règle : matières de la classe seulement, plus une matière décochée.
		reg = frappe.get_doc({"doctype": "Academic Reregistration", "student": self.etudiant,
							  "academic_year": self.y2.name, "filiere": self.fos.name, "niveau": "Licence 2",
							  "semestre": "Les deux", "statut": "Validée", "origine_inscription": annuel.SCOLARITE,
							  "cours_inscrits": [{"teaching_unit": self.l2a.name, "inscrire": 0,
												  "source": "niveau_actuel", "statut": "Inscrit"}]})
		reg.flags.ignore_validate = reg.flags.ignore_mandatory = True
		reg.insert(ignore_permissions=True)
		self.assertEqual(grille_inscription.completer_inscriptions(self.y2.name), {"inscriptions": 1, "lignes": 1})
		self.assertEqual(self.cours(reg.name), {self.l2a.name: ("niveau_actuel", 0, 0),
												self.m3_y2.name: ("dette", 1, 1)})
		self.assertEqual(grille_inscription.completer_inscriptions(self.y2.name), {"inscriptions": 0, "lignes": 0})
