# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Codes communs à plusieurs classes : chaque classe garde son intitulé, UE et matières liées (utils/liaisons.py).

Deux classes (filières A et B, Licence 1) importent l'UE INF111 et ses matières INF111a / INF111b.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.api import annee_academique, cours_commun, teaching_grid as tg
from udshed.udshed._fixture_factory import make_academic_year, make_faculty, make_field_of_study, make_level
from udshed.utils import grille, liaisons

ENTETES = ["Code UE", "Code Cours", "Intitulés", "Crédits", "TYPE", "CM", "TD", "TP", "TPE"]
S1 = "Semestre 1"


class TestLiaisonsGrille(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.annee = make_academic_year("2026", "2027")
		self.faculte = make_faculty()
		self.a = make_field_of_study(self.faculte)
		self.b = make_field_of_study(self.faculte)
		self.na = make_level(self.a, "Licence 1", 1)
		self.nb = make_level(self.b, "Licence 1", 1)
		for fos in (self.a, self.b):
			frappe.db.set_value("Field of study", fos.name, "has_uv_in_grid", 1)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()  # chaque test repart d'une année sans UE INF111

	def importer(self, fos, niveau, ue_intitule, cours):
		lignes = [["INF111", "", ue_intitule, 6, "UE", "", "", "", ""]]
		lignes += [["", code, intitule, 3, "ENS", 20, 10, 0, 10] for code, intitule in cours]
		# Prévisualisation (avant toute écriture), puis import avec cette même analyse.
		apercu = tg._analyser_grille(lignes, self.annee.name, fos.name, niveau.name, S1, entetes=ENTETES)
		with patch.object(tg, "_analyser_fichier", return_value=apercu):
			res = tg.import_grid("fichier.xlsx", self.annee.name, self.faculte.name, fos.name, niveau.name, S1)
		return apercu, res

	def cours(self, fos, niveau, code):
		return liaisons.cours_de_la_classe(code, self.annee.name, fos.name, niveau.name)

	def ue(self, fos, niveau):
		return liaisons.ue_de_la_classe("INF111", self.annee.name, fos.name, niveau.name)

	def intitule(self, tu):
		return frappe.db.get_value("Teaching Unit", tu, "intitule_cours")

	def groupe(self, tu):
		return frappe.db.get_value("Teaching Unit", tu, "groupe_cours_commun")

	# ------------------------------------------------------------------ import
	def test_intitules_differents_ue_et_matieres_liees_une_a_une(self):
		self.importer(self.a, self.na, "Mathématiques I", [("INF111a", "Analyse"), ("INF111b", "Algèbre")])
		apercu, res = self.importer(self.b, self.nb, "Outils mathématiques",
									[("INF111a", "Analyse réelle"), ("INF111b", "Algèbre")])
		self.assertEqual(apercu["ues"][0]["statut"], "liee")
		self.assertEqual(res["data"]["ues_linked"], 1)
		ue_a, ue_b = self.ue(self.a, self.na), self.ue(self.b, self.nb)
		self.assertNotEqual(ue_a, ue_b, "chaque classe a son UE")
		self.assertEqual(frappe.db.get_value("Teaching Unit Value", ue_a, "intitule"), "Mathématiques I",
						 "l'intitulé de l'autre classe n'est jamais modifié")
		self.assertEqual(frappe.db.get_value("Teaching Unit Value", ue_b, "intitule"), "Outils mathématiques")
		self.assertEqual(frappe.db.get_value("Teaching Unit Value", ue_a, "groupe_ue_commune"),
						 frappe.db.get_value("Teaching Unit Value", ue_b, "groupe_ue_commune"))
		# Bijection : chaque matière de B est liée à la matière de même code de A ; intitulés conservés.
		for code, intitule_a, intitule_b in (("INF111a", "Analyse", "Analyse réelle"), ("INF111b", "Algèbre", "Algèbre")):
			ta, tb = self.cours(self.a, self.na, code), self.cours(self.b, self.nb, code)
			self.assertNotEqual(ta, tb)
			self.assertEqual((self.intitule(ta), self.intitule(tb)), (intitule_a, intitule_b))
			self.assertTrue(self.groupe(ta) and self.groupe(ta) == self.groupe(tb), code)
		self.assertNotEqual(self.groupe(self.cours(self.a, self.na, "INF111a")),
							self.groupe(self.cours(self.a, self.na, "INF111b")))
		etat = liaisons.etat_groupe(frappe.db.get_value("Teaching Unit Value", ue_a, "groupe_ue_commune"))
		self.assertTrue(etat["complete"])

	def test_meme_intitule_tronc_commun_et_matiere_differente_liee(self):
		self.importer(self.a, self.na, "Mathématiques I", [("INF111a", "Analyse"), ("INF111b", "Algèbre")])
		apercu, _res = self.importer(self.b, self.nb, "MATHEMATIQUES  i",  # casse, accents, espaces ignorés
									 [("INF111a", "Analyse"), ("INF111b", "Algèbre linéaire")])
		self.assertEqual(apercu["ues"][0]["statut"], "partagee")
		self.assertEqual(self.ue(self.a, self.na), self.ue(self.b, self.nb), "même code, même intitulé : UE commune")
		self.assertEqual(frappe.db.get_value("Teaching Unit Value", self.ue(self.a, self.na), "intitule"), "Mathématiques I")
		ta = self.cours(self.a, self.na, "INF111a")
		self.assertEqual(ta, self.cours(self.b, self.nb, "INF111a"), "même intitulé : matière commune")
		self.assertEqual(grille.classes_du_cours(ta), {(self.a.name, str(self.na.name)), (self.b.name, str(self.nb.name))})
		tb_a, tb_b = self.cours(self.a, self.na, "INF111b"), self.cours(self.b, self.nb, "INF111b")
		self.assertNotEqual(tb_a, tb_b)
		self.assertEqual((self.intitule(tb_a), self.intitule(tb_b)), ("Algèbre", "Algèbre linéaire"))
		self.assertEqual(self.groupe(tb_a), self.groupe(tb_b))

	def test_reimport_separe_une_classe_fusionnee_a_tort(self):
		self.importer(self.a, self.na, "Mathématiques I", [("INF111a", "Analyse")])
		ta = self.cours(self.a, self.na, "INF111a")
		# Ancien comportement : B rattachée à la matière de A (intitulé de A imposé).
		doc = frappe.get_doc("Teaching Unit", ta)
		doc.append("course_levels", {"filiere": self.b.name, "niveau": self.nb.name, "course_poid": 3})
		doc.save(ignore_permissions=True)
		apercu, _res = self.importer(self.b, self.nb, "Mathématiques I", [("INF111a", "Analyse réelle")])
		self.assertEqual(apercu["cours"][0]["statut"], "separe")
		tb = self.cours(self.b, self.nb, "INF111a")
		self.assertNotEqual(ta, tb)
		self.assertEqual((self.intitule(ta), self.intitule(tb)), ("Analyse", "Analyse réelle"))
		self.assertEqual(grille.classes_du_cours(ta), {(self.a.name, str(self.na.name))})
		self.assertEqual(self.groupe(ta), self.groupe(tb))

	# ------------------------------------------------------------------ correspondance manuelle
	def test_correspondance_corrigee_a_la_main(self):
		self.importer(self.a, self.na, "Mathématiques I", [("INF111a", "Analyse"), ("INF111b", "Algèbre")])
		self.importer(self.b, self.nb, "Outils mathématiques", [("INF111x", "Calcul"), ("INF111y", "Structures")])
		ue_a, ue_b = self.ue(self.a, self.na), self.ue(self.b, self.nb)
		groupe = frappe.db.get_value("Teaching Unit Value", ue_a, "groupe_ue_commune")
		self.assertTrue(liaisons.etat_groupe(groupe)["complete"], "codes et intitulés différents : appairées par ordre")
		a1, a2 = self.cours(self.a, self.na, "INF111a"), self.cours(self.a, self.na, "INF111b")
		bx, by = self.cours(self.b, self.nb, "INF111x"), self.cours(self.b, self.nb, "INF111y")
		liaisons.appliquer_paires(groupe, [{ue_a: a1, ue_b: by}, {ue_a: a2, ue_b: bx}])
		self.assertEqual(self.groupe(a1), self.groupe(by))
		self.assertEqual(self.groupe(a2), self.groupe(bx))
		self.assertNotEqual(self.groupe(a1), self.groupe(a2))
		with self.assertRaises(frappe.ValidationError):  # une matière liée deux fois
			liaisons.appliquer_paires(groupe, [{ue_a: a1, ue_b: by}, {ue_a: a2, ue_b: by}])
		# Réimport de A : la correspondance choisie est conservée.
		self.importer(self.a, self.na, "Mathématiques I", [("INF111a", "Analyse"), ("INF111b", "Algèbre")])
		self.assertEqual(self.groupe(a1), self.groupe(by))

	def test_delier_une_matiere_d_une_ue_liee(self):
		"""Popup « Lié » : la matière sort de la correspondance, les UE restent liées et le signalent."""
		self.importer(self.a, self.na, "Mathématiques I", [("INF111a", "Analyse"), ("INF111b", "Algèbre")])
		self.importer(self.b, self.nb, "Outils mathématiques", [("INF111a", "Analyse réelle"), ("INF111b", "Algèbre")])
		ta, tb = self.cours(self.a, self.na, "INF111a"), self.cours(self.b, self.nb, "INF111a")
		[liee] = cours_commun.liaisons_matiere(ta)["liees"]
		self.assertEqual((liee["teaching_unit"], liee["par_ue"], liee["ue_code"]), (tb, True, "INF111"))
		cours_commun.delier_cours(tb, avec=ta)
		self.assertFalse(self.groupe(ta) or self.groupe(tb))
		self.assertTrue(self.groupe(self.cours(self.a, self.na, "INF111b")), "l'autre matière reste liée")
		g = tg.grille_classe(self.annee.name, self.faculte.name, self.a.name, self.na.name, S1)["grid"][0]
		self.assertFalse(g["ue_liee"]["complete"])
		self.assertEqual({c["code"]: c["cours_lies"] for c in g["courses"]}, {"INF111a": 0, "INF111b": 1})

	# ------------------------------------------------------------------ édition manuelle
	def test_ajout_et_modification_pour_cette_classe(self):
		self.importer(self.a, self.na, "Mathématiques I", [("INF111a", "Analyse")])
		filtres = dict(academic_year=self.annee.name, faculty=self.faculte.name, semestre=S1)
		res = tg.ajouter_cours(filiere=self.b.name, niveau=self.nb.name, code="INF111a", credits=3,
							   intitule_cours="Analyse réelle", ue_code="INF111", ue_intitule="Mathématiques I", **filtres)
		self.assertTrue(res["lie"])
		ta, tb = self.cours(self.a, self.na, "INF111a"), self.cours(self.b, self.nb, "INF111a")
		self.assertEqual((self.intitule(ta), self.intitule(tb)), ("Analyse", "Analyse réelle"))
		# Matière commune (même intitulé) puis modifiée « seulement pour cette classe » : séparée et liée.
		frappe.db.delete("Teaching Unit", {"name": tb})
		tg.ajouter_cours(filiere=self.b.name, niveau=self.nb.name, code="INF111a", credits=3, ue_code="INF111", **filtres)
		self.assertEqual(self.cours(self.b, self.nb, "INF111a"), ta, "même intitulé : rattachée (tronc commun)")
		with self.assertRaises(frappe.ValidationError):
			tg.modifier_cours(ta, filiere=self.b.name, niveau=self.nb.name, valeurs={"intitule_cours": "Analyse 1"}, **filtres)
		tg.modifier_cours(ta, filiere=self.b.name, niveau=self.nb.name, valeurs={"intitule_cours": "Analyse 1"},
						  pour_cette_classe=1, **filtres)
		tb = self.cours(self.b, self.nb, "INF111a")
		self.assertNotEqual(tb, ta)
		self.assertEqual((self.intitule(ta), self.intitule(tb)), ("Analyse", "Analyse 1"))
		self.assertEqual(self.groupe(ta), self.groupe(tb))
		# UE renommée dans la classe B : la classe A garde la sienne, UE liées.
		tg.modifier_ue("INF111", "Outils mathématiques", filiere=self.b.name, niveau=self.nb.name, **filtres)
		self.assertEqual(frappe.db.get_value("Teaching Unit Value", self.ue(self.a, self.na), "intitule"), "Mathématiques I")
		self.assertEqual(frappe.db.get_value("Teaching Unit Value", self.ue(self.b, self.nb), "intitule"), "Outils mathématiques")

	# ------------------------------------------------------------------ nouvelle année
	def test_duplication_annee_garde_ue_et_matieres_liees(self):
		self.importer(self.a, self.na, "Mathématiques I", [("INF111a", "Analyse")])
		self.importer(self.b, self.nb, "Outils mathématiques", [("INF111a", "Analyse réelle")])
		cible = make_academic_year("2027", "2028")
		with patch.object(annee_academique, "_verifier_droits"):
			annee_academique.dupliquer_grilles(cible.name, self.annee.name, [
				{"filiere": self.a.name, "niveau": self.na.name}, {"filiere": self.b.name, "niveau": self.nb.name}])
		ue_a = liaisons.ue_de_la_classe("INF111", cible.name, self.a.name, self.na.name)
		ue_b = liaisons.ue_de_la_classe("INF111", cible.name, self.b.name, self.nb.name)
		self.assertNotEqual(ue_a, ue_b)
		self.assertEqual(frappe.db.get_value("Teaching Unit Value", ue_a, "groupe_ue_commune"),
						 frappe.db.get_value("Teaching Unit Value", ue_b, "groupe_ue_commune"))
		ta = liaisons.cours_de_la_classe("INF111a", cible.name, self.a.name, self.na.name)
		tb = liaisons.cours_de_la_classe("INF111a", cible.name, self.b.name, self.nb.name)
		self.assertEqual((self.intitule(ta), self.intitule(tb)), ("Analyse", "Analyse réelle"))
		self.assertEqual(self.groupe(ta), self.groupe(tb))
