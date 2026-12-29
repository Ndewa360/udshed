# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Navigation du desk (Frappe 16.6x) : chaque rôle ne voit que ses barres latérales.

Les barres (DocType « Sidebar ») n'ont pas de rôles : une entrée n'apparaît que si
l'utilisateur peut l'ouvrir. Ce test fige donc le résultat des droits par rôle.
"""

import json
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.udshed._fixture_factory import suppress_commits
from udshed.utils.navigation import BARRES, matrice_visibilite

(ADMISSIONS, EXAMENS, PLANNING, INSIGHT, CONFIGURATION, ETUDIANT, PARTENARIATS, ESPACE_ENSEIGNANT, ACCUEIL,
 MA_FACULTE, DIRECTION, FINANCES, STAGES) = BARRES
PERSONNEL = {ADMISSIONS, EXAMENS, PLANNING, INSIGHT, CONFIGURATION}

ATTENDU = {
	"System Manager": PERSONNEL | {PARTENARIATS, DIRECTION, FINANCES, STAGES},
	# Configuration : « Modèles de documents » (actes des étudiants). Stages : consultation des stages.
	# Planning académique : « Matériel pédagogique » (géré par la scolarité).
	"Registration Manager": {ADMISSIONS, EXAMENS, CONFIGURATION, FINANCES, STAGES, PLANNING},
	"Agent de scolarité": {ADMISSIONS, EXAMENS, CONFIGURATION, FINANCES, STAGES, PLANNING},
	# Coordonnateur : ses classes (examens, planning, stages) ; plus d'admission ni d'inscription (utils/acces.py).
	# Partenariats : vérification des heures des états de vacation.
	"Coordonateur": (PERSONNEL - {ADMISSIONS}) | {STAGES, PARTENARIATS},
	"Responsable Diplomation": {ADMISSIONS, EXAMENS, CONFIGURATION},
	"Comptable": {ADMISSIONS, EXAMENS, INSIGHT, PARTENARIATS, FINANCES},
	# Stages : la barre apparaît, son contenu reste vide tant que le réglage « planning_gere_stages » est décoché.
	"Planning Manager": {EXAMENS, PLANNING, INSIGHT, STAGES},
	"Teacher": {EXAMENS, PLANNING, INSIGHT, ESPACE_ENSEIGNANT},
	"Correcteur": {EXAMENS},
	"Student": {ETUDIANT},
	# Planning académique : « Enseignants » (fiches des enseignants).
	"Responsable des partenariats": {PARTENARIATS, CONFIGURATION, PLANNING},
	# Stages de ses classes ; fiches (actes) ; enseignants (encadrants) ; années et filières.
	"Responsable des stages": {STAGES, ADMISSIONS, PLANNING, CONFIGURATION},
	# Direction : son tableau de bord ; consultation des inscriptions, examens et délibérations ; enseignants.
	# Partenariats : validation des états de vacation, signature des attestations (VD).
	"Doyen": {MA_FACULTE, ADMISSIONS, EXAMENS, PLANNING, STAGES, PARTENARIATS},
	"Vice-Doyen": {MA_FACULTE, ADMISSIONS, EXAMENS, PLANNING, STAGES, PARTENARIATS},
	"Directeur des Affaires Académiques": {DIRECTION, ADMISSIONS, EXAMENS, PLANNING, FINANCES, CONFIGURATION, STAGES,
										   PARTENARIATS},
}

APP = Path(frappe.get_app_path("udshed"))


class TestNavigation(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls._sans_limite = patch("frappe.core.doctype.user.user.throttle_user_creation")
		cls._sans_limite.start()
		frappe.set_user("Administrator")
		with suppress_commits():
			cls.matrice = matrice_visibilite()

	@classmethod
	def tearDownClass(cls):
		cls._sans_limite.stop()
		super().tearDownClass()

	def test_barres_par_role(self):
		for role, barres in ATTENDU.items():
			with self.subTest(role=role):
				# Tout le personnel a l'accueil ; l'étudiant arrive directement dans son espace.
				attendu = barres if role == "Student" else barres | {ACCUEIL}
				self.assertEqual(set(self.matrice[role]), attendu)

	def test_arrivee_apres_connexion(self):
		from udshed import hooks

		for role in ATTENDU:
			with self.subTest(role=role):
				attendu = "/app/mon-espace-etudiant" if role == "Student" else "/desk/accueil-udshed"
				self.assertEqual(hooks.role_home_page.get(role), attendu)

	def test_etudiant_ne_voit_que_son_espace(self):
		self.assertEqual(self.matrice["Student"], {ETUDIANT: ["Mon espace", "Ma réinscription"]})

	def test_enseignant_sans_reglages_ni_admissions(self):
		teacher = self.matrice["Teacher"]
		self.assertIn("Saisie des notes", teacher[EXAMENS])
		self.assertIn("Grille d'enseignement", teacher[PLANNING])
		# Insight financier : l'enseignant n'y voit que sa propre rémunération (vue « enseignant »).
		self.assertIn("Insight financier", teacher[INSIGHT])
		self.assertNotIn("Délibérations du jury", teacher[EXAMENS])
		# Matrice des droits : pas de PV des autres classes, de relevés, d'anonymat ni d'admission.
		for entree in ("Procès-verbal récapitulatif", "Admis au rattrapage (par matière)", "Relevé d'un étudiant",
					   "Anonymat des copies"):
			self.assertNotIn(entree, teacher[EXAMENS])
		self.assertNotIn(ADMISSIONS, teacher)

	def test_roles_metier_ont_leurs_ecrans(self):
		self.assertIn("Éditeur de modèles", self.matrice["Responsable Diplomation"][CONFIGURATION])
		self.assertIn("Éditeur de modèles", self.matrice["Responsable des partenariats"][CONFIGURATION])
		self.assertIn("Tableau des enseignants", self.matrice["Responsable des partenariats"][PARTENARIATS])
		self.assertEqual(self.matrice["Teacher"][ESPACE_ENSEIGNANT],
						 ["Mes documents", "Avis sur les candidatures", "Requêtes et conseils"])
		self.assertIn("Sessions de réinscription", self.matrice["Registration Manager"][ADMISSIONS])
		self.assertIn("Rapports de réinscription", self.matrice["Registration Manager"][ADMISSIONS])
		self.assertIn("Planning", self.matrice["Planning Manager"][PLANNING])
		self.assertIn("Enseignants", self.matrice["Planning Manager"][PLANNING])

	def test_barres_livrees_coherentes(self):
		"""Aucun lien URL (visible par tous, Frappe ne les filtre pas) et des cibles qui existent."""
		titres = set()
		for fichier in (APP / "udshed" / "sidebar").glob("*/*.json"):
			barre = json.loads(fichier.read_text(encoding="utf-8"))
			titres.add(barre["title"])
			for item in barre["items"]:
				if item["type"] != "Link":
					continue
				with self.subTest(barre=barre["title"], entree=item["label"]):
					self.assertIn(item["link_type"], ("DocType", "Page", "Report"))
					self.assertTrue(frappe.db.exists(item["link_type"], item["link_to"]))
		self.assertEqual(titres, set(BARRES))

		dock = json.loads((APP / "dock" / "udshed" / "udshed.json").read_text(encoding="utf-8"))
		self.assertEqual(sorted(i["link_to"] for i in dock["items"]), sorted(BARRES))
		self.assertEqual(dock["items"][0]["link_to"], ACCUEIL)  # la tuile Udshed mène à l'accueil
		self.assertTrue(all(i["link_type"] == "Sidebar" for i in dock["items"]))

	def test_etudiant_sans_acces_aux_dossiers_du_personnel(self):
		for doctype in ("Inscription Academique", "Academic Reregistration", "Acte Academique",
						"Requete Etudiant", "Session Reinscription", "Course", "Field of study"):
			with self.subTest(doctype=doctype):
				self.assertFalse(frappe.permissions.has_permission(
					doctype, "read", user=self._utilisateur("Student"), print_logs=False))

	def test_enseignant_selection_seule_sur_les_referentiels(self):
		user = self._utilisateur("Teacher")
		for doctype in ("Academic Year", "Faculty", "Field of study", "Teaching Unit Value"):
			with self.subTest(doctype=doctype):
				self.assertTrue(frappe.permissions.has_permission(doctype, "select", user=user, print_logs=False))
				self.assertFalse(frappe.permissions.has_permission(doctype, "read", user=user, print_logs=False))
		self.assertFalse(frappe.permissions.has_permission("Udshed Setting", "read", user=user, print_logs=False))

	def test_rapports_du_menu_utilisables(self):
		"""Un rapport présent dans le menu d'un rôle s'ouvre sans « You don't have permission to get a report »."""
		rapports = {}
		for fichier in (APP / "udshed" / "sidebar").glob("*/*.json"):
			barre = json.loads(fichier.read_text(encoding="utf-8"))
			for item in barre["items"]:
				if item.get("link_type") == "Report" and item["type"] == "Link":
					rapports[(barre["title"], item["label"])] = item["link_to"]
		for role in ATTENDU:
			user = self._utilisateur(role)
			for (barre, libelle), rapport in rapports.items():
				if libelle not in self.matrice[role].get(barre, []):
					continue
				ref = frappe.db.get_value("Report", rapport, "ref_doctype")
				with self.subTest(role=role, rapport=rapport):
					self.assertTrue(frappe.permissions.has_permission(ref, "report", user=user, print_logs=False))

	def test_personnel_selectionne_les_referentiels(self):
		"""Les listes sont filtrées sur l'année de la session : tout le personnel doit pouvoir la sélectionner."""
		for role in ATTENDU:
			if role == "Student":
				continue
			user = self._utilisateur(role)
			for doctype in ("Academic Year", "Faculty", "Field of study"):
				with self.subTest(role=role, doctype=doctype):
					self.assertTrue(frappe.permissions.has_permission(doctype, "select", user=user, print_logs=False))

	def _utilisateur(self, role):
		# Index du rôle : une adresse valide même pour « Agent de scolarité » (accent).
		email = f"nav-{list(ATTENDU).index(role)}@udshed.invalid"
		if not frappe.db.exists("User", email):
			with suppress_commits():
				frappe.get_doc({"doctype": "User", "email": email, "first_name": f"Nav {role}",
								"send_welcome_email": 0, "roles": [{"role": role}]}).insert(ignore_permissions=True)
		return email
