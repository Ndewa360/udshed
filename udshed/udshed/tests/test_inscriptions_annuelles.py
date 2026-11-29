# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Étudiant permanent / inscription annuelle (page « Liste des inscriptions »).

Couvre : compteurs inscrits a / étudiants b et états, exclusion des étudiants inactifs, réinscription
individuelle et en masse par la scolarité, « À compléter » (revérifier, confirmer), fiche étudiant
synchronisée, refus d'une nouvelle inscription pour un étudiant déjà connu, permissions.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.api import inscription_import_export as liste
from udshed.udshed._fixture_factory import (
    _COMPTEUR,
    make_academic_year,
    make_course,
    make_faculty,
    make_field_of_study,
    make_level,
    make_student,
    make_teaching_unit,
    make_user_with_role,
)
from udshed.utils import inscriptions_annuelles as annuel


class TestInscriptionsAnnuelles(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.annee = make_academic_year("2026", "2027")
        self.annee_precedente = make_academic_year("2025", "2026")
        frappe.db.set_single_value("Udshed Setting", "current_year", self.annee.name)
        self.fos = make_field_of_study(make_faculty())
        self.l1 = make_level(self.fos, level="Licence 1")
        self.l2 = make_level(self.fos, level="Licence 2", order=2)
        self.tu = make_teaching_unit(make_course(), self.annee, self.fos, self.l1)

    def tearDown(self):
        frappe.set_user("Administrator")

    def _liste(self, **filtres):
        return liste.lister_inscriptions(filiere=self.fos.name, annee_academique=self.annee.name, **filtres)

    def _etat(self, res, student):
        return next((r["etat"] for r in res["rows"] if r["student"] == student), None)

    def test_compteurs_a_sur_b_et_etats(self):
        non_inscrit = make_student(self.fos, self.l1)
        reinscrit = make_student(self.fos, self.l1)
        inactif = make_student(self.fos, self.l1)
        res = annuel.reinscrire(reinscrit.name, self.annee.name)
        self.assertEqual(res["action"], "creee")
        self.assertTrue(res["a_completer"], "pas d'inscription l'an dernier : à compléter")

        with patch.object(annuel, "etudiants_inactifs", return_value={inactif.name}):
            donnees = self._liste()
            self.assertEqual((donnees["inscrits"], donnees["etudiants"]), (1, 2))
            self.assertEqual(self._etat(donnees, non_inscrit.name), liste.ETAT_NON_INSCRIT)
            self.assertEqual(self._etat(donnees, reinscrit.name), liste.ETAT_A_COMPLETER)
            self.assertIsNone(self._etat(donnees, inactif.name), "diplômé / exclu : hors de b")
            libelle = next(iter(donnees["par_filiere"]))
            self.assertEqual(donnees["par_filiere"][libelle], {"inscrits": 1, "total": 2})
            self.assertEqual(donnees["par_niveau"]["Licence 1"], {"inscrits": 1, "total": 2})

            # Filtre d'état : seules les lignes changent, pas les compteurs a / b.
            filtre = self._liste(statut=liste.ETAT_NON_INSCRIT)
            self.assertEqual([r["student"] for r in filtre["rows"]], [non_inscrit.name])
            self.assertEqual((filtre["inscrits"], filtre["etudiants"]), (1, 2))

            # Confirmée par la scolarité : « Réinscrit »
            annuel.marquer_complete(res["name"])
            self.assertEqual(self._etat(self._liste(), reinscrit.name), liste.ETAT_REINSCRIT)

            # Un étudiant inactif inscrit cette année compte quand même.
            annuel.inscrire_annee(inactif.name, self.annee.name, self.fos.name, "Licence 1", annuel.SCOLARITE)
            donnees = self._liste()
            self.assertEqual((donnees["inscrits"], donnees["etudiants"]), (2, 3))

    def test_nouvel_inscrit_et_attente_de_matricule(self):
        student = make_student(self.fos, self.l1)
        annuel.inscrire_annee(student.name, self.annee.name, self.fos.name, "Licence 1", annuel.INSCRIPTION)
        _COMPTEUR["n"] += 1
        ia = frappe.get_doc({
            "doctype": "Inscription Academique", "nom_prenom": f"ATTENTE{_COMPTEUR['n']} Paul",
            "email": f"attente{_COMPTEUR['n']}@udshed.test", "date_naissance": "2003-05-02",
            "lieu_naissance": "Douala", "telephone": "+237677000000", "sexe": "Masculin",
            "annee_academique": self.annee.name, "filiere": self.fos.name, "classe": "Licence 1",
        }).insert()
        donnees = self._liste()
        self.assertEqual(self._etat(donnees, student.name), liste.ETAT_NOUVEAU)
        attente = [r for r in donnees["rows"] if r["inscription"] == ia.name]
        self.assertEqual([r["etat"] for r in attente], [liste.ETAT_ATTENTE])
        self.assertEqual(donnees["inscrits"], 2, "en attente de matricule : compté parmi les inscrits")

    def test_reinscription_individuelle_suit_les_resultats_ou_la_derniere_classe(self):
        student = make_student(self.fos, self.l1)
        annuel.inscrire_annee(student.name, self.annee_precedente.name, self.fos.name, "Licence 1", annuel.INSCRIPTION)
        p = annuel.proposition_reinscription(student.name, self.annee.name)
        self.assertEqual((p["filiere"], p["niveau"]), (self.fos.name, "Licence 1"))
        self.assertIn("Licence 2", p["niveaux"])

        # Classe choisie par la scolarité, différente de la proposition : acceptée, à compléter.
        res = annuel.reinscrire(student.name, self.annee.name, self.fos.name, "Licence 2")
        doc = frappe.get_doc("Academic Reregistration", res["name"])
        self.assertEqual((doc.niveau, doc.origine_inscription), ("Licence 2", annuel.SCOLARITE))
        self.assertTrue(doc.a_completer)
        self.assertEqual(frappe.db.get_value("Student", student.name, "niveau_actuel"), "Licence 2")
        # Revérifier : les résultats manquent toujours.
        self.assertTrue(annuel.reverifier(res["name"]))
        # Réinscrire à nouveau dans une autre classe la même année : déplacée, toujours une seule inscription.
        res = annuel.reinscrire(student.name, self.annee.name, self.fos.name, "Licence 1")
        self.assertEqual(res["action"], "deplacee")
        self.assertEqual(frappe.db.count("Academic Reregistration",
                                         {"student": student.name, "academic_year": self.annee.name}), 1)
        self.assertTrue(frappe.db.exists("Reregistration Course Item", {"parent": res["name"]}),
                        "UE de la nouvelle classe")

    def test_reinscription_en_masse(self):
        etudiants = [make_student(self.fos, self.l1).name for _ in range(2)]
        bilan = annuel.reinscrire_selection(frappe.as_json(etudiants), self.annee.name)
        self.assertEqual((bilan["reinscrits"], bilan["a_completer"], bilan["erreurs"]), (2, 2, []))
        bilan = annuel.reinscrire_selection(etudiants, self.annee.name)
        self.assertEqual((bilan["reinscrits"], bilan["inchanges"]), (0, 2))
        bilan = annuel.reinscrire_selection(["ETUDIANT-INEXISTANT"], self.annee.name)
        self.assertEqual(len(bilan["erreurs"]), 1, "une erreur n'arrête pas les autres")

    def test_inscription_refusee_pour_un_etudiant_deja_connu(self):
        student = make_student(self.fos, self.l1)
        annuel.inscrire_annee(student.name, self.annee_precedente.name, self.fos.name, "Licence 1", annuel.INSCRIPTION)
        with self.assertRaises(frappe.ValidationError) as ctx:
            frappe.get_doc({
                "doctype": "Inscription Academique", "nom_prenom": f"{student.nom} {student.prenom}",
                "email": student.email, "date_naissance": "2000-01-01", "lieu_naissance": "Dschang",
                "telephone": "+237677000000", "sexe": "Masculin", "annee_academique": self.annee.name,
                "filiere": self.fos.name, "classe": "Licence 2",
            }).insert()
        self.assertIn("liste-des-inscriptions?student=", str(ctx.exception))

    def test_permissions(self):
        student = make_student(self.fos, self.l1)
        frappe.set_user(make_user_with_role("Teacher").name)
        for appel in (lambda: annuel.reinscrire(student.name, self.annee.name),
                      lambda: annuel.reinscrire_selection([student.name], self.annee.name),
                      lambda: annuel.proposition_reinscription(student.name, self.annee.name)):
            with self.assertRaises(frappe.PermissionError):
                appel()
