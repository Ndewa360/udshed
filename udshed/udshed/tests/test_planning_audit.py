# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Corrections de l'audit du module Planning : invariants, périmètre, dimanche,
intervenant par séance, chevauchement de créneaux et contexte utilisateur."""

from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.api import planning_calendar, planning_calendar_pdf, planning_period, user_data
from udshed.api.building import get_available_rooms
from udshed.perimetre_hooks import has_planning_item, query_planning_item
from udshed.udshed._fixture_factory import (
	make_academic_year,
	make_calendar_planing,
	make_course,
	make_faculty,
	make_field_of_study,
	make_level,
	make_teacher,
	make_teaching_unit,
	make_user_with_role,
)
from udshed.utils import jours_planning
from udshed.utils.planning_conflits import conflits, periodes_qui_se_chevauchent


class TestPlanningAudit(IntegrationTestCase):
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
		self.annee = make_academic_year("2026", "2027")
		self.cal = make_calendar_planing()
		matin = self.cal.append(
			"heure_planification", {"libelle": "Matin", "heure_de_debut": "08:00:00", "heure_de_fin": "12:00:00"}
		)
		self.cal.append(
			"heure_planification", {"libelle": "Soir", "heure_de_debut": "13:00:00", "heure_de_fin": "16:00:00"}
		)
		self.cal.save(ignore_permissions=True)
		self.matin = matin.name
		faculte = make_faculty()
		self.prof = make_teacher()
		self.filiere = make_field_of_study(faculte, self.cal, self.prof)
		self.niveau = make_level(self.filiere)
		self.cours1 = make_teaching_unit(make_course(), self.annee, self.filiere, self.niveau)
		self.cours2 = make_teaching_unit(make_course(), self.annee, self.filiere, self.niveau)
		for cours in (self.cours1, self.cours2):
			cours.append("table_enseignant", {"enseignant": self.prof.name, "type_de_cours": "Cours Magistral (CM)"})
			cours.save(ignore_permissions=True)

		self.dimanche(0)

	def tearDown(self):
		frappe.set_user("Administrator")

	def dimanche(self, inclus):
		frappe.db.set_single_value("Udshed Setting", "inclure_dimanche_planning", inclus)

	def seance(self, cours, jour="2026-11-02", period=None, **kw):
		doc = frappe.get_doc({
			"doctype": "Planning Item", "cours": cours.name, "type": "Cours Magistral (CM)",
			"date": jour, "period": period or self.matin, "academic_year": self.annee.name,
			"mode": "En présentiel", **kw,
		})
		return doc.insert(ignore_permissions=True)

	def _semaine(self):
		return planning_calendar.semaine_planning(
			self.annee.name, "2026-11-02", filiere=self.filiere.name, niveau=self.niveau.name
		)

	# ------------------------------------------------------------------ périodes
	def test_tri_periodes_sans_strptime(self):
		periodes = [
			{"name": "soir", "libelle": "Soir", "heure_de_debut": timedelta(hours=13),
			 "heure_de_fin": "16:00"},
			{"name": "matin", "libelle": "Matin", "heure_de_debut": timedelta(hours=8),
			 "heure_de_fin": "12:00:00"},
			{"name": "matin", "libelle": "Matin", "heure_de_debut": "08:00", "heure_de_fin": "12:00"},
		]
		self.assertEqual([p["name"] for p in planning_period.get_unique_sorted_period(periodes)],
						 ["matin", "soir"])

	def test_chevauchement_de_creneaux_detecte(self):
		milieu = self.cal.append(
			"heure_planification", {"libelle": "Milieu", "heure_de_debut": "10:00:00", "heure_de_fin": "11:00:00"}
		)
		self.cal.save(ignore_permissions=True)
		chevauchant = milieu.name
		self.assertIn(chevauchant, periodes_qui_se_chevauchent(self.matin))
		self.seance(self.cours1, period=self.matin)
		with self.assertRaises(frappe.ValidationError):
			self.seance(self.cours2, period=chevauchant)

	# ------------------------------------------------------------------ invariants
	def test_type_stage_respecte_l_ue(self):
		with self.assertRaises(frappe.ValidationError):
			self.seance(self.cours1, type="Stage")
		cours_stage = make_teaching_unit(make_course(), self.annee, self.filiere, self.niveau, est_un_stage=1)
		self.assertEqual(self.seance(cours_stage, type="Cours Magistral (CM)").type, "Stage")

	def test_seance_en_ligne_ne_bloque_aucune_salle(self):
		building = frappe.get_doc({
			"doctype": "Building", "code": "B-AUDIT", "batiment": "Bâtiment audit",
		}).insert(ignore_permissions=True)
		room = building.append("salle", {"code": "S-AUDIT", "etage": "Rez-de-chaussé",
										  "type_de_salle": "Salle de cours"})
		building.save(ignore_permissions=True)
		doc = self.seance(self.cours1, mode="En ligne", batiment=building.name, salle=room.name)
		self.assertIsNone(doc.salle)
		self.assertIsNone(doc.batiment)
		# Valeur résiduelle en base (données antérieures au nettoyage) : ignorée.
		frappe.db.set_value("Planning Item", doc.name, {"salle": room.name, "batiment": building.name})
		dispos = get_available_rooms("2026-11-02", self.matin, building=building.name)
		self.assertTrue(dispos["buildings"][0]["rooms"][0]["available"])
		self.assertNotIn("salle", {c["type"] for c in conflits(
			self.cours2.name, "2026-11-03", self.matin, salle=room.name)})

	# ------------------------------------------------------------------ séance / enseignant
	def test_intervenant_de_la_seance_remplace_celui_de_l_ue(self):
		remplacant = make_teacher()
		doc = self.seance(self.cours1, enseignant=remplacant.name)
		self.assertEqual(doc.enseignant, remplacant.name)
		ligne = next(r for r in self._semaine() if r["name"] == doc.name)
		self.assertEqual(ligne["enseignant_id"], remplacant.name)
		self.assertIn("enseignant", {c["type"] for c in conflits(
			self.cours2.name, "2026-11-02", self.matin, enseignant=remplacant.name)})

	def test_dimanche_inclus_est_dans_la_semaine(self):
		self.dimanche(1)
		doc = self.seance(self.cours1, jour="2026-11-08")
		self.assertIn(doc.name, {r["name"] for r in self._semaine()})
		self.assertEqual(jours_planning.libelles()[-1], "Dimanche")
		self.assertEqual(str(jours_planning.fin_semaine("2026-11-02")), "2026-11-08")

	def test_dimanche_exclu_par_defaut(self):
		self.assertEqual(jours_planning.libelles()[-1], "Samedi")
		self.assertEqual(str(jours_planning.fin_semaine("2026-11-02")), "2026-11-07")
		with self.assertRaisesRegex(frappe.ValidationError, "dimanche"):
			self.seance(self.cours1, jour="2026-11-08")
		samedi = self.seance(self.cours1, jour="2026-11-07")
		self.assertIn(samedi.name, {r["name"] for r in self._semaine()})
		samedi.date = "2026-11-08"  # déplacer une séance vers un dimanche est refusé aussi
		with self.assertRaisesRegex(frappe.ValidationError, "dimanche"):
			samedi.save(ignore_permissions=True)

	def test_seance_existante_le_dimanche_reste_annulable(self):
		self.dimanche(1)
		doc = self.seance(self.cours1, jour="2026-11-08")
		self.dimanche(0)
		doc.reload()
		doc.status = "Annulée"
		doc.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Planning Item", doc.name, "status"), "Annulée")

	def test_retirer_le_dimanche_signale_les_seances_masquees(self):
		self.dimanche(1)
		jour = frappe.utils.getdate()
		prochain = frappe.utils.add_days(jour, (6 - jour.weekday()) or 7)
		self.seance(self.cours1, jour=str(prochain))
		self.assertGreaterEqual(jours_planning.seances_dimanche_a_venir(), 1)
		reglages = frappe.get_single("Udshed Setting")
		reglages.inclure_dimanche_planning = 0
		with patch("udshed.udshed.doctype.udshed_setting.udshed_setting.frappe.msgprint") as message:
			reglages.load_doc_before_save()
			reglages._signaler_dimanches_masques()
		self.assertTrue(message.called)

	def test_pdf_suit_le_reglage_du_dimanche(self):
		"""Modèle de document et gabarit de secours : mêmes jours que le calendrier."""
		filtres = {"academic_year": self.annee.name, "week_start": "2026-11-02", "filiere": self.filiere.name,
				   "niveau": self.niveau.name, "faculty": self.filiere.faculte}
		for inclus in (0, 1):
			self.dimanche(inclus)
			with patch("udshed.utils.documents.pdf", return_value=None) as modele, \
					patch("udshed.api.planning_calendar_pdf._pdf", side_effect=lambda html: html):
				html, nom, _items, _debut, fin = planning_calendar_pdf.generate_planning_pdf(filtres)
			titres = [c["titre"] for c in modele.call_args[0][1]["tableaux"]["planning"]["colonnes"]]
			self.assertEqual("Dimanche" in titres, bool(inclus))
			self.assertEqual("<th>Dimanche</th>" in html, bool(inclus))
			self.assertIn("<th>Samedi</th>", html)
			self.assertEqual(str(fin), "2026-11-08" if inclus else "2026-11-07")

	# ------------------------------------------------------------------ périmètre / contexte
	def test_perimetre_sur_les_seances(self):
		user = make_user_with_role("Teacher")
		frappe.db.set_value("Teacher", self.prof.name, "user", user.name)
		doc = self.seance(self.cours1)
		self.assertIn(self.cours1.name, query_planning_item(user.name))
		self.assertTrue(has_planning_item(doc, user=user.name))
		hors = make_teaching_unit(make_course(), self.annee, self.filiere, self.niveau)
		self.assertFalse(has_planning_item(frappe._dict({"cours": hors.name}), user=user.name))

	def test_contexte_utilisateur_avec_le_champ_user_de_teacher(self):
		user = make_user_with_role("Teacher")
		frappe.db.set_value("Teacher", self.prof.name, "user", user.name)
		frappe.set_user(user.name)
		contexte = user_data.get_user_context()
		enseignant = next((c for c in contexte if c["role"] == "Teacher"), None)
		self.assertIsNotNone(enseignant)
		self.assertEqual(enseignant["teacher"], self.prof.name)
