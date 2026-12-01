# Copyright (c) 2026, Udshed and contributors
# For license information, please see license.txt

"""Refonte de la saisie des notes (CC multiples, note complète, ABS, rattrapage, sessions, verrous).

Règles vérifiées :
  1. Confirmation de saisie : le niveau envoyé en libellé (« Licence 3 ») est accepté.
  2. Plusieurs CC par matière ; méthode de la moyenne lue dans les Paramètres (arithmétique, N meilleures,
     pondérée par les coefficients des colonnes), sauf si la formule du cycle en fixe une.
  3. Formule fixée par la matière : une note incomplète reste « en attente » (ni note finale ni grade) et
     ne compte pas dans l'unité ; « ABS » vaut 0 et complète la note ; 0/20 reçoit un grade.
  4. Rattrapage : réservé aux admissibles ; CCTP / EXAMTP repris de la session normale ; une correction de
     la note normale se répercute.
  5. La session choisie à l'écran reçoit les notes ; un PV ou un export ne crée aucune session.
  6. Note validée : plus de modification par la saisie.
"""

import frappe
from frappe.tests import IntegrationTestCase

from udshed.api import saisie_notes as sn
from udshed.grade_calculation import CC, CCTP, EXAM, EXAMTP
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
    make_teaching_unit_value,
    seed_formule,
    seed_grille_grades,
)

TYPE_NORMALE = sn.TYPE_NORMALE
TYPE_RATTRAPAGE = sn.TYPE_RATTRAPAGE


