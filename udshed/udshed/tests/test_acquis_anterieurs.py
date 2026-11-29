# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Admission directe (sur titre, transfert LMD, validation des acquis, reprise de l'historique).

Grille 2026-2027 de la filière : L1 = UE u1 (m1, 3 cr) + UE u2 (m2, 3 cr) ; L2 = UE u3 (m3, 4 cr) ;
L3 = UE u4 (m4, 4 cr). Aucune note : seuls les acquis antérieurs valident les niveaux non suivis.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.api import inscription_import_export as inscriptions
from udshed.api import reregistration
from udshed.udshed._fixture_factory import (
	_COMPTEUR,
	make_academic_year,
	make_course,
	make_faculty,
	make_field_of_study,
	make_level,
	make_student,
	make_teacher,
	make_teaching_unit,
	make_teaching_unit_value,
	make_user_with_role,
	suppress_commits,
)
from udshed.utils import acquis, acquis_anterieurs as anterieurs, diplomation
from udshed.utils.inscriptions_annuelles import SCOLARITE, inscrire_annee


class TestAcquisAnterieurs(IntegrationTestCase):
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
		frappe.set_user("Administrator")
		self.y = make_academic_year("2026", "2027")
		frappe.db.set_single_value("Udshed Setting", "current_year", self.y.name)
		self.fos = make_field_of_study(make_faculty(), None, make_teacher())
		self.l1 = make_level(self.fos, "Licence 1", 1)
		self.l2 = make_level(self.fos, "Licence 2", 2)
		self.l3 = make_level(self.fos, "Licence 3", 3)
		self.u1, self.u2, self.u3, self.u4 = (make_teaching_unit_value(self.y) for _ in range(4))
		self.m1 = make_teaching_unit(make_course(), self.y, self.fos, self.l1, credits=3, unite_de_valeur=self.u1)
		self.m2 = make_teaching_unit(make_course(), self.y, self.fos, self.l1, credits=3, unite_de_valeur=self.u2)
		self.m3 = make_teaching_unit(make_course(), self.y, self.fos, self.l2, credits=4, unite_de_valeur=self.u3)
		self.m4 = make_teaching_unit(make_course(), self.y, self.fos, self.l3, credits=4, unite_de_valeur=self.u4)
		self.student = make_student(self.fos, self.l3).name
		self.email = patch.object(inscriptions, "_envoyer_email_matricule_async")
		self.email.start()
		self.addCleanup(self.email.stop)

	def tearDown(self):
		frappe.set_user("Administrator")

	def _bilan(self, niveau):
		return acquis.bilan_niveau(self.student, self.fos.name, niveau.name, self.y.name)

	def _proposer(self, **kw):
		return anterieurs.proposer(self.student, self.fos.name, kw.pop("niveau_entree", "Licence 3"),
								   kw.pop("type_admission", "Admission sur titre"), kw.pop("niveaux", None),
								   "Lycée technique", "BTS Comptabilité", **kw)

	# ------------------------------------------------------------------ niveaux
	def test_niveaux_proposes_par_defaut(self):
		self.assertEqual(anterieurs.niveaux_a_reconnaitre(self.fos.name, "Licence 3"), ["Licence 1", "Licence 2"])
		self.assertEqual(anterieurs.niveaux_a_reconnaitre(self.fos.name, "Licence 1"), [])
		self.assertEqual(anterieurs.analyser_niveaux("L1 ; licence 2", self.fos.name), (["Licence 1", "Licence 2"], []))
		self.assertEqual(anterieurs.analyser_niveaux("Licence 9", self.fos.name)[1], ["Licence 9"])
		self.assertEqual(anterieurs.type_admission_de("transfert"), "Transfert LMD")
		self.assertIsNone(anterieurs.type_admission_de("n'importe quoi"))

	# ------------------------------------------------------------------ niveau entier
	def test_reconnaissance_entiere_proposee_puis_validee_par_le_doyen(self):
		nom = self._proposer()
		doc = frappe.get_doc("Acquis Anterieur", nom)
		self.assertEqual((doc.statut, [n.niveau for n in doc.niveaux]), ("Proposé", ["Licence 1", "Licence 2"]))
		self.assertEqual([n.credits for n in doc.niveaux], [6, 4], "crédits de la grille du niveau")
		# Proposée : rien n'est encore acquis.
		self.assertEqual(self._bilan(self.l1)["valides"], 0)
		decision = reregistration._admission_decision(self.student, self.fos.name, "Licence 2", "Licence 3", self.y.name)
		self.assertFalse(decision["admissible"])

		# La scolarité propose, elle ne valide pas.
		frappe.set_user(make_user_with_role("Registration Manager").name)
		with self.assertRaises(frappe.PermissionError):
			anterieurs.valider(nom)
		frappe.set_user("Administrator")

		anterieurs.valider(nom, "Dossier complet")
		b1, b2 = self._bilan(self.l1), self._bilan(self.l2)
		self.assertEqual((b1["valides"], b1["total"], b2["valides"], b2["total"]), (6, 6, 4, 4))
		self.assertEqual({u["source"] for u in b1["unites"]}, {"acquis_anterieur"})
		# Passage en L3 (exige L1 + L2 complètes) : accordé grâce aux acquis.
		decision = reregistration._admission_decision(self.student, self.fos.name, "Licence 2", "Licence 3", self.y.name)
		self.assertTrue(decision["admissible"], decision)
		# Jury de diplomation : L1 et L2 ne sont plus « non suivies ».
		inscrire_annee(self.student, self.y.name, self.fos.name, "Licence 3", SCOLARITE)
		details = diplomation.bilan_cycle(self.student, self.fos.name, "Licence")["details"]
		self.assertFalse([d for d in details if "Licence 1" in d or "Licence 2" in d], details)
		# Documents
		self.assertEqual([l["code"] for l in anterieurs.lignes_releve(self.student)], ["Licence 1", "Licence 2"])
		self.assertIn("Licence 3", anterieurs.phrase(self.student))

		# Décision rendue : plus modifiable sans « Revoir ».
		doc.reload()
		doc.etablissement_origine = "Autre"
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		anterieurs.revoir(nom, "Relevé à vérifier")
		self.assertEqual(frappe.db.get_value("Acquis Anterieur", nom, "statut"), "Proposé")
		self.assertEqual(self._bilan(self.l1)["valides"], 0)

	def test_rejet_motif_obligatoire(self):
		nom = self._proposer()
		with self.assertRaises(frappe.ValidationError):
			anterieurs.rejeter(nom, " ")
		anterieurs.rejeter(nom, "Diplôme non reconnu")
		self.assertEqual(frappe.db.get_value("Acquis Anterieur", nom, "statut"), "Rejeté")
		self.assertIsNone(anterieurs.reconnaissance_niveau(self.student, self.fos.name, "Licence 1"))
		# Une nouvelle proposition est possible après un rejet.
		self.assertNotEqual(self._proposer(), nom)

	# ------------------------------------------------------------------ reconnaissance partielle
	def test_transfert_partiel_les_ue_non_reconnues_deviennent_des_dettes(self):
		inscrire_annee(self.student, self.y.name, self.fos.name, "Licence 2", SCOLARITE)
		doc = frappe.get_doc({
			"doctype": "Acquis Anterieur", "student": self.student, "filiere": self.fos.name, "niveau_entree": "Licence 2",
			"type_admission": "Transfert LMD", "etablissement_origine": "Université X",
			"niveaux": [{"niveau": "Licence 1", "reconnaissance": "Partielle"}],
			"ues": [{"niveau": "Licence 1", "teaching_unit_value": self.u1.name, "ue_origine": "Maths 1"}],
		}).insert()
		self.assertEqual(doc.niveaux[0].credits, 3, "crédits des UE reconnues")
		res = anterieurs.valider(doc.name)
		self.assertEqual(len(res["dettes"]), 1)
		b = self._bilan(self.l1)
		self.assertEqual((b["valides"], b["total"]), (3, 6))
		self.assertEqual([d["teaching_unit"] for d in b["dettes"]], [self.m2.name])
		ar = frappe.get_doc("Academic Reregistration", {"student": self.student, "academic_year": self.y.name})
		dette = [c for c in ar.cours_inscrits if c.teaching_unit == self.m2.name]
		self.assertEqual((len(dette), dette[0].source, dette[0].verrouille), (1, "dette", 1))
		self.assertEqual([m["teaching_unit"] for m in anterieurs.dettes_de_reconnaissance(
			self.student, self.fos.name, self.y.name)], [self.m2.name])
		# Revoir la décision retire la dette (pas encore notée).
		anterieurs.revoir(doc.name, "Erreur d'UE")
		ar.reload()
		self.assertFalse([c for c in ar.cours_inscrits if c.teaching_unit == self.m2.name])

	def test_controles_du_document(self):
		def creer(**kw):
			return frappe.get_doc({"doctype": "Acquis Anterieur", "student": self.student, "filiere": self.fos.name,
								   "niveau_entree": "Licence 3", "type_admission": "Admission sur titre", **kw}).insert()

		with self.assertRaises(frappe.ValidationError):  # le niveau d'entrée est suivi, pas reconnu
			creer(niveaux=[{"niveau": "Licence 3"}])
		with self.assertRaises(frappe.ValidationError):  # UE listée sur un niveau reconnu en entier
			creer(niveaux=[{"niveau": "Licence 1"}], ues=[{"niveau": "Licence 1", "teaching_unit_value": self.u1.name}])
		with self.assertRaises(frappe.ValidationError):  # partielle sans UE
			creer(niveaux=[{"niveau": "Licence 1", "reconnaissance": "Partielle"}])
		doc = creer(niveaux=[{"niveau": "Licence 1"}])
		doc.statut = "Validé"  # le statut ne change que par une décision
		doc.save()
		self.assertEqual(doc.statut, "Proposé")

	# ------------------------------------------------------------------ entrées
	def test_inscription_directe_en_l3_propose_les_acquis(self):
		_COMPTEUR["n"] += 1
		ia = frappe.get_doc({
			"doctype": "Inscription Academique", "nom_prenom": f"DIRECT{_COMPTEUR['n']} Awa",
			"email": f"direct{_COMPTEUR['n']}@udshed.test", "date_naissance": "2001-05-02", "lieu_naissance": "Douala",
			"telephone": "+237677000000", "sexe": "Féminin", "annee_academique": self.y.name,
			"filiere": self.fos.name, "classe": "Licence 3", "niveaux_reconnus": "L1, L2",
			"dernier_etablissement": "IUT Douala",
		}).insert()
		self.assertEqual(ia.type_admission, "Admission sur titre", "déduit du niveau")
		with suppress_commits():
			res = inscriptions.generer_matricule_et_fiche(ia.name)
		student = frappe.db.get_value("Student", {"matricule": res["matricule"]}, "name")
		doc = frappe.get_doc("Acquis Anterieur", {"student": student})
		self.assertEqual((doc.statut, doc.etablissement_origine), ("Proposé", "IUT Douala"))
		self.assertEqual([n.niveau for n in doc.niveaux], ["Licence 1", "Licence 2"])

	def test_import_d_adoption_reprise_de_l_historique(self):
		entetes = ["Nom", "Prénom", "Sexe", "Date de naissance", "Lieu de naissance", "Email", "Téléphone",
				   "Filière", "Niveau", "Type d'admission", "Niveaux reconnus"]
		_COMPTEUR["n"] += 1
		n = _COMPTEUR["n"]
		lignes = [
			[f"ANCIEN{n}", "Paul", "M", "01/02/2002", "Dschang", f"ancien{n}@udshed.test", "655000000",
			 self.fos.name, "Licence 3", "", ""],
			[f"TRANSF{n}", "Line", "F", "01/02/2002", "Dschang", f"transf{n}@udshed.test", "655000000",
			 self.fos.name, "Licence 2", "transfert", "Licence 1"],
			[f"ERREUR{n}", "Jo", "M", "01/02/2002", "Dschang", f"erreur{n}@udshed.test", "655000000",
			 self.fos.name, "Licence 2", "inconnu", ""],
		]
		with suppress_commits():
			bilan = inscriptions._traiter_import([entetes, *lignes], self.y.name, executer=True)
		self.assertEqual([l["statut"] for l in bilan["lignes"]], ["Importée", "Importée", "Rejetée"], bilan)
		self.assertIn("Type d'admission inconnu", bilan["lignes"][2]["motif"])
		types = {}
		for ligne in bilan["lignes"][:2]:
			student = frappe.db.get_value("Student", {"matricule": ligne["matricule"]}, "name")
			doc = frappe.get_doc("Acquis Anterieur", {"student": student})
			types[doc.type_admission] = [x.niveau for x in doc.niveaux]
		self.assertEqual(types, {anterieurs.REPRISE: ["Licence 1", "Licence 2"], "Transfert LMD": ["Licence 1"]})
		# Validation groupée par le doyen (liste)
		noms = frappe.get_all("Acquis Anterieur", filters={"statut": "Proposé", "filiere": self.fos.name}, pluck="name")
		self.assertEqual(anterieurs.valider_selection(noms)["valides"], len(noms))
		student = frappe.db.get_value("Student", {"matricule": bilan["lignes"][0]["matricule"]}, "name")
		self.assertEqual(acquis.bilan_niveau(student, self.fos.name, self.l1.name, self.y.name)["valides"], 6)
		self.assertEqual(anterieurs.phrase(student), "", "reprise : pas de mention d'admission sur titre")

	def test_bts_de_l_etablissement_vaut_titre_pour_la_l3(self):
		frappe.get_doc({"doctype": "Diplome Etudiant", "student": self.student, "cycle": "BTS", "filiere": self.fos.name,
						"intitule": "BTS Comptabilité", "statut": "Délivré", "academic_year": self.y.name}).insert(
			ignore_permissions=True, ignore_mandatory=True, ignore_links=True)
		rec = anterieurs.reconnaissance_niveau(self.student, self.fos.name, "Licence 2")
		self.assertTrue(rec and rec.entiere)
		self.assertEqual(self._bilan(self.l2)["valides"], 4)
