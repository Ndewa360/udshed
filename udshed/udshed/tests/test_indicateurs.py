# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Indicateurs agrégés pour udshed_admin (udshed/licence/indicateurs.py)."""

import json
import time
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.licence import indicateurs, signature, verification


def _paire():
	from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

	k = Ed25519PrivateKey.generate()
	return k, signature.publique_de(k)


class TestIndicateurs(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.prod, pub_prod = _paire()
		cls.dev, pub_dev = _paire()
		cls.patch_cles = patch.dict(verification.CLES_PUBLIQUES, {"production": pub_prod, "developpement": pub_dev})
		cls.patch_cles.start()
		cls.addClassCleanup(cls.patch_cles.stop)

	def demande(self, secrete=None, hote="scolarite.univ-x.cm", **kw):
		return signer_demande(secrete or self.prod, hote, **kw)

	def test_demande_valide(self):
		d = self.demande()
		indicateurs.verifier_demande("scolarite.univ-x.cm", **d)

	def test_nonce_a_usage_unique(self):
		d = self.demande()
		indicateurs.verifier_demande("scolarite.univ-x.cm", **d)
		with self.assertRaisesRegex(frappe.PermissionError, "déjà utilisée"):
			indicateurs.verifier_demande("scolarite.univ-x.cm", **d)

	def test_demande_expiree(self):
		d = self.demande(horodatage=int(time.time()) - 600)
		with self.assertRaisesRegex(frappe.PermissionError, "expirée"):
			indicateurs.verifier_demande("scolarite.univ-x.cm", **d)

	def test_autre_site_ou_autre_cle(self):
		with self.assertRaisesRegex(frappe.PermissionError, "Signature"):
			indicateurs.verifier_demande("ailleurs.cm", **self.demande())
		autre, _ = _paire()
		with self.assertRaisesRegex(frappe.PermissionError, "Signature"):
			indicateurs.verifier_demande("scolarite.univ-x.cm", **self.demande(secrete=autre))

	def test_cle_de_developpement_seulement_en_local(self):
		with self.assertRaisesRegex(frappe.PermissionError, "Signature"):
			indicateurs.verifier_demande("scolarite.univ-x.cm", **self.demande(secrete=self.dev))
		indicateurs.verifier_demande("udm.localhost", **self.demande(secrete=self.dev, hote="udm.localhost"))

	def test_lire_par_le_web(self):
		d = self.demande(hote=frappe.local.site)
		frappe.set_user("Guest")
		try:
			res = indicateurs.lire(**d)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(res["site"], frappe.local.site)

	def test_chiffres_seulement(self):
		res = indicateurs.calculer()
		for cle in ("version", "licence", "modules_actifs", "etudiants", "enseignants", "comptes_actifs",
					"comptes_connectes_30_jours", "derniere_connexion", "inscriptions_annee"):
			self.assertIn(cle, res)
		self.assertIsInstance(res["etudiants"], int)
		# Aucune donnée nominative : ni adresse e-mail, ni nom d'utilisateur.
		texte = json.dumps(res, default=str)
		self.assertNotIn("@", texte)


def signer_demande(secrete, hote, **kw):
	return indicateurs.signer_demande(secrete, hote, **kw)
