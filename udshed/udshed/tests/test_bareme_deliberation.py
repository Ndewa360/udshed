# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Barème de délibération : cas conditionnels (UE manquantes de la classe et du niveau précédent),
UE non bloquantes, simulation d'un brouillon sans effet.

Grille 2025-2026 : L1 = U1 (M1 3 cr + M2 3 cr) et U2 (M4 4 cr) ; L2 = U5 (M5 4 cr).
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
from udshed.utils import deliberation


def cas(libelle, classe="*", precedent="*", cible="UE de la classe", seuil=35, total=0, toutes=0):
	return {"libelle": libelle, "ue_classe": classe, "ue_precedent": precedent, "ue_concernees": cible,
			"seuil_pct": seuil, "ue_total_max": total, "toutes_requises": toutes, "actif": 1}


class TestBaremeDeliberation(IntegrationTestCase):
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
		self.l2 = make_level(self.fos, "Licence 2", 2)
		self.u1, self.u2, self.u5 = (make_teaching_unit_value(self.y) for _ in range(3))
		self.m1 = make_teaching_unit(make_course(), self.y, self.fos, self.l1, credits=3, unite_de_valeur=self.u1)
		self.m2 = make_teaching_unit(make_course(), self.y, self.fos, self.l1, credits=3, unite_de_valeur=self.u1)
		self.m4 = make_teaching_unit(make_course(), self.y, self.fos, self.l1, credits=4, unite_de_valeur=self.u2)
		self.m5 = make_teaching_unit(make_course(), self.y, self.fos, self.l2, credits=4, unite_de_valeur=self.u5)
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

	# ------------------------------------------------------------------ outils
	def noter(self, **notes_20):
		for nom, note in notes_20.items():
			self.notes[getattr(self, nom).name] = {"note_pct": note * 5, "note_finale": note, "est_rattrapage": False}

	def delib(self, niveau, regles, appliquer=True, **autres):
		doc = frappe.get_doc({"doctype": "Deliberation Jury", "academic_year": self.y.name, "filiere": self.fos.name,
							  "niveau": niveau.name, "regles": regles, **autres})
		doc.insert(ignore_permissions=True)
		if appliquer:
			doc.db_set("statut", "Appliquée")
		deliberation.vider_cache()
		return doc

	def ue(self, unite, niveau):
		return resultat_ue.calculer_ue_etudiant(self.etudiant, unite.name, self.y.name, "Semestre 1",
												self.fos.name, niveau.name)

	# ------------------------------------------------------------------ plages
	def test_plages(self):
		self.assertEqual(deliberation.plage("1"), (1, 1))
		self.assertEqual(deliberation.plage("1-2"), (1, 2))
		self.assertEqual(deliberation.plage("2+"), (2, None))
		self.assertEqual(deliberation.plage("*"), (0, None))
		with self.assertRaises(ValueError):
			deliberation.plage("deux")
		with self.assertRaises(frappe.ValidationError):
			self.delib(self.l1, [cas("faux", classe="un")])

	# ------------------------------------------------------------------ L1
	def test_l1_une_ue_manquante_deliberee_a_35(self):
		self.noter(m1=7, m2=7.5, m4=12)  # U1 à 36,25 % : seule UE manquante
		self.delib(self.l1, [cas("1 UE", classe="1", seuil=35), cas("2 UE", classe="2", seuil=40)])
		r = self.ue(self.u1, self.l1)
		self.assertTrue(r["valide_par_jury"])
		self.assertIn("1 UE", r["motif_jury"])
		self.assertEqual(r["note_ue_20"], 7.25)  # la note n'est jamais modifiée

	def test_l1_deux_ue_manquantes_seuil_40(self):
		self.noter(m1=7, m2=7.5, m4=7.5)  # U1 36,25 %, U2 37,5 % : 2 UE → cas à 40 %
		self.delib(self.l1, [cas("1 UE", classe="1", seuil=35), cas("2 UE", classe="2", seuil=40)])
		self.assertFalse(self.ue(self.u1, self.l1)["valide_par_jury"])
		self.assertFalse(self.ue(self.u2, self.l1)["valide_par_jury"])

	def test_toutes_requises(self):
		self.noter(m1=8.5, m2=8.5, m4=7)  # U1 42,5 %, U2 35 %
		self.delib(self.l1, [cas("2 UE", classe="2", seuil=40, toutes=1)])
		self.assertFalse(self.ue(self.u1, self.l1)["valide_par_jury"])  # U2 sous le seuil : aucune
		deliberation.vider_cache()
		frappe.db.set_value("Deliberation Jury Regle", {"libelle": "2 UE"}, "toutes_requises", 0)
		deliberation.vider_cache()
		self.assertTrue(self.ue(self.u1, self.l1)["valide_par_jury"])

	# ------------------------------------------------------------------ L2 : dettes de L1
	def test_l2_dette_de_l1_deliberee_selon_les_ue_de_l2(self):
		regles = [cas("L2 complète, 1 UE en L1", classe="0", precedent="1", cible="UE du niveau précédent", seuil=30),
				  cas("1 UE en L2, 1 UE en L1", classe="1", precedent="1", cible="UE du niveau précédent", seuil=35)]
		self.delib(self.l2, regles)
		with patch.object(deliberation, "niveau_etudiant", return_value=self.l2.name):
			self.noter(m1=6.5, m2=6.5, m4=12, m5=12)  # L2 validée ; U1 (L1) à 32,5 %
			self.assertTrue(self.ue(self.u1, self.l1)["valide_par_jury"])
			deliberation.vider_cache()
			self.noter(m5=8)  # une UE manque aussi en L2 : cas à 35 %, U1 reste non validée
			self.assertFalse(self.ue(self.u1, self.l1)["valide_par_jury"])
			self.assertFalse(self.ue(self.u5, self.l2)["valide_par_jury"])  # seules les UE de L1 sont délibérées

	# ------------------------------------------------------------------ UE non bloquante
	def test_ue_non_bloquante(self):
		self.noter(m1=12, m2=12, m4=3)  # U2 très faible
		avant = reregistration._admission_decision(self.etudiant, self.fos.name, "Licence 1", "Licence 2", self.y.name)
		self.assertEqual((avant["credits_validated"], avant["total_credits"]), (6, 10))
		self.delib(self.l1, [cas("1 UE", classe="1", seuil=35)], ue_non_bloquantes=[{"unite": self.u2.name}])
		apres = reregistration._admission_decision(self.etudiant, self.fos.name, "Licence 1", "Licence 2", self.y.name)
		self.assertEqual(apres["credits_validated"], 10)  # ne bloque pas le passage
		self.assertFalse(self.ue(self.u2, self.l1)["valide_par_jury"])  # mais reste à reprendre
		s = deliberation.situation_bareme(deliberation.deliberation_appliquee(self.y.name, self.fos.name, self.l1.name),
										  self.etudiant)
		self.assertEqual(s["ue_classe"], [])  # non comptée dans les cas

	# ------------------------------------------------------------------ groupe de classes
	def _groupe(self, appliquer=True, **autres):
		doc = frappe.get_doc({"doctype": "Deliberation Jury", "academic_year": self.y.name, "portee": "Groupe de classes",
							  "niveau_libelle": "Licence 1", "regles": [cas("1 UE", classe="1", seuil=35)], **autres})
		doc.insert(ignore_permissions=True)
		if appliquer:
			doc.db_set("statut", "Appliquée")
		deliberation.vider_cache()
		return doc

	def test_groupe_couvre_toutes_les_l1(self):
		autre = make_field_of_study(make_faculty(), None, make_teacher())
		l1_autre = make_level(autre, "Licence 1", 1)
		groupe = self._groupe()
		classes = set(deliberation.classes_de(groupe))
		self.assertTrue({(self.fos.name, self.l1.name), (autre.name, l1_autre.name)} <= classes)
		self.assertNotIn((self.fos.name, self.l2.name), classes)
		self.noter(m1=7, m2=7.5, m4=12)
		self.assertTrue(self.ue(self.u1, self.l1)["valide_par_jury"])
		# Restreint à une filière : l'autre filière n'est plus couverte.
		frappe.db.set_value("Deliberation Jury", groupe.name, "statut", "Brouillon")
		limite = self._groupe(filieres_groupe=[{"filiere": autre.name}])
		self.assertEqual(deliberation.classes_de(limite), [(autre.name, l1_autre.name)])
		self.assertFalse(self.ue(self.u1, self.l1)["valide_par_jury"])

	def test_la_classe_l_emporte_sur_le_groupe(self):
		self._groupe()
		propre = self.delib(self.l1, [cas("1 UE stricte", classe="1", seuil=45)])
		self.assertEqual(deliberation.deliberation_appliquee(self.y.name, self.fos.name, self.l1.name).name, propre.name)
		self.noter(m1=7, m2=7.5, m4=12)  # 36,25 % : validée par le groupe (35 %), pas par la classe (45 %)
		self.assertFalse(self.ue(self.u1, self.l1)["valide_par_jury"])

	def test_simulation_du_groupe_sur_plusieurs_classes(self):
		autre = make_field_of_study(make_faculty(), None, make_teacher())
		make_level(autre, "Licence 1", 1)
		groupe = self._groupe(appliquer=False)
		self.noter(m1=7, m2=7.5, m4=12)
		par_classe = lambda delib, filiere, niveau: [self.etudiant] if filiere == self.fos.name else []  # noqa: E731
		with patch.object(deliberation, "_etudiants_classe", side_effect=par_classe):
			res = deliberation.simuler(groupe)
		self.assertGreaterEqual(res["stats"]["classes"], 2)
		self.assertEqual(res["stats"]["unites_jury"], 1)
		self.assertEqual(deliberation.deliberation_appliquee(self.y.name, self.fos.name, self.l1.name), None)

	def test_deux_groupes_appliques_sur_les_memes_classes_refuse(self):
		self._groupe()
		second = self._groupe(appliquer=False)
		with self.assertRaises(frappe.ValidationError):
			deliberation.appliquer(second)

	# ------------------------------------------------------------------ simulation
	def test_simulation_d_un_brouillon_non_enregistre(self):
		self.noter(m1=7, m2=7.5, m4=12)
		brouillon = frappe.get_doc({"doctype": "Deliberation Jury", "academic_year": self.y.name,
									"filiere": self.fos.name, "niveau": self.l1.name,
									"regles": [cas("1 UE", classe="1", seuil=35)]})
		with patch.object(deliberation, "_etudiants_classe", return_value=[self.etudiant]):
			res = deliberation.simuler(brouillon)
		ligne = res["etudiants"][0]
		self.assertEqual(ligne["cas"], "1 UE")
		self.assertEqual([u["unite"] for u in ligne["unites_repechees"]], [self.u1.name])
		self.assertEqual(res["stats"]["unites_jury"], 1)
		# Rien n'est écrit : sans délibération appliquée, l'unité reste non validée.
		self.assertFalse(frappe.db.exists("Deliberation Jury", {"filiere": self.fos.name}))
		self.assertFalse(self.ue(self.u1, self.l1)["valide_par_jury"])
