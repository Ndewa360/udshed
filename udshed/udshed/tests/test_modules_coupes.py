# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Modules coupés (udshed/licence/acces.py, udshed/modules.py) : menus, accès, automatismes.

Un module est « coupé » en simulant la liste des modules actifs ; les données ne sont jamais touchées.
"""

import json
from contextlib import contextmanager
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed import modules
from udshed.licence import acces
from udshed.licence.acces import ModuleInactif


@contextmanager
def sans(*coupes):
	actifs = [m for m in modules.TOUS if m not in coupes]
	with patch("udshed.modules.modules_actifs", return_value=actifs):
		yield


class TestModulesCoupes(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		# Ces tests simulent eux-mêmes leurs coupures : la coupure de toute la suite
		# (UDSHED_MODULES_COUPES) ne doit pas s'y ajouter.
		cls.patch_coupes = patch("udshed.modules.modules_coupes_en_test", return_value=set())
		cls.patch_coupes.start()
		cls.addClassCleanup(cls.patch_coupes.stop)

	# ------------------------------------------------------------ registre
	def test_tous_actifs_par_defaut(self):
		with sans():
			self.assertTrue(modules.tous_actifs())
			self.assertEqual(modules.reglages_masques(), [])
			acces.verifier_chemin("/api/method/udshed.utils.frais.mes_frais", {})

	def test_prerequis_et_exigences(self):
		# Partenariats et Pilotage exigent le Planning : sans lui, ils restent coupés.
		with patch("udshed.licence.modules_autorises", return_value=["pilotage", "partenariats"]):
			self.assertEqual(modules.modules_actifs(), [])
		with patch("udshed.licence.modules_autorises", return_value=["planning", "pilotage"]):
			self.assertEqual(modules.modules_actifs(), ["planning", "pilotage"])
			# L'Insight financier lit les finances, absentes ici.
			self.assertFalse(modules.disponible("pilotage", "insight-financier"))
			self.assertTrue(modules.disponible("pilotage", "insight-academique"))
			self.assertFalse(modules.disponible("pilotage", "udshed.udshed.page.insight_financier.insight_financier.x"))

	def test_registre_complet(self):
		from udshed.notifications.catalogue import CATALOGUE

		champs = {f.fieldname for f in frappe.get_meta("Udshed Setting").fields}
		for code, m in modules.MODULES.items():
			for c in m["notifications"]:
				self.assertIn(c, CATALOGUE, f"{code}: règle {c}")
			for c in m["reglages"]:
				self.assertIn(c, champs, f"{code}: réglage {c}")

	# ------------------------------------------------------------ accès
	def test_fonctions_refusees(self):
		with sans("finances"):
			with self.assertRaisesRegex(ModuleInactif, "Finances étudiantes"):
				acces.verifier_chemin("/api/method/udshed.utils.frais.mes_frais", {})
			acces.verifier_chemin("/api/method/udshed.api.actes.mes_documents", {})
		with sans("admission"):
			with self.assertRaises(ModuleInactif):
				acces.verifier_chemin("/api/method/udshed.api.concours_gestion.lister", {})
			with self.assertRaises(ModuleInactif):
				acces.verifier_chemin("/api/method/udshed.api.inscription.enregistrer_inscription", {})
			# La liste des inscriptions (même fichier) appartient au socle.
			acces.verifier_chemin("/api/method/udshed.api.inscription.get_liste_inscriptions", {})
		with sans("planning"):
			with self.assertRaises(ModuleInactif):
				acces.verifier_chemin("/api/method/udshed.api.consultation.mon_planning", {})
			acces.verifier_chemin("/api/method/udshed.api.consultation.ma_grille", {})

	def test_doctypes_refuses(self):
		with sans("finances"):
			with self.assertRaises(ModuleInactif):
				acces.verifier_chemin("/api/resource/Frais%20Scolarite", {})
			with self.assertRaises(ModuleInactif):
				acces.verifier_chemin("/api/v2/document/Paiement Etudiant/X", {})
			with self.assertRaises(ModuleInactif):
				acces.verifier_chemin("/api/method/frappe.client.get_list", {"doctype": "Echeance Etudiant"})
			with self.assertRaises(ModuleInactif):
				acces.verifier_chemin("/api/method/frappe.desk.form.save.savedocs",
									  {"doc": json.dumps({"doctype": "Ticket Paiement", "name": "x"})})
			with self.assertRaises(ModuleInactif):
				acces.verifier_chemin("/api/method/frappe.desk.search.search_link", {"doctype": "Moyen Paiement"})
			acces.verifier_chemin("/api/method/frappe.client.get_list", {"doctype": "Student"})
			acces.verifier_chemin("/api/resource/Student", {})

	def test_pages_refusees(self):
		with sans("planning"):
			with self.assertRaises(ModuleInactif):
				acces.verifier_chemin("/api/method/frappe.desk.desk_page.getpage", {"name": "planning-academique"})
			acces.verifier_chemin("/api/method/frappe.desk.desk_page.getpage", {"name": "grille-denseignement"})
		with sans("finances"):
			with self.assertRaises(ModuleInactif):
				acces.verifier_chemin("/api/method/frappe.desk.desk_page.getpage", {"name": "insight-financier"})
			acces.verifier_chemin("/api/method/frappe.desk.desk_page.getpage", {"name": "insight-academique"})

	def test_pages_web_refusees(self):
		with sans("admission"):
			for route in ("/candidature/new", "/mon-dossier", "/inscription-form"):
				with self.assertRaises(ModuleInactif, msg=route):
					acces.verifier_chemin(route, {})
			acces.verifier_chemin("/", {})
			acces.verifier_chemin("/babillard", {})
			acces.verifier_chemin("/desk/accueil-udshed", {})

	# ------------------------------------------------------------ menus
	def boot(self):
		from frappe.boot import get_bootinfo

		return get_bootinfo()

	def test_menus_filtres(self):
		with sans("finances", "planning"):
			b = self.boot()
			acces.filtrer_boot(b)
			self.assertNotIn("Finances étudiantes", b.module_sidebars)
			planning = b.module_sidebars["Planning académique"]
			liens = [i.get("link_to") for i in planning["items"] if i.get("type") == "Link"]
			self.assertNotIn("planning-academique", liens)
			self.assertNotIn("Materiel Pedagogique", liens)
			self.assertIn("grille-denseignement", liens)
			self.assertIn("Building", liens)
			dock = [e.get("link_to") for a in b.app_data if a.get("app_name") == "udshed" for e in a.get("dock") or []]
			self.assertNotIn("Finances étudiantes", dock)
			self.assertIn("Planning académique", dock)
			insight = [i.get("link_to") for i in (b.module_sidebars.get("Insight") or {}).get("items", [])]
			self.assertNotIn("insight-financier", insight)

	def test_section_vide_retiree(self):
		items = [
			{"type": "Section Break", "label": "A", "child": 0},
			{"type": "Link", "link_type": "DocType", "link_to": "Frais Scolarite", "child": 1},
			{"type": "Section Break", "label": "B", "child": 0},
			{"type": "Link", "link_type": "DocType", "link_to": "Student", "child": 1},
		]
		res = acces.filtrer_entrees(items, {"Frais Scolarite": "finances"})
		self.assertEqual([i.get("label") or i.get("link_to") for i in res], ["B", "Student"])

	def test_menus_intacts_avec_tous_les_modules(self):
		with sans():
			b = self.boot()
			avant = json.dumps(b.module_sidebars, sort_keys=True, default=str)
			acces.filtrer_boot(b)
			self.assertEqual(json.dumps(b.module_sidebars, sort_keys=True, default=str), avant)

	# ------------------------------------------------------------ automatismes
	def test_appels_facultatifs(self):
		from udshed.notifications import taches
		from udshed.utils import evenements, frais

		with sans("finances", "planning", "pilotage"):
			# Sans Finances : aucun blocage pour impayés, aucune échéance créée.
			self.assertIsNone(frais.exiger_aucun_blocage("ETUDIANT-INEXISTANT", "Essai"))
			self.assertEqual(frais.generer_echeances("ETUDIANT-INEXISTANT", "2026-2027"), [])
			self.assertEqual(frais.mettre_a_jour_retards(), 0)
			self.assertEqual(evenements.bloquants("2026-11-02", "inexistante"), [])
			self.assertIsNone(taches.resumes_direction())
			self.assertIsNone(taches.planning_hebdomadaire())

	def test_notifications_d_un_module_coupe(self):
		from udshed.notifications import emettre, synchroniser_catalogue

		synchroniser_catalogue()
		with sans("finances"), patch("udshed.notifications._resoudre", return_value=[]) as resoudre:
			self.assertEqual(emettre("paiement_recu", ["Administrator"], "Essai"), 0)
			resoudre.assert_not_called()
			emettre("acte_decision", ["Administrator"], "Essai")
			resoudre.assert_called_once()

	def test_attentes_d_un_module_coupe(self):
		from udshed.notifications import attentes

		a_finances = attentes._attente("moratoire_demande", "G", "T", None, ["Administrator"], "2026-01-01", "/")
		a_socle = attentes._attente("acte_demande", "G", "T", None, ["Administrator"], "2026-01-01", "/")
		with patch.object(attentes, "FOURNISSEURS", [lambda: [a_finances, a_socle]]):
			with sans("finances"):
				self.assertEqual([a.code for a in attentes.toutes()], ["acte_demande"])
			with sans():
				self.assertEqual(len(attentes.toutes()), 2)

	def test_reglages_masques(self):
		with sans("finances", "stages"):
			masques = modules.reglages_masques()
			self.assertIn("section_frais", masques)
			self.assertIn("section_stages", masques)
			self.assertNotIn("section_planning_affichage", masques)

	def test_accueil_public_sans_admission(self):
		from udshed.utils.campagne import infos_publiques

		with sans("admission"):
			infos = infos_publiques()
			self.assertFalse(infos["admission"])
			self.assertIsNone(infos["campagne"])
		with sans():
			self.assertTrue(infos_publiques()["admission"])