class TestRefonteSaisie(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		setting = frappe.get_single("Udshed Setting")
		setting.exiger_programmation = 0
		setting.methode_calcul_cc = "Moyenne arithmétique"
		setting.nb_meilleures_notes_cc = 2
		setting.save(ignore_permissions=True)
		frappe.clear_document_cache("Udshed Setting", "Udshed Setting")
		seed_grille_grades()
		frappe.db.set_value("Grade Formula", {"active": 1}, "active", 0)
		f = seed_formule("Licence", [CC, EXAM], [40, 60], seuil=50)
		frappe.db.set_value("Grade Formula", f.name, "methode_calcul_cc", "")
		seed_formule("Licence", [CC, CCTP, EXAM, EXAMTP], [20, 20, 40, 20], seuil=50)

		self.ay = make_academic_year()
		self.cal = make_calendar_planing()
		self.fac = make_faculty()
		self.teacher = make_teacher()
		self.fos = make_field_of_study(self.fac, self.cal, self.teacher)
		self.niv = make_level(self.fos, level="Licence 3")
		self.ue = make_teaching_unit_value(self.ay)
		self.tu = make_teaching_unit(make_course(), self.ay, self.fos, self.niv, credits=3, unite_de_valeur=self.ue)
		self.tu2 = make_teaching_unit(make_course(), self.ay, self.fos, self.niv, credits=3, unite_de_valeur=self.ue)
		self.etu = make_student(self.fos, self.niv, "Licence")
		self.etu2 = make_student(self.fos, self.niv, "Licence")
		for e in (self.etu, self.etu2):
			make_academic_reregistration(self.fos, "Licence 3", self.ay, [self.tu, self.tu2], student=e)
		self.ctx = dict(academic_year=self.ay.name, filiere=self.fos.name, niveau="Licence 3",
						semestre="Semestre 1", teaching_unit=self.tu.name)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	# ------------------------------------------------------------------ helpers
	def saisir(self, rows, type_dexamen=None, tu=None, session=None):
		ctx = dict(self.ctx, teaching_unit=(tu or self.tu).name)
		return sn.enregistrer_evaluations(rows=rows, type_dexamen=type_dexamen, session_examen=session, **ctx)

	def note(self, etu=None, tu=None, type_session=TYPE_NORMALE):
		nom = frappe.db.sql("""select n.name from `tabSession Examen Note` n join `tabSession Examen` s
			on s.name = n.session_examen where s.type_dexamen = %s and n.student = %s and n.teaching_unit = %s""",
			(type_session, (etu or self.etu).name, (tu or self.tu).name))
		return frappe.get_doc("Session Examen Note", nom[0][0]) if nom else None

	# ------------------------------------------------------------------ 1. confirmation
	def test_confirmation_avec_libelle_de_niveau(self):
		from udshed.api.saisie_periode import confirmer_saisie

		r = confirmer_saisie(type_dexamen="CC", **self.ctx)
		doc = frappe.get_doc("Confirmation Saisie", r["name"])
		self.assertEqual(frappe.db.get_value("Field of study Level", doc.niveau, "level"), "Licence 3")
		r2 = confirmer_saisie(type_dexamen="CC", **self.ctx)
		self.assertEqual(r["name"], r2["name"], "la confirmation existante est retrouvée (pas de doublon)")
		etats = sn.charger_data(type_dexamen="CC", **self.ctx)["saisie"]
		self.assertIsNotNone(etats["cc"]["confirmation"])

	# ------------------------------------------------------------------ 2. plusieurs CC
	def test_plusieurs_cc_et_methodes(self):
		sn.definir_colonnes_cc(self.tu.name, [{"libelle": "CC1", "coefficient": 1}, {"libelle": "CC2", "coefficient": 3}])
		self.saisir([{"student": self.etu.name, "valeurs": {"cc:CC1": 8, "cc:CC2": 16}}], "CC")
		self.assertEqual(self.note().note_cc_moyenne, 12)

		setting = frappe.get_single("Udshed Setting")
		setting.methode_calcul_cc = "Moyenne pondérée"
		setting.save(ignore_permissions=True)
		frappe.clear_document_cache("Udshed Setting", "Udshed Setting")
		doc = self.note()
		doc.save(ignore_permissions=True)
		self.assertEqual(doc.note_cc_moyenne, 14)  # (8×1 + 16×3) / 4

		setting.methode_calcul_cc = "Moyenne des N meilleures notes"
		setting.nb_meilleures_notes_cc = 1
		setting.save(ignore_permissions=True)
		frappe.clear_document_cache("Udshed Setting", "Udshed Setting")
		doc = self.note()
		doc.save(ignore_permissions=True)
		self.assertEqual(doc.note_cc_moyenne, 16)

		# La formule du cycle peut imposer sa propre méthode.
		f = frappe.get_doc("Grade Formula", {"cycle": "Licence", "combinaison": f"{CC} + {EXAM}", "active": 1})
		f.methode_calcul_cc = "Moyenne arithmétique"
		f.save(ignore_permissions=True)
		doc = self.note()
		doc.save(ignore_permissions=True)
		self.assertEqual(doc.note_cc_moyenne, 12)

	def test_cc_incomplet_tant_qu_une_colonne_manque(self):
		sn.definir_colonnes_cc(self.tu.name, [{"libelle": "CC1"}, {"libelle": "CC2"}])
		self.saisir([{"student": self.etu.name, "valeurs": {"cc:CC1": 10, "examen": 12}}], None)
		doc = self.note()
		self.assertFalse(doc.note_complete)
		self.assertIn(CC, doc.composantes_manquantes())
		self.saisir([{"student": self.etu.name, "valeurs": {"cc:CC2": "ABS"}}], "CC")
		doc = self.note()
		self.assertTrue(doc.note_complete)
		self.assertEqual(doc.note_cc_moyenne, 5)  # (10 + 0) / 2

	def test_renommer_colonne_garde_les_notes(self):
		sn.definir_colonnes_cc(self.tu.name, [{"libelle": "CC1"}])
		self.saisir([{"student": self.etu.name, "valeurs": {"cc:CC1": 11}}], "CC")
		sn.definir_colonnes_cc(self.tu.name, [{"libelle": "Devoir", "ancien_libelle": "CC1"}])
		self.assertEqual([r.cc_label for r in self.note().notes_cc], ["Devoir"])
		with self.assertRaises(frappe.ValidationError):
			sn.definir_colonnes_cc(self.tu.name, [{"libelle": "Autre"}])

	# ------------------------------------------------------------------ 3. note complète / ABS / zéro
	def test_note_incomplete_en_attente_et_hors_unite(self):
		self.saisir([{"student": self.etu.name, "valeurs": {"cc:CC": 15}}], "CC")
		doc = self.note()
		self.assertFalse(doc.note_complete)
		self.assertFalse(doc.grade)
		from udshed.api.resultat_ue import _meilleure_note

		self.assertIsNone(_meilleure_note(self.etu.name, self.tu.name, self.ay.name, "Semestre 1"),
						  "une note en attente ne compte pas dans l'unité")

	def test_abs_et_zero(self):
		self.saisir([{"student": self.etu.name, "valeurs": {"cc:CC": 0, "examen": "ABS"}}], None)
		doc = self.note()
		self.assertTrue(doc.note_complete)
		self.assertEqual(doc.note_finale, 0)
		self.assertTrue(doc.grade, "une note de 0/20 a un grade")
		self.assertIn("note_examen", doc.absences_set())
		lignes = sn.charger_data(type_dexamen="Examen normal", **self.ctx)["lignes"]
		ligne = next(l for l in lignes if l["student"] == self.etu.name)
		self.assertEqual(ligne["valeurs"]["examen"], "ABS")

	def test_formule_de_la_matiere_avec_tp(self):
		tu = make_teaching_unit(make_course(), self.ay, self.fos, self.niv, credits=2, type_ue="Avec TP")
		etu = make_student(self.fos, self.niv, "Licence")
		make_academic_reregistration(self.fos, "Licence 3", self.ay, [tu], student=etu)
		self.saisir([{"student": etu.name, "valeurs": {"cc:CC": 10, "examen": 10}}], None, tu=tu)
		doc = self.note(etu, tu)
		self.assertFalse(doc.note_complete, "CCTP et EXAMTP manquent : la note attend")
		self.saisir([{"student": etu.name, "valeurs": {"cctp": 10, "examtp": 10}}], None, tu=tu)
		doc = self.note(etu, tu)
		self.assertTrue(doc.note_complete)
		self.assertEqual(doc.note_finale, 10)
		cols = sn.charger_data(type_dexamen="CC", **dict(self.ctx, teaching_unit=tu.name))["colonnes"]
		self.assertEqual([c["field"] for c in cols["cc"]], ["cc:CC", "cctp"])
		self.assertEqual([c["field"] for c in cols["examen"]], ["examen", "examtp"])

	# ------------------------------------------------------------------ 4. rattrapage
	def _normale(self, etu, cc, examen, tu=None):
		self.saisir([{"student": etu.name, "valeurs": {"cc:CC": cc, "examen": examen}}], None, tu=tu)

	def test_rattrapage_reserve_aux_admissibles(self):
		self._normale(self.etu, 5, 5)         # matière 5/20, unité non validée
		self._normale(self.etu, 5, 5, self.tu2)
		self._normale(self.etu2, 15, 15)      # matière validée
		self._normale(self.etu2, 15, 15, self.tu2)
		ctx = dict(self.ctx)
		sn.enregistrer_rattrapage(rows=[{"student": self.etu.name, "note_examen_rattrapage": 14}], **ctx)
		rt = self.note(type_session=TYPE_RATTRAPAGE)
		self.assertTrue(rt.note_complete)
		self.assertEqual(rt.note_examen_active, 14)
		with self.assertRaises(frappe.ValidationError):
			sn.enregistrer_rattrapage(rows=[{"student": self.etu2.name, "note_examen_rattrapage": 18}], **ctx)
		lignes = sn.charger_data(type_dexamen="Rattrapage", **self.ctx)["lignes"]
		elig = {l["student"]: l["rattrapage"]["eligible"] for l in lignes}
		self.assertTrue(elig[self.etu.name])
		self.assertFalse(elig[self.etu2.name])

	def test_rattrapage_reprend_la_session_normale_et_ses_corrections(self):
		tu = make_teaching_unit(make_course(), self.ay, self.fos, self.niv, credits=2, type_ue="Avec TP")
		etu = make_student(self.fos, self.niv, "Licence")
		make_academic_reregistration(self.fos, "Licence 3", self.ay, [tu], student=etu)
		self.saisir([{"student": etu.name, "valeurs": {"cc:CC": 4, "cctp": 16, "examen": 2, "examtp": 12}}],
					None, tu=tu)
		ctx = dict(self.ctx, teaching_unit=tu.name)
		sn.enregistrer_rattrapage(rows=[{"student": etu.name, "note_examen_rattrapage": 10}], **ctx)
		rt = self.note(etu, tu, TYPE_RATTRAPAGE)
		self.assertEqual((rt.note_cctp, rt.note_examtp), (16, 12))
		self.assertTrue(rt.note_complete)
		# Correction de la note normale : la note de rattrapage suit.
		self.saisir([{"student": etu.name, "valeurs": {"cctp": 18}}], None, tu=tu)
		self.assertEqual(self.note(etu, tu, TYPE_RATTRAPAGE).note_cctp, 18)

	# ------------------------------------------------------------------ 5. sessions
	def test_session_choisie_et_pv_sans_creation(self):
		self._normale(self.etu, 10, 10)
		s1 = self.note().session_examen
		s2 = frappe.copy_doc(frappe.get_doc("Session Examen", s1))
		s2.insert(ignore_permissions=True)
		self.saisir([{"student": self.etu.name, "valeurs": {"cc:CC": 11, "examen": 11}}], None, session=s2.name)
		self.assertEqual(frappe.db.get_value("Session Examen Note", {"session_examen": s2.name, "student": self.etu.name},
											 "note_examen"), 11)
		self.assertEqual(frappe.db.get_value("Session Examen Note", {"session_examen": s1, "student": self.etu.name},
											 "note_examen"), 10)
		avant = frappe.db.count("Session Examen")
		sn._sessions_avec_choix(dict(self.ctx), None, "Examen normal")
		self.assertEqual(frappe.db.count("Session Examen"), avant, "un PV / export ne crée aucune session")

	# ------------------------------------------------------------------ 6. verrou
	def test_note_validee_verrouillee(self):
		self._normale(self.etu, 10, 10)
		doc = self.note()
		frappe.db.set_value("Session Examen Note", doc.name, "statut", "Validé")
		with self.assertRaises(frappe.ValidationError):
			self.saisir([{"student": self.etu.name, "valeurs": {"examen": 18}}], None)
		# Renvoyer la même valeur n'est pas une modification.
		self.saisir([{"student": self.etu.name, "valeurs": {"examen": 10}}], None)
