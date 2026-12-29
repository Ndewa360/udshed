# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Révocation d'une licence par le centre de licences (udshed/licence : avis signé, grâce, lecture seule)."""

import datetime
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today

import udshed.licence as licence
from udshed import modules
from udshed.licence import api, livraison, signature, verification


class TestRevocation(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

		cls.secrete = Ed25519PrivateKey.generate()
		cls.secrete_dev = Ed25519PrivateKey.generate()
		cls.patch_cles = patch.dict(verification.CLES_PUBLIQUES, {
			"production": signature.publique_de(cls.secrete),
			"developpement": signature.publique_de(cls.secrete_dev),
		})
		cls.patch_cles.start()
		cls.addClassCleanup(cls.patch_cles.stop)

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value(licence.DOCTYPE, {"cle_chiffree": None, "centre_licences": None,
													 "revocations": None, "premiere_absence": None})
		licence.invalider()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		licence.invalider()

	def cle(self, numero, emise_le=datetime.date(2026, 1, 1), modules_=("admission",)):
		return signature.signer(self.secrete, client="Université Test", domaines=[frappe.local.site],
								modules=list(modules_), echeance=datetime.date(2030, 1, 1), numero=numero,
								emise_le=emise_le)

	def avis(self, *numeros, secrete=None, type_cle="production", revoquee_le=datetime.date(2026, 12, 1)):
		return signature.signer_revocation(secrete or self.secrete, numeros=list(numeros), type_cle=type_cle,
										   revoquee_le=revoquee_le)

	def _reponse(self, message):
		r = MagicMock()
		r.json.return_value = {"message": message}
		r.raise_for_status.return_value = None
		return r

	# ------------------------------------------------------------ format de l'avis
	def test_avis_signe(self):
		d = verification.lire_revocation(self.avis("UD-1", "UD-0"))
		self.assertEqual((d["type"], d["numeros"], d["revoquee_le"]), ("production", ["UD-1", "UD-0"],
																		datetime.date(2026, 12, 1)))
		avis = self.avis("UD-1")
		_, contenu, sig = avis.split(".")
		faux = signature.signer_revocation(
			__import__("cryptography.hazmat.primitives.asymmetric.ed25519", fromlist=["x"]).Ed25519PrivateKey.generate(),
			numeros=["UD-1"])
		# Signature altérée : toujours différente de l'originale (qui peut déjà finir par « AA »).
		alteree = sig[:-2] + ("BA" if sig.endswith("AA") else "AA")
		for mauvais in ("", "n'importe quoi", f"{verification.PREFIXE_REVOCATION}.{contenu}.{alteree}", faux,
						f"{verification.PREFIXE}.{contenu}.{sig}", self.cle("UD-1")):
			with self.assertRaises(verification.CleInvalide):
				verification.lire_revocation(mauvais)
		# Une clé n'est pas un avis, et inversement.
		with self.assertRaises(verification.CleInvalide):
			verification.lire(avis)
		with self.assertRaises(ValueError):
			signature.signer_revocation(self.secrete, numeros=[])

	def test_avis_de_developpement_seulement_en_local(self):
		avis = self.avis("UD-1", secrete=self.secrete_dev, type_cle="developpement")
		self.assertEqual(licence.lire_avis(avis, hotes=["univ.localhost"])["numeros"], ["UD-1"])
		with self.assertRaisesRegex(verification.CleInvalide, "local"):
			licence.lire_avis(avis, hotes=["scolarite.univ-x.cm"])

	# ------------------------------------------------------------ effet sur le site
	def test_revocation_par_la_releve(self):
		livraison.accepter(self.cle("UD-R1"))
		frappe.db.set_single_value(licence.DOCTYPE, "centre_licences", "https://admin.exemple.cm")
		self.assertEqual(licence.etat().statut, "valide")

		reponse = {"statut": "revoquee", "numero": "UD-R1", "avis": self.avis("UD-R1")}
		with patch("requests.get", return_value=self._reponse(reponse)):
			self.assertEqual(livraison.actualiser(), "licence révoquée")
		e = licence.etat()
		self.assertEqual((e.statut, e.cause, e.numero, e.revoquee_le), ("grace", "revoquee", "UD-R1", "2026-12-01"))
		self.assertIn("révoquée", e.message)
		self.assertIn("lecture seule", e.message)
		# Comme sans clé : tous les modules pendant la grâce, grâce comptée depuis aujourd'hui.
		self.assertEqual(e.modules, list(modules.TOUS))
		self.assertEqual(getdate(e.echeance), getdate(today()))
		self.assertEqual(licence.premiere_absence_enregistree(), getdate(today()))
		# Puis lecture seule au bout de 30 jours.
		plus_tard = licence.calculer(aujourdhui=add_days(today(), licence.DELAI_GRACE))
		self.assertEqual((plus_tard.statut, plus_tard.cause), ("lecture_seule", "revoquee"))
		self.assertIn("révoquée", plus_tard.message)

		# Le centre redit la même chose chaque nuit : rien ne change, la grâce ne repart pas.
		with patch("requests.get", return_value=self._reponse(reponse)):
			self.assertEqual(livraison.actualiser(), "révocation déjà enregistrée")
		self.assertEqual(len(licence.avis_enregistres()), 1)
		self.assertEqual(licence.premiere_absence_enregistree(), getdate(today()))

		# Les administrateurs système sont prévenus.
		self.assertTrue(frappe.db.exists("Notification Log", {"subject": ("like", "%révoquée%")}))

	def test_cle_revoquee_ne_se_reinstalle_plus(self):
		cle = self.cle("UD-R2")
		livraison.accepter(cle)
		licence.enregistrer_revocation(self.avis("UD-R2"))
		self.assertEqual(livraison.accepter(cle)[0], False)
		self.assertIn("révoquée", livraison.accepter(cle)[1])
		# Retirer puis recoller la clé : toujours refusée, et la grâce ne recommence pas.
		licence.retirer()
		with self.assertRaisesRegex(verification.CleInvalide, "révoquée"):
			licence.installer(cle)
		self.assertEqual(licence.premiere_absence_enregistree(), getdate(today()))

		# Une nouvelle licence rétablit tout de suite le site.
		livraison.accepter(self.cle("UD-R3", emise_le=datetime.date(2026, 12, 2), modules_=modules.TOUS))
		e = licence.etat()
		self.assertEqual((e.statut, e.cause, e.numero), ("valide", None, "UD-R3"))
		self.assertIsNone(licence.premiere_absence_enregistree())
		# L'avis reste conservé.
		self.assertEqual(set(licence.revocations()), {"UD-R2"})

	def test_avis_couvre_les_licences_remplacees(self):
		# Le site est resté sur une ancienne clé de la lignée ; c'est la suivante qui a été révoquée.
		livraison.accepter(self.cle("UD-ANCIENNE"))
		nouveau, concerne, _d = licence.enregistrer_revocation(self.avis("UD-SUIVANTE", "UD-ANCIENNE"))
		self.assertTrue(nouveau and concerne)
		self.assertEqual(licence.etat().cause, "revoquee")

	def test_avis_d_une_autre_licence(self):
		livraison.accepter(self.cle("UD-MIENNE"))
		self.assertEqual(livraison.appliquer_revocation(self.avis("UD-AUTRE")),
						 (True, "révocation enregistrée (licence non installée ici)"))
		self.assertEqual(licence.etat().statut, "valide")
		self.assertIsNone(licence.premiere_absence_enregistree())

	def test_revocation_sans_avis_signe_ignoree(self):
		livraison.accepter(self.cle("UD-R4"))
		frappe.db.set_single_value(licence.DOCTYPE, "centre_licences", "https://admin.exemple.cm")
		# Centre d'une version antérieure, ou réponse falsifiée : rien ne change.
		with patch("requests.get", return_value=self._reponse({"statut": "revoquee"})):
			self.assertEqual(livraison.actualiser(), "revoquee")
		faux = signature.signer_revocation(
			__import__("cryptography.hazmat.primitives.asymmetric.ed25519", fromlist=["x"]).Ed25519PrivateKey.generate(),
			numeros=["UD-R4"])
		with patch("requests.get", return_value=self._reponse({"statut": "revoquee", "avis": faux})):
			self.assertTrue(livraison.actualiser().startswith("avis refusé"))
		self.assertEqual(licence.etat().statut, "valide")
		self.assertEqual(licence.avis_enregistres(), [])

	def test_ligne_ajoutee_a_la_main_ignoree(self):
		livraison.accepter(self.cle("UD-R5"))
		frappe.db.set_single_value(licence.DOCTYPE, "revocations", "UDSHEDREV1.abc.def")
		licence.invalider()
		self.assertEqual(licence.revocations(), {})
		self.assertEqual(licence.etat().statut, "valide")

	def test_envoi_par_le_centre(self):
		livraison.accepter(self.cle("UD-R6"))
		frappe.set_user("Guest")
		try:
			refus = livraison.recevoir_revocation(avis="n'importe quoi")
			r = livraison.recevoir_revocation(avis=self.avis("UD-R6"))
		finally:
			frappe.set_user("Administrator")
		self.assertFalse(refus["enregistre"])
		self.assertEqual((r["enregistre"], r["motif"], r["statut"]), (True, "licence révoquée", "grace"))

	def test_saisie_a_la_main(self):
		livraison.accepter(self.cle("UD-R7"))
		r = api.installer(self.avis("UD-R7"))
		self.assertEqual((r["cause"], r["avis"]), ("revoquee", "licence révoquée"))
		self.assertEqual(r["revocations"], [{"numero": "UD-R7", "revoquee_le": "2026-12-01"}])
		with self.assertRaisesRegex(frappe.ValidationError, "Avis refusé"):
			api.installer(verification.PREFIXE_REVOCATION + ".abc.def")

	def test_formulaire_ne_modifie_pas_les_avis(self):
		licence.enregistrer_revocation(self.avis("UD-R8"))
		absence = licence.premiere_absence_enregistree()
		doc = frappe.get_doc(licence.DOCTYPE)
		doc.update({"revocations": "", "premiere_absence": None, "centre_licences": "https://pirate.cm"})
		doc.save()
		self.assertEqual(set(licence.revocations()), {"UD-R8"})
		self.assertEqual(licence.premiere_absence_enregistree(), absence)
		self.assertFalse(frappe.db.get_single_value(licence.DOCTYPE, "centre_licences"))
