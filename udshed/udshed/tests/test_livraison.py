# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Livraison des licences par le centre de licences (udshed/licence/livraison.py)."""

import datetime
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase

import udshed.licence as licence
from udshed import modules
from udshed.licence import livraison, signature, verification


class TestLivraison(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

		cls.secrete = Ed25519PrivateKey.generate()
		cls.patch_cles = patch.dict(verification.CLES_PUBLIQUES, {"production": signature.publique_de(cls.secrete)})
		cls.patch_cles.start()
		cls.addClassCleanup(cls.patch_cles.stop)

	def setUp(self):
		# Site sans clé ni centre au départ (la clé du site de test revient au rollback).
		frappe.db.set_single_value(licence.DOCTYPE, {"cle_chiffree": None, "centre_licences": None})
		licence.invalider()

	def tearDown(self):
		frappe.db.rollback()
		licence.invalider()

	def cle(self, numero, emise_le, modules_=("admission",), domaines=None):
		return signature.signer(self.secrete, client="Université Test", domaines=domaines or [frappe.local.site],
								modules=list(modules_), echeance=datetime.date(2030, 1, 1), numero=numero,
								emise_le=emise_le)

	def test_plus_recente_seulement(self):
		ancienne = self.cle("UD-A", datetime.date(2026, 1, 1))
		recente = self.cle("UD-B", datetime.date(2026, 6, 1), modules.TOUS)
		self.assertEqual(livraison.accepter(ancienne), (True, "installée"))
		self.assertEqual(livraison.accepter(recente), (True, "installée"))
		self.assertEqual(licence.etat().numero, "UD-B")
		# Renvoyer l'ancienne (moins de modules) ou la même ne change rien.
		self.assertEqual(livraison.accepter(ancienne), (False, "plus ancienne que la clé installée"))
		self.assertEqual(livraison.accepter(recente), (False, "déjà installée"))
		self.assertEqual(licence.etat().numero, "UD-B")

	def test_cle_d_un_autre_site_refusee(self):
		installee, motif = livraison.accepter(self.cle("UD-C", datetime.date(2026, 1, 1), domaines=["autre.cm"]))
		self.assertFalse(installee)
		self.assertIn("domaine", motif)
		installee, motif = livraison.accepter("n'importe quoi")
		self.assertFalse(installee)

	def test_recevoir_par_le_centre(self):
		frappe.set_user("Guest")
		try:
			r = livraison.recevoir(cle=self.cle("UD-D", datetime.date(2026, 1, 1)))
		finally:
			frappe.set_user("Administrator")
		self.assertTrue(r["installee"])
		self.assertEqual(licence.etat().numero, "UD-D")

	def _reponse(self, message):
		r = MagicMock()
		r.json.return_value = {"message": message}
		r.raise_for_status.return_value = None
		return r

	def test_actualiser_aupres_du_centre(self):
		# Sans centre ni clé : rien.
		self.assertIsNone(livraison.actualiser())
		livraison.accepter(self.cle("UD-E", datetime.date(2026, 1, 1)))
		self.assertIsNone(livraison.actualiser())

		frappe.db.set_single_value(licence.DOCTYPE, "centre_licences", "https://admin.exemple.cm/")
		self.assertEqual(livraison.centre(), "https://admin.exemple.cm")
		nouvelle = self.cle("UD-F", datetime.date(2026, 3, 1), modules.TOUS)
		with patch("requests.get", return_value=self._reponse({"statut": "active", "cle": nouvelle})) as get:
			self.assertEqual(livraison.actualiser(), "installée")
		self.assertEqual(get.call_args.kwargs["params"], {"numero": "UD-E"})
		self.assertTrue(get.call_args.args[0].startswith("https://admin.exemple.cm/api/method/"))
		self.assertEqual(licence.etat().numero, "UD-F")

		with patch("requests.get", return_value=self._reponse({"statut": "revoquee"})):
			self.assertEqual(livraison.actualiser(), "revoquee")
		self.assertEqual(licence.etat().numero, "UD-F")

		# Centre injoignable : silencieux.
		with patch("requests.get", side_effect=OSError("réseau")):
			self.assertIsNone(livraison.actualiser())
