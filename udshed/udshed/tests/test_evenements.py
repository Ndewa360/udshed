# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Événements académiques : ciblage par filière/niveau, inscription et capacité des
étudiants, et blocage du planning pour les jours fériés."""

import frappe
from frappe.tests import IntegrationTestCase

from udshed.udshed.tests.outils_modules import exige_module
from frappe.utils import add_days, today

from udshed.api import evenements, evenements_gestion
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
)
from udshed.utils.planning_conflits import conflits


def _etudiant_connecte(student, user):
	frappe.db.set_value("Student", student.name, "utilisateur", user.name)
	frappe.set_user(user.name)


class TestEvenements(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.annee = make_academic_year("2026", "2027")
		# La classe d'un étudiant sans réinscription ne vaut que pour l'année courante des réglages.
		frappe.db.set_single_value("Udshed Setting", "current_year", cls.annee.name)
		cls.cal = make_calendar_planing()
		cls.cal.append("heure_planification", {"libelle": "Matin", "heure_de_debut": "08:00:00",
											   "heure_de_fin": "12:00:00"})
		cls.cal.save(ignore_permissions=True)
		cls.matin = cls.cal.heure_planification[-1].name
		cls.faculte = make_faculty()
		cls.filiere_a = make_field_of_study(cls.faculte, cls.cal, make_teacher())
		cls.niveau_a1 = make_level(cls.filiere_a, level="Licence 1", order=1)
		cls.niveau_a2 = make_level(cls.filiere_a, level="Licence 2", order=2)
		cls.filiere_b = make_field_of_study(cls.faculte, cls.cal, make_teacher())
		cls.niveau_b1 = make_level(cls.filiere_b, level="Licence 1", order=1)

	def tearDown(self):
		frappe.set_user("Administrator")

	def _evenement(self, **kw):
		defaut = {"doctype": "Evenement", "academic_year": self.annee.name, "type_evenement": "Conférence",
				  "titre": "Test", "date_debut": today(), "statut": "Planifié",
				  # L'occupation du planning est testée dans test_evenements_planning.py.
				  "occupe_planning": 0}
		filiere, niveau = kw.pop("filiere", None), kw.pop("niveau", None)
		if filiere:
			kw.update(portee="Classes choisies", publics=[{"filiere": filiere, "niveau": niveau}])
		return frappe.get_doc({**defaut, **kw}).insert(ignore_permissions=True)

	def _etudiant(self, filiere, niveau):
		student = make_student(filiere, niveau)
		user = make_user_with_role("Student")
		return student, user

	def _classe_unique(self):
		filiere = make_field_of_study(self.faculte, self.cal, make_teacher())
		niveau = make_level(filiere, level="Licence 1", order=1)
		return filiere, niveau

	# ------------------------------------------------------------------ ciblage
	def test_evenement_global_concerne_tous_les_etudiants(self):
		ev = self._evenement(type_evenement="Jour férié", titre="Fête nationale")
		student, user = self._etudiant(self.filiere_b, self.niveau_b1)
		_etudiant_connecte(student, user)
		noms = {e["name"] for e in evenements.a_venir()}
		self.assertIn(ev.name, noms)

	def test_evenement_cible_filiere_niveau_ne_concerne_que_cette_classe(self):
		ev = self._evenement(titre="Conférence IA", filiere=self.filiere_a.name, niveau=self.niveau_a1.name)
		etu_concerne, user_concerne = self._etudiant(self.filiere_a, self.niveau_a1)
		etu_autre_niveau, user_autre_niveau = self._etudiant(self.filiere_a, self.niveau_a2)
		etu_autre_filiere, user_autre_filiere = self._etudiant(self.filiere_b, self.niveau_b1)

		_etudiant_connecte(etu_concerne, user_concerne)
		self.assertIn(ev.name, {e["name"] for e in evenements.a_venir()})

		_etudiant_connecte(etu_autre_niveau, user_autre_niveau)
		self.assertNotIn(ev.name, {e["name"] for e in evenements.a_venir()})

		_etudiant_connecte(etu_autre_filiere, user_autre_filiere)
		self.assertNotIn(ev.name, {e["name"] for e in evenements.a_venir()})

	def test_evenement_passe_absent_de_la_liste(self):
		ev = self._evenement(titre="Sortie passée", date_debut=add_days(today(), -5))
		student, user = self._etudiant(self.filiere_b, self.niveau_b1)
		_etudiant_connecte(student, user)
		self.assertNotIn(ev.name, {e["name"] for e in evenements.a_venir()})

	# ------------------------------------------------------------------ inscription
	def test_inscription_puis_double_inscription_refusee(self):
		ev = self._evenement(titre="Sortie au musée", type_evenement="Sortie scolaire", inscription_requise=1)
		student, user = self._etudiant(self.filiere_b, self.niveau_b1)
		_etudiant_connecte(student, user)
		self.assertEqual(evenements.s_inscrire(ev.name)["statut"], "Inscrit")
		self.assertTrue(frappe.db.exists("Participation Evenement", {"evenement": ev.name, "student": student.name,
																	  "statut": "Inscrit"}))
		with self.assertRaises(frappe.ValidationError):
			evenements.s_inscrire(ev.name)

	def test_capacite_atteinte_puis_desistement_libere_une_place(self):
		ev = self._evenement(titre="Atelier limité", type_evenement="Conférence", inscription_requise=1, capacite=1)
		etu1, user1 = self._etudiant(self.filiere_b, self.niveau_b1)
		etu2, user2 = self._etudiant(self.filiere_b, self.niveau_b1)

		_etudiant_connecte(etu1, user1)
		evenements.s_inscrire(ev.name)

		_etudiant_connecte(etu2, user2)
		with self.assertRaises(frappe.ValidationError):
			evenements.s_inscrire(ev.name)
		etat = {e["name"]: e for e in evenements.a_venir()}[ev.name]
		self.assertTrue(etat["complet"])

		_etudiant_connecte(etu1, user1)
		evenements.se_desister(ev.name)

		_etudiant_connecte(etu2, user2)
		self.assertEqual(evenements.s_inscrire(ev.name)["statut"], "Inscrit")

	# ------------------------------------------------------------------ jour férié / planning
	@exige_module("planning")
	def test_jour_ferie_bloque_le_planning(self):
		jour = add_days(today(), 10)
		self._evenement(type_evenement="Jour férié", titre="Férié test", date_debut=jour)
		tu = make_teaching_unit(make_course(), self.annee, self.filiere_a, self.niveau_a1)
		self.assertIn("ferie", {c["type"] for c in conflits(tu.name, jour, self.matin)})

	def test_jour_ferie_dune_autre_filiere_ne_bloque_pas(self):
		jour = add_days(today(), 11)
		self._evenement(type_evenement="Jour férié", titre="Férié filière B", date_debut=jour,
						 filiere=self.filiere_b.name)
		tu = make_teaching_unit(make_course(), self.annee, self.filiere_a, self.niveau_a1)
		self.assertNotIn("ferie", {c["type"] for c in conflits(tu.name, jour, self.matin)})

	# ------------------------------------------------------------------ année / réinscription
	def test_classe_resolue_pour_l_annee_de_l_evenement(self):
		student, user = self._etudiant(self.filiere_a, self.niveau_a1)
		ue = make_teaching_unit(make_course(), self.annee, self.filiere_a, self.niveau_a2)
		make_academic_reregistration(self.filiere_a, "Licence 2", self.annee, [ue], student=student)
		ev_l2 = self._evenement(titre="Conférence L2", filiere=self.filiere_a.name, niveau=self.niveau_a2.name)
		ev_l1 = self._evenement(titre="Conférence L1", filiere=self.filiere_a.name, niveau=self.niveau_a1.name)
		annee_suivante = make_academic_year("2027", "2028")
		ev_autre_annee = self._evenement(
			titre="Conférence L2 année suivante", academic_year=annee_suivante.name,
			filiere=self.filiere_a.name, niveau=self.niveau_a2.name,
		)
		_etudiant_connecte(student, user)
		noms = {e["name"] for e in evenements.a_venir()}
		self.assertIn(ev_l2.name, noms)
		self.assertNotIn(ev_l1.name, noms)
		self.assertNotIn(ev_autre_annee.name, noms)

	# ------------------------------------------------------------------ validations
	def test_capacite_negative_refusee(self):
		with self.assertRaises(frappe.ValidationError):
			self._evenement(titre="Capacité invalide", inscription_requise=1, capacite=-1)

	def test_capacite_ne_descend_pas_sous_les_inscrits(self):
		ev = self._evenement(titre="Capacité révisée", inscription_requise=1, capacite=2)
		for _ in range(2):
			student, user = self._etudiant(self.filiere_b, self.niveau_b1)
			_etudiant_connecte(student, user)
			evenements.s_inscrire(ev.name)
		ev.reload()
		ev.capacite = 1
		with self.assertRaises(frappe.ValidationError):
			ev.save(ignore_permissions=True)

	def test_annulation_desiste_les_inscriptions_actives(self):
		ev = self._evenement(titre="Annulable", inscription_requise=1)
		student, user = self._etudiant(self.filiere_b, self.niveau_b1)
		_etudiant_connecte(student, user)
		evenements.s_inscrire(ev.name)
		ev.reload()
		ev.statut = "Annulé"
		ev.save(ignore_permissions=True)
		self.assertEqual(
			frappe.db.get_value(
				"Participation Evenement",
				{"evenement": ev.name, "student": student.name},
				"statut",
			),
			"Désisté",
		)

	# ------------------------------------------------------------------ gestion (personnel)
	def test_inscription_dune_classe_par_le_personnel(self):
		filiere, niveau = self._classe_unique()
		ev = self._evenement(titre="Sortie de classe", type_evenement="Sortie scolaire", inscription_requise=1,
							 filiere=filiere.name, niveau=niveau.name)
		etu1, _ = self._etudiant(filiere, niveau)
		etu2, _ = self._etudiant(filiere, niveau)
		autre, _ = self._etudiant(filiere, make_level(filiere, level="Licence 2", order=2))

		resultat = evenements_gestion.inscrire_classe(ev.name, filiere.name, niveau.name)

		self.assertEqual(resultat["inscrits"], 2)
		for etu in (etu1, etu2):
			self.assertTrue(frappe.db.exists("Participation Evenement",
											 {"evenement": ev.name, "student": etu.name, "statut": "Inscrit"}))
		self.assertFalse(frappe.db.exists("Participation Evenement", {"evenement": ev.name, "student": autre.name}))

	def test_inscription_classe_respecte_la_capacite(self):
		filiere, niveau = self._classe_unique()
		ev = self._evenement(titre="Atelier complet", inscription_requise=1, capacite=1,
							 filiere=filiere.name, niveau=niveau.name)
		self._etudiant(filiere, niveau)
		self._etudiant(filiere, niveau)
		with self.assertRaises(frappe.ValidationError):
			evenements_gestion.inscrire_classe(ev.name, filiere.name, niveau.name)

	def test_pointage_des_presences(self):
		filiere, niveau = self._classe_unique()
		ev = self._evenement(titre="Conférence pointée", inscription_requise=1,
							 filiere=filiere.name, niveau=niveau.name)
		etu1, _ = self._etudiant(filiere, niveau)
		etu2, _ = self._etudiant(filiere, niveau)
		evenements_gestion.inscrire_classe(ev.name, filiere.name, niveau.name)
		evenements_gestion.marquer_presences(ev.name, [
			{"student": etu1.name, "statut": "Présent"},
			{"student": etu2.name, "statut": "Absent"},
		])
		self.assertEqual(frappe.db.get_value("Participation Evenement",
											 {"evenement": ev.name, "student": etu1.name}, "statut"), "Présent")
		self.assertEqual(frappe.db.get_value("Participation Evenement",
											 {"evenement": ev.name, "student": etu2.name}, "statut"), "Absent")

	def test_liste_personnel_compte_les_inscrits(self):
		filiere, niveau = self._classe_unique()
		ev = self._evenement(titre="Conférence comptée", inscription_requise=1,
							 filiere=filiere.name, niveau=niveau.name)
		self._etudiant(filiere, niveau)
		self._etudiant(filiere, niveau)
		evenements_gestion.inscrire_classe(ev.name, filiere.name, niveau.name)
		ligne = next(e for e in evenements_gestion.liste(annee=self.annee.name)["evenements"] if e["name"] == ev.name)
		self.assertEqual(ligne["inscrits"], 2)

	def test_gestion_refusee_a_un_etudiant(self):
		student, user = self._etudiant(self.filiere_b, self.niveau_b1)
		frappe.set_user(user.name)
		with self.assertRaises(frappe.PermissionError):
			evenements_gestion.inscrire_classe("EVT-inexistant", self.filiere_b.name, self.niveau_b1.name)
