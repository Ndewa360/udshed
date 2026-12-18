# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Licence d'Udshed (udshed/licence) et registre des modules (udshed/modules.py).

Les clés sont signées avec une paire temporaire, créée pour ces tests : les vraies clés
publiques ne servent pas ici.
"""

import datetime
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate

import udshed.licence as licence
from udshed import modules
from udshed.licence import garde, signature, taches, verification
from udshed.licence.verification import CleInvalide

J0 = datetime.date(2027, 6, 30)


def jour(n):
	return J0 + datetime.timedelta(days=n)


class TestLicence(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.secrete_prod, _ = cls._paire()
		cls.secrete_dev, _ = cls._paire()
		cls.cles = {"production": signature.publique_de(cls.secrete_prod),
					"developpement": signature.publique_de(cls.secrete_dev)}
		cls.patch_cles = patch.dict(verification.CLES_PUBLIQUES, cls.cles)
		cls.patch_cles.start()
		cls.addClassCleanup(cls.patch_cles.stop)
		# Ces tests éprouvent la clé elle-même : la coupure de modules propre aux tests
		# (UDSHED_MODULES_COUPES) ne doit pas s'y ajouter.
		cls.patch_coupes = patch("udshed.modules.modules_coupes_en_test", return_value=set())
		cls.patch_coupes.start()
		cls.addClassCleanup(cls.patch_coupes.stop)

	@staticmethod
	def _paire():
		from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

		k = Ed25519PrivateKey.generate()
		return k, signature.publique_de(k)

	def setUp(self):
		licence.invalider()

	def tearDown(self):
		frappe.db.rollback()
		licence.invalider()
		garde.retirer()

	def cle(self, **kw):
		args = dict(client="Université Test", domaines=[frappe.local.site], modules=list(modules.TOUS),
					type_cle="production", echeance=J0)
		args.update(kw)
		secrete = args.pop("secrete", self.secrete_dev if args["type_cle"] == "developpement" else self.secrete_prod)
		return signature.signer(secrete, **args)

	# ------------------------------------------------------------ vérification
	def test_cle_valide(self):
		d = licence.analyser(self.cle(numero="UD-1"))
		self.assertEqual(d["client"], "Université Test")
		self.assertEqual(d["numero"], "UD-1")
		self.assertEqual(d["echeance"], J0)

	def test_cle_falsifiee(self):
		cle = self.cle(modules=["admission"])
		prefixe, contenu, sig = cle.split(".")
		import json

		donnees = json.loads(verification.b64_decoder(contenu))
		donnees["modules"] = list(modules.TOUS)
		faux = verification.b64_encoder(json.dumps(donnees).encode())
		with self.assertRaisesRegex(CleInvalide, "signature"):
			verification.lire(f"{prefixe}.{faux}.{sig}")
		with self.assertRaises(CleInvalide):
			verification.lire("n'importe quoi")
		with self.assertRaises(CleInvalide):
			verification.lire(cle[:-4] + "AAAA")

	def test_cle_signee_par_un_inconnu(self):
		autre, _ = self._paire()
		with self.assertRaisesRegex(CleInvalide, "signature"):
			verification.lire(self.cle(secrete=autre))

	def test_cle_de_developpement_signee_par_la_cle_de_production(self):
		with self.assertRaisesRegex(CleInvalide, "signature"):
			verification.lire(self.cle(type_cle="developpement", secrete=self.secrete_prod))

	def test_pas_de_cle_publique(self):
		with patch.dict(verification.CLES_PUBLIQUES, {"production": None}):
			with self.assertRaisesRegex(CleInvalide, "aucune clé publique"):
				verification.lire(self.cle())

	def test_mauvais_domaine(self):
		cle = self.cle(domaines=["scolarite.univ-x.cm"])
		with self.assertRaisesRegex(CleInvalide, "domaine"):
			licence.analyser(cle)
		self.assertTrue(licence.analyser(cle, hotes=["https://Scolarite.Univ-X.cm:443/app"]))

	def test_domaine_generique(self):
		d = verification.lire(self.cle(domaines=["*.univ-x.cm"]))
		self.assertTrue(verification.domaine_autorise(d, ["scolarite.univ-x.cm"]))
		self.assertFalse(verification.domaine_autorise(d, ["univ-x.cm"]))
		self.assertFalse(verification.domaine_autorise(d, ["scolarite.univ-x.cm.pirate.com"]))

	def test_cle_de_developpement_sur_un_vrai_domaine(self):
		cle = self.cle(type_cle="developpement", domaines=["scolarite.univ-x.cm", "*.localhost"])
		with self.assertRaisesRegex(CleInvalide, "site local"):
			licence.analyser(cle, hotes=["scolarite.univ-x.cm"])
		self.assertTrue(licence.analyser(cle, hotes=["udm.localhost"]))
		self.assertTrue(verification.est_hote_developpement("127.0.0.1:8000"))
		self.assertFalse(verification.est_hote_developpement("localhost.univ-x.cm"))

	# ------------------------------------------------------------ calendrier
	def statut(self, n, cle=None, premiere_absence=None):
		cle = self.cle() if cle is None else cle
		return licence.calculer(aujourdhui=jour(n), cle=cle or None, premiere_absence=premiere_absence,
								lire_site=False)

	def test_calendrier_de_l_echeance(self):
		cle = self.cle()
		attendus = {-31: "valide", -30: "rappel", -1: "rappel", 0: "grace", 29: "grace", 30: "lecture_seule"}
		for n, statut in attendus.items():
			e = self.statut(n, cle)
			self.assertEqual(e.statut, statut, n)
			self.assertEqual(e.cause, "expiree" if n >= 0 else None, n)
		self.assertIn("lecture seule", self.statut(30, cle).message)
		self.assertIn("dans 30 jours", self.statut(-30, cle).message)
		self.assertEqual(self.statut(5, cle).fin_grace, jour(30).isoformat())

	def test_licence_illimitee(self):
		e = self.statut(5000, self.cle(echeance=None))
		self.assertEqual(e.statut, "valide")
		self.assertEqual(e.message, "")

	def test_sans_cle_grace_puis_lecture_seule(self):
		for n, statut in {0: "grace", 29: "grace", 30: "lecture_seule"}.items():
			e = self.statut(n, cle="", premiere_absence=J0)
			self.assertEqual((e.statut, e.cause), (statut, "absente"), n)
			self.assertEqual(e.modules, list(modules.TOUS))
		# Absence pas encore constatée : la grâce commence aujourd'hui.
		self.assertEqual(self.statut(400, cle="").statut, "grace")

	def test_cle_invalide_suit_le_meme_calendrier(self):
		e = self.statut(10, cle=self.cle(domaines=["ailleurs.cm"]), premiere_absence=J0)
		self.assertEqual((e.statut, e.cause), ("grace", "invalide"))
		self.assertIn("domaine", e.message)

	def test_filigrane(self):
		self.assertTrue(self.statut(-100, self.cle(sans_filigrane=True)).sans_filigrane)
		self.assertFalse(self.statut(-100, self.cle()).sans_filigrane)
		self.assertFalse(self.statut(30, self.cle(sans_filigrane=True)).sans_filigrane)

	# ------------------------------------------------------------ site
	def test_installation_et_modules(self):
		cle = self.cle(modules=["admission", "partenariats"], echeance=getdate() + datetime.timedelta(400))
		e = licence.installer(cle)
		self.assertEqual(e.statut, "valide")
		self.assertNotIn(cle, frappe.db.get_single_value("Licence Udshed", "cle_chiffree"))
		self.assertEqual(licence.cle_enregistree(), (cle, False))
		self.assertTrue(modules.module_actif("socle"))
		self.assertTrue(modules.module_actif("admission"))
		# Partenariats exige le Planning, absent de la clé.
		self.assertFalse(modules.module_actif("partenariats"))
		self.assertFalse(modules.module_actif("finances"))
		self.assertEqual(modules.modules_actifs(), ["admission"])

	def test_installation_refusee(self):
		avant = frappe.db.get_single_value("Licence Udshed", "cle_chiffree")
		with self.assertRaises(CleInvalide):
			licence.installer(self.cle(domaines=["ailleurs.cm"]))
		self.assertEqual(frappe.db.get_single_value("Licence Udshed", "cle_chiffree"), avant)

	def test_api_reservee_aux_administrateurs(self):
		from udshed.licence import api

		frappe.set_user("Guest")
		try:
			with self.assertRaises(frappe.PermissionError):
				api.installer(self.cle())
			public = api.etat_public()
			self.assertEqual(set(public), {"statut", "message"})
		finally:
			frappe.set_user("Administrator")

	def test_premiere_absence(self):
		frappe.db.set_single_value("Licence Udshed", {"cle_chiffree": None, "premiere_absence": None})
		licence.assurer_premiere_absence()
		self.assertEqual(licence.premiere_absence_enregistree(), getdate())
		licence.installer(self.cle(echeance=None))
		self.assertIsNone(licence.premiere_absence_enregistree())

	# ------------------------------------------------------------ lecture seule
	def lecture_seule(self):
		e = licence.calculer(aujourdhui=jour(40), cle=self.cle(), lire_site=False)
		frappe.local.udshed_licence = e
		self.assertTrue(licence.lecture_seule())

	def test_garde_lecture_seule(self):
		self.lecture_seule()
		garde.poser()
		with self.assertRaises(licence.LectureSeule):
			frappe.get_doc({"doctype": "Building", "code": "LS", "batiment": "Bâtiment lecture seule"}).insert(
				ignore_permissions=True)
		with self.assertRaises(licence.LectureSeule):
			frappe.db.sql("update `tabPlanning Item` set modified = now() where 1 = 0")
		with self.assertRaises(licence.LectureSeule):
			frappe.db.delete("Room", {"name": "aucune"})
		# Lecture et tables de Frappe : autorisées.
		frappe.db.sql("select count(*) from `tabPlanning Item`")
		frappe.get_doc({"doctype": "ToDo", "description": "toujours possible"}).insert(ignore_permissions=True)
		# Réglages uniques (dont la licence) : autorisés.
		frappe.db.set_single_value("Licence Udshed", "premiere_absence", None)
		# Écriture explicitement autorisée (notifications de la licence).
		frappe.flags.udshed_ecriture_autorisee = True
		try:
			frappe.db.sql("update `tabPlanning Item` set modified = modified where 1 = 0")
		finally:
			frappe.flags.udshed_ecriture_autorisee = False
		garde.retirer()
		frappe.db.sql("update `tabPlanning Item` set modified = modified where 1 = 0")

	def test_garde_pas_posee_hors_lecture_seule(self):
		frappe.local.udshed_licence = licence.calculer(aujourdhui=jour(-100), cle=self.cle(), lire_site=False)
		frappe.flags.udshed_tester_garde = True
		try:
			garde.avant_requete()
		finally:
			frappe.flags.udshed_tester_garde = False
		self.assertFalse(getattr(frappe.db, "_udshed_garde", None))
		self.lecture_seule()
		frappe.flags.udshed_tester_garde = True
		try:
			garde.avant_requete()
		finally:
			frappe.flags.udshed_tester_garde = False
		self.assertTrue(getattr(frappe.db, "_udshed_garde", None))

	def test_table_cible(self):
		self.assertEqual(garde.table_cible("INSERT INTO `tabPlanning Item` (`name`) VALUES (%s)"), "tabPlanning Item")
		self.assertEqual(garde.table_cible("update tabRoom set x=1"), "tabRoom")
		self.assertEqual(garde.table_cible('DELETE FROM "tabRoom" WHERE 1'), "tabRoom")
		self.assertIsNone(garde.table_cible("select * from `tabRoom`"))
		self.assertIn("tabPlanning Item", garde.tables_udshed())
		self.assertNotIn("tabUser", garde.tables_udshed())
		self.assertNotIn("tabUdshed Setting", garde.tables_udshed())

	def test_taches_suspendues(self):
		appels = []
		tache = taches.hors_lecture_seule(lambda: appels.append(1))
		tache()
		self.lecture_seule()
		tache()
		self.assertEqual(appels, [1])

	# ------------------------------------------------------------ notifications
	def test_jalons(self):
		cle = self.cle()
		attendus = {-31: None, -30: -30, -8: -30, -7: -7, 0: 0, 14: 0, 15: 15, 30: 30, 90: 30}
		for n, jalon in attendus.items():
			self.assertEqual(taches.jalon_atteint(self.statut(n, cle)), jalon, n)

	def test_notification_unique_par_jalon(self):
		with patch("udshed.licence.etat", return_value=self.statut(16)), \
				patch("udshed.licence.assurer_premiere_absence"), patch("udshed.licence.invalider"), \
				patch("udshed.notifications.emettre", return_value=1) as emettre:
			taches.quotidien()
		self.assertEqual(emettre.call_count, 1)
		args, kwargs = emettre.call_args
		self.assertEqual(args[0], "licence_echeance")
		self.assertTrue(kwargs["cle"].endswith(":15"))

	# ------------------------------------------------------------ registre
	def test_registre(self):
		self.assertEqual(modules.normaliser("Planning, admission"), ["admission", "planning"])
		self.assertEqual(modules.normaliser("tous"), list(modules.TOUS))
		with self.assertRaises(ValueError):
			modules.normaliser("inconnu")
		self.assertEqual(modules.prerequis_manquants(["pilotage"]), {"pilotage": ["planning"]})
		self.assertEqual(modules.module_du_doctype("Concours"), "admission")
		self.assertEqual(modules.module_du_doctype("Room"), "socle")
		self.assertEqual(modules.module_du_python("udshed.api.concours_gestion.lister"), "admission")
		self.assertEqual(modules.module_du_python("udshed.api.inscription_import_export"), "socle")
		self.assertEqual(modules.module_du_python("udshed.utils.planning_conflits"), "socle")

	def test_registre_coherent(self):
		"""Chaque DocType et chaque module Python du registre existe vraiment."""
		import importlib.util

		for code, m in modules.MODULES.items():
			for dt in m["doctypes"]:
				self.assertTrue(frappe.db.exists("DocType", dt), f"{code}: DocType {dt}")
			for chemin in m["python"]:
				try:
					trouve = importlib.util.find_spec(chemin) is not None
				except ModuleNotFoundError:
					# Entrée au niveau d'une fonction (« udshed.api.inscription.enregistrer_inscription »).
					module, _, fonction = chemin.rpartition(".")
					trouve = callable(getattr(importlib.import_module(module), fonction, None))
				self.assertTrue(trouve, f"{code}: {chemin}")
			for page in m["pages"]:
				self.assertTrue(frappe.db.exists("Page", page), f"{code}: page {page}")
			for p in m["prerequis"]:
				self.assertIn(p, modules.MODULES)
