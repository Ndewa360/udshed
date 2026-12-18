# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Tests des inscriptions hors candidature (page « Liste des inscriptions »).

Couvre :
  - import Excel et CSV (simulation puis validation) ;
  - matricules générés (format des réglages) et matricules existants conservés ;
  - doublons (fichier, matricule, e-mail, identité), dossiers réutilisés,
    inscriptions déjà présentes ou d'une autre année ;
  - bilan (importées / ignorées / rejetées + motif) ;
  - export Excel et CSV filtré, sans écriture ;
  - parcours « arrivée en cours d'année » : matricule généré au
    téléchargement de la fiche, une seule fois ;
  - permissions.
"""

import csv
import io
import re
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.udshed.tests.outils_modules import exige_module
from openpyxl import load_workbook

from udshed.api import inscription_import_export as module
from udshed.api.inscription_import_export import (
    _lire_fichier,
    _traiter_import,
    exporter_inscriptions,
    generer_matricule_et_fiche,
    importer_inscriptions,
    lister_inscriptions,
    telecharger_modele_import,
)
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
    suppress_commits,
)

ENTETES = [
    "Matricule", "Nom", "Prénom", "Sexe", "Date de naissance", "Lieu de naissance",
    "Email", "Téléphone", "Filière", "Niveau", "Année académique",
]


class TestImportExportInscriptions(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        # Chaque import crée des comptes : la limite anti-abus de Frappe (60 comptes / heure) serait atteinte
        # par l'ensemble des tests de la classe (une seule transaction).
        limite = frappe.local.conf.get("throttle_user_limit")
        frappe.local.conf["throttle_user_limit"] = 100000
        self.addCleanup(lambda: frappe.local.conf.pop("throttle_user_limit") if limite is None
                        else frappe.local.conf.update(throttle_user_limit=limite))
        self.annee = make_academic_year("2026", "2027")
        self.annee_precedente = make_academic_year("2025", "2026")
        frappe.db.set_single_value("Udshed Setting", "current_year", self.annee.name)

        self.fos = make_field_of_study(make_faculty())
        self.niveau = make_level(self.fos, level="Licence 1")
        self.fos_b = make_field_of_study(make_faculty())
        self.niveau_b = make_level(self.fos_b, level="Licence 2", order=2)
        self.tu = make_teaching_unit(make_course(), self.annee, self.fos, self.niveau)

        self.fichiers = []
        patcher = patch.object(module, "_envoyer_email_matricule_async")
        self.email = patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        frappe.set_user("Administrator")
        for nom in self.fichiers:
            if frappe.db.exists("File", nom):
                frappe.delete_doc("File", nom, ignore_permissions=True, force=True)

    # ------------------------------------------------------------------ #
    #  Helpers
    # ------------------------------------------------------------------ #
    def _ligne(self, matricule="", nom=None, prenom="Jean", sexe="M", naissance="15/03/2004",
               email=None, filiere=None, niveau="Licence 1", annee=""):
        _COMPTEUR["n"] += 1
        n = _COMPTEUR["n"]
        return [
            matricule, nom or f"IMPORT{n}", prenom, sexe, naissance, "Dschang",
            email if email is not None else f"import{n}@udshed.test", "655000000",
            filiere or self.fos.name, niveau, annee,
        ]

    def _fichier(self, lignes, format="csv"):
        if format == "csv":
            flux = io.StringIO()
            csv.writer(flux, delimiter=";").writerows([ENTETES, *lignes])
            contenu = ("﻿" + flux.getvalue()).encode("utf-8")
        else:
            from frappe.utils.xlsxutils import make_xlsx

            contenu = make_xlsx([ENTETES, *lignes], "Étudiants").getvalue()
        doc = frappe.get_doc({
            "doctype": "File",
            "file_name": f"import_test_{frappe.generate_hash(length=8)}.{format}",
            "content": contenu,
            "is_private": 1,
        }).insert(ignore_permissions=True)
        self.fichiers.append(doc.name)
        return doc.file_url

    def _importer(self, lignes, format="csv", valider=1, annee=None):
        file_url = self._fichier(lignes, format)
        with suppress_commits():
            return importer_inscriptions(file_url, annee_academique=annee or self.annee.name, valider=valider)

    def _bilan(self, lignes):
        return _traiter_import([ENTETES, *lignes], self.annee.name, executer=True)

    def _ia_manuelle(self, **valeurs):
        _COMPTEUR["n"] += 1
        n = _COMPTEUR["n"]
        doc = frappe.get_doc({
            "doctype": "Inscription Academique",
            "nom_prenom": f"MANUEL{n} Paul",
            "email": f"manuel{n}@udshed.test",
            "date_naissance": "2003-05-02",
            "lieu_naissance": "Douala",
            "telephone": "+237677000000",
            "sexe": "Masculin",
            "annee_academique": self.annee.name,
            "filiere": self.fos.name,
            "classe": "Licence 1",
            **valeurs,
        })
        doc.insert()
        return doc

    def _prefixe(self):
        from udshed.utils import matricule

        return matricule.gabarit(self.annee.name, filiere=self.fos.name)[0]

    # ------------------------------------------------------------------ #
    #  Import
    # ------------------------------------------------------------------ #
    def test_import_csv_simulation_puis_validation(self):
        lignes = [self._ligne(), self._ligne(sexe="F", prenom="Marie")]
        avant = frappe.db.count("Inscription Academique")

        simulation = self._importer(lignes, valider=0)
        self.assertFalse(simulation["valide"])
        self.assertEqual(simulation["importees"], 2)
        self.assertEqual({l["statut"] for l in simulation["lignes"]}, {"À importer"})
        self.assertEqual(frappe.db.count("Inscription Academique"), avant, "la simulation n'écrit rien")

        bilan = self._importer(lignes)
        self.assertTrue(bilan["valide"])
        self.assertEqual((bilan["importees"], bilan["ignorees"], bilan["rejetees"]), (2, 0, 0))

        matricules = [l["matricule"] for l in bilan["lignes"]]
        for m in matricules:
            self.assertRegex(m, rf"^{self._prefixe()}\d{{3}}$")
        numeros = sorted(int(m[3:]) for m in matricules)
        self.assertEqual(numeros[1], numeros[0] + 1, "matricules consécutifs et uniques")

        for m in matricules:
            student = frappe.get_doc("Student", {"matricule": m})
            self.assertTrue(frappe.db.exists("User", student.email), "compte utilisateur créé")
            self.assertEqual(student.utilisateur, student.email)
            self.assertTrue(frappe.db.exists(
                "Academic Reregistration", {"student": student.name, "academic_year": self.annee.name}
            ), "inscrit aux UE")
            ia = frappe.get_doc("Inscription Academique", {"matricule": m})
            self.assertFalse(ia.dossier_origine)
        self.assertEqual(self.email.call_count, 2, "un e-mail par étudiant importé")
        self.assertEqual(frappe.get_doc("Student", {"matricule": matricules[1]}).sexe, "Femme")

    def test_import_xlsx_matricule_existant_conserve(self):
        matricule = f"OLD{frappe.generate_hash(length=6).upper()}"
        bilan = self._importer([self._ligne(matricule=matricule.lower())], format="xlsx")
        self.assertEqual(bilan["importees"], 1, bilan)
        self.assertEqual(bilan["lignes"][0]["matricule"], matricule)
        self.assertTrue(frappe.db.exists("Student", {"matricule": matricule}))
        self.assertTrue(frappe.db.exists("Inscription Academique", {"matricule": matricule}))

    def test_lecture_xlsx_et_csv_identiques(self):
        lignes = [self._ligne()]
        self.assertEqual(
            [str(v or "") for v in _lire_fichier(self._fichier(lignes, "xlsx"))[1]],
            [str(v or "") for v in _lire_fichier(self._fichier(lignes, "csv"))[1]],
        )

    def test_doublons_dans_le_fichier(self):
        premiere = self._ligne()
        meme_email = self._ligne(email=premiere[6])
        meme_identite = self._ligne(nom=premiere[1], prenom=premiere[2])
        bilan = self._bilan([premiere, meme_email, meme_identite])
        self.assertEqual([l["statut"] for l in bilan["lignes"]], ["Importée", "Rejetée", "Rejetée"])
        self.assertIn("Doublon dans le fichier", bilan["lignes"][1]["motif"])
        self.assertIn("ligne 2", bilan["lignes"][1]["motif"])
        self.assertIn("identité", bilan["lignes"][2]["motif"])

    def test_etudiant_existant_reutilise_sans_changer_son_matricule(self):
        student = make_student(self.fos, self.niveau)
        nb_students = frappe.db.count("Student")
        # Même identité (nom, prénom, naissance), e-mail du fichier différent
        ligne = self._ligne(nom=student.nom, prenom=student.prenom, naissance="01/01/2000",
                            email=f"autre{_COMPTEUR['n']}@udshed.test")
        bilan = self._bilan([ligne])
        self.assertEqual(bilan["importees"], 1, bilan)
        self.assertEqual(bilan["lignes"][0]["statut"], "Réinscrite")
        self.assertEqual(bilan["lignes"][0]["matricule"], student.matricule)
        self.assertIn("Étudiant existant", bilan["lignes"][0]["motif"])
        self.assertEqual(frappe.db.count("Student"), nb_students, "aucun Student dupliqué")
        self.assertEqual(frappe.db.get_value("Student", student.name, "matricule"), student.matricule)
        # Inscription annuelle (pas de nouvelle inscription initiale)
        self.assertEqual(frappe.db.get_value(
            "Academic Reregistration", {"student": student.name, "academic_year": self.annee.name},
            "origine_inscription"), "Import annuel")
        self.assertFalse(frappe.db.exists(
            "Inscription Academique", {"matricule": student.matricule, "annee_academique": self.annee.name}
        ))

    def test_reimport_inscription_existante_ignoree(self):
        lignes = [self._ligne(), self._ligne()]
        premier = self._bilan(lignes)
        avant = frappe.db.count("Inscription Academique")
        second = self._bilan(lignes)
        self.assertEqual(second["ignorees"], 2, second)
        self.assertEqual(frappe.db.count("Inscription Academique"), avant)
        self.assertEqual(
            [l["matricule"] for l in second["lignes"]], [l["matricule"] for l in premier["lignes"]],
            "les matricules ne changent pas à la réimportation",
        )
        # Même étudiant avec son matricule explicite : ignoré aussi
        avec_matricule = list(lignes[0])
        avec_matricule[0] = premier["lignes"][0]["matricule"]
        self.assertEqual(self._bilan([avec_matricule])["lignes"][0]["statut"], "Ignorée")

    def test_import_annuel_reinscrit_l_etudiant_d_une_annee_precedente(self):
        ligne = self._ligne(annee=self.annee_precedente.name)
        premier = self._bilan([ligne])
        self.assertEqual(premier["importees"], 1)
        matricule = premier["lignes"][0]["matricule"]
        student = frappe.db.get_value("Student", {"matricule": matricule}, "name")
        nb_students = frappe.db.count("Student")

        nouvelle = list(ligne)
        nouvelle[10] = self.annee.name
        nouvelle[8], nouvelle[9] = self.fos_b.name, "Licence 2"
        simulation = _traiter_import([ENTETES, nouvelle], self.annee.name, executer=False)
        self.assertEqual(simulation["lignes"][0]["statut"], "À réinscrire")
        self.assertEqual(simulation["reinscrits"], 1)

        bilan = self._bilan([nouvelle])
        # L'étudiant est permanent : même Student, même matricule ; nouvelle inscription annuelle.
        self.assertEqual(bilan["lignes"][0]["statut"], "Réinscrite", bilan)
        self.assertEqual(bilan["lignes"][0]["matricule"], matricule)
        self.assertEqual((bilan["reinscrits"], bilan["nouveaux"]), (1, 0))
        self.assertEqual(frappe.db.count("Student"), nb_students)
        r = frappe.db.get_value("Academic Reregistration", {"student": student, "academic_year": self.annee.name},
                                ["filiere", "niveau", "origine_inscription", "a_completer", "elements_a_completer"],
                                as_dict=True)
        self.assertEqual((r.filiere, r.niveau, r.origine_inscription), (self.fos_b.name, "Licence 2", "Import annuel"))
        # Pas de résultats l'an dernier : marquée « À compléter » (information)
        self.assertTrue(r.a_completer)
        self.assertTrue(bilan["lignes"][0]["a_completer"])
        self.assertIn(self.annee_precedente.name, r.elements_a_completer)
        # La fiche étudiant suit la dernière inscription annuelle ; l'année précédente est conservée.
        self.assertEqual(frappe.db.get_value("Student", student, ["filiere", "niveau_actuel"]),
                         (self.fos_b.name, "Licence 2"))
        self.assertTrue(frappe.db.exists("Academic Reregistration",
                                         {"student": student, "academic_year": self.annee_precedente.name}))

    def test_import_annuel_change_de_classe_dans_la_meme_annee(self):
        """Déjà inscrit cette année dans une autre classe : désinscrit de l'ancienne, inscrit dans la nouvelle."""
        ligne = self._ligne()
        matricule = self._bilan([ligne])["lignes"][0]["matricule"]
        student = frappe.db.get_value("Student", {"matricule": matricule}, "name")
        autre = list(ligne)
        autre[8], autre[9] = self.fos_b.name, "Licence 2"
        bilan = self._bilan([autre])
        self.assertEqual(bilan["lignes"][0]["statut"], "Déplacée", bilan)
        self.assertEqual(bilan["deplaces"], 1)
        inscriptions = frappe.get_all("Academic Reregistration",
                                      filters={"student": student, "academic_year": self.annee.name},
                                      fields=["filiere", "niveau", "historique_classes", "origine_inscription"])
        self.assertEqual(len(inscriptions), 1, "une seule inscription par année")
        self.assertEqual((inscriptions[0].filiere, inscriptions[0].niveau), (self.fos_b.name, "Licence 2"))
        self.assertIn(self.fos.name, inscriptions[0].historique_classes)
        self.assertEqual(inscriptions[0].origine_inscription, "Inscription", "l'année d'entrée reste une inscription")
        self.assertEqual(frappe.db.get_value("Student", student, "filiere"), self.fos_b.name)

    def test_conflit_matricule_et_email(self):
        a = make_student(self.fos, self.niveau)
        b = make_student(self.fos, self.niveau)
        bilan = self._bilan([self._ligne(matricule=a.matricule, email=b.email)])
        self.assertEqual(bilan["lignes"][0]["statut"], "Rejetée")
        self.assertIn("Conflit", bilan["lignes"][0]["motif"])

    def test_lignes_invalides_rejetees_avec_motif(self):
        bilan = self._bilan([
            self._ligne(sexe="X"),
            self._ligne(filiere="FILIERE-INCONNUE"),
            self._ligne(niveau="Doctorat 9"),
            self._ligne(email="pas-un-email"),
            self._ligne(naissance="31/02/2004"),
            self._ligne(matricule="!!"),
            self._ligne(annee="1990-1991"),
        ])
        self.assertEqual(bilan["rejetees"], 7)
        motifs = [l["motif"] for l in bilan["lignes"]]
        for attendu, motif in zip(
            ["Sexe invalide", "Filière inconnue", "Niveau", "E-mail", "Date de naissance", "Matricule invalide", "Année académique inconnue"],
            motifs,
        ):
            self.assertIn(attendu, motif)

    def test_colonnes_obligatoires_absentes(self):
        with self.assertRaises(frappe.ValidationError):
            _traiter_import([["Nom", "Prénom"], ["A", "B"]], self.annee.name, executer=False)

    def test_modele_import(self):
        telecharger_modele_import("xlsx")
        wb = load_workbook(io.BytesIO(frappe.response["filecontent"]))
        self.assertEqual(wb.sheetnames, ["Étudiants", "Instructions", "Filières"])
        self.assertEqual([c.value for c in wb["Étudiants"][1]][:len(ENTETES)], ENTETES)
        telecharger_modele_import("csv")
        self.assertTrue(frappe.response["filecontent"].decode("utf-8-sig").startswith("Matricule;Nom;"))

    # ------------------------------------------------------------------ #
    #  Arrivée en cours d'année
    # ------------------------------------------------------------------ #
    def test_matricule_genere_au_telechargement_une_seule_fois(self):
        ia = self._ia_manuelle()
        self.assertFalse(ia.matricule)
        self.assertIn(
            ia.name,
            [r["inscription"] for r in lister_inscriptions(
                annee_academique=self.annee.name, statut=module.ETAT_ATTENTE)["rows"]],
        )

        with suppress_commits():
            premier = generer_matricule_et_fiche(ia.name)
            second = generer_matricule_et_fiche(ia.name)
        self.assertRegex(premier["matricule"], rf"^{self._prefixe()}\d{{3}}$")
        self.assertEqual(second["matricule"], premier["matricule"])
        self.assertIn("telecharger_fiche_inscription?nom=", premier["pdf_url"])
        self.assertEqual(self.email.call_count, 1, "pas de second e-mail")
        student = frappe.get_doc("Student", {"matricule": premier["matricule"]})
        self.assertEqual((student.nom, student.prenom), (ia.nom_prenom.split()[0], "Paul"))
        self.assertTrue(frappe.db.exists("Academic Reregistration", {"student": student.name}))

    def test_filtre_origine_inscrits_en_cours_d_annee(self):
        """Page « Inscriptions en cours d'année » : seulement les inscriptions hors candidature."""
        ia = self._ia_manuelle()
        a = self.annee.name
        hors = [r["inscription"] for r in lister_inscriptions(annee_academique=a, origine=module.ORIGINE_HORS_CANDIDATURE)["rows"]]
        candid = [r["inscription"] for r in lister_inscriptions(annee_academique=a, origine=module.ORIGINE_CANDIDATURE)["rows"]]
        self.assertIn(ia.name, hors)
        self.assertNotIn(ia.name, candid)
        self.assertTrue(all(not r["dossier_origine"] for r in lister_inscriptions(
            annee_academique=a, origine=module.ORIGINE_HORS_CANDIDATURE)["rows"]))
        self.assertTrue(all(r["dossier_origine"] for r in lister_inscriptions(
            annee_academique=a, origine=module.ORIGINE_CANDIDATURE)["rows"]))

    def test_filtres_cycle_et_etudiants_par_annee(self):
        """Filtre « Cycle » de la liste et filtre « Année / Niveau » de la liste Student."""
        from udshed.udshed.doctype.student.student import etudiants_par_annee

        bilan = self._importer([self._ligne()])
        matricule = bilan["lignes"][0]["matricule"]
        ia = frappe.db.get_value("Inscription Academique", {"matricule": matricule}, "name")
        a = self.annee.name
        self.assertIn(ia, [r["inscription"] for r in lister_inscriptions(annee_academique=a, cycle="Licence")["rows"]])
        self.assertNotIn(ia, [r["inscription"] for r in lister_inscriptions(annee_academique=a, cycle="Master")["rows"]])
        self.assertTrue(all(r["niveau"].startswith("Licence")
                            for r in lister_inscriptions(annee_academique=a, cycle="Licence")["rows"]))

        student = frappe.db.get_value("Student", {"matricule": matricule}, "name")
        self.assertIn(student, etudiants_par_annee(self.annee.name))
        self.assertIn(student, etudiants_par_annee(self.annee.name, "Licence 1"))
        self.assertNotIn(student, etudiants_par_annee(self.annee.name, "Licence 2"))
        self.assertIn(student, etudiants_par_annee(niveau="Licence 1"))
        autre = "2024-2025" if self.annee.name != "2024-2025" else "2023-2024"
        self.assertNotIn(student, etudiants_par_annee(autre))

    def test_saisie_manuelle_niveau_invalide(self):
        with self.assertRaises(frappe.ValidationError):
            self._ia_manuelle(classe="Niveau inexistant")

    def test_saisie_manuelle_controles_de_coherence(self):
        """Année en liste (année inexistante refusée), date de naissance passée, doublon de l'année refusé."""
        with self.assertRaises(frappe.LinkValidationError):
            self._ia_manuelle(annee_academique="1990-1991")
        with self.assertRaises(frappe.ValidationError):
            self._ia_manuelle(date_naissance=frappe.utils.add_days(frappe.utils.nowdate(), 3))
        ia = self._ia_manuelle()
        with self.assertRaises(frappe.ValidationError):
            self._ia_manuelle(email=ia.email.upper())  # même e-mail, même année

    @exige_module("finances")
    def test_frais_generes_sans_ue_puis_inscription_aux_ue(self):
        """Classe sans grille : l'étudiant reçoit ses frais tout de suite ; ses UE une fois la grille saisie."""
        frais = frappe.get_doc({"doctype": "Frais Scolarite", "academic_year": self.annee.name, "libelle": "Tranche 1",
                                "montant": 100000, "date_echeance": frappe.utils.add_days(frappe.utils.nowdate(), 30),
                                "filiere": self.fos_b.name, "niveau": "Licence 2", "actif": 1}).insert(ignore_permissions=True)
        ia = self._ia_manuelle(filiere=self.fos_b.name, classe="Licence 2")
        with suppress_commits():
            res = generer_matricule_et_fiche(ia.name)
        student = frappe.db.get_value("Student", {"matricule": res["matricule"]}, "name")
        self.assertTrue(frappe.db.exists("Echeance Etudiant", {"student": student, "frais": frais.name}))
        # Inscrit pour l'année (compté parmi les inscrits) mais encore sans UE.
        reinscription = frappe.db.get_value("Academic Reregistration",
                                            {"student": student, "academic_year": self.annee.name}, "name")
        self.assertTrue(reinscription)
        self.assertIn(reinscription, module.inscriptions_sans_ue(self.annee.name))
        self.assertEqual(frappe.db.count("Echeance Etudiant", {"student": student, "frais": frais.name}), 1,
                         "frais générés une seule fois")
        # Après l'enregistrement du dossier, filière / niveau / année ne changent plus sur la fiche.
        ia.reload()
        ia.classe = "Licence 1"
        with self.assertRaises(frappe.ValidationError):
            ia.save()
        # La grille est saisie : l'étudiant est rattaché à ses UE.
        make_teaching_unit(make_course(), self.annee, self.fos_b, self.niveau_b)
        self.assertGreaterEqual(module.inscrire_sans_ue(self.annee.name)["inscrits"], 1)
        self.assertTrue(frappe.db.exists("Reregistration Course Item", {"parent": reinscription}))
        self.assertNotIn(reinscription, module.inscriptions_sans_ue(self.annee.name))

    @exige_module("finances")
    def test_import_genere_les_frais(self):
        frais = frappe.get_doc({"doctype": "Frais Scolarite", "academic_year": self.annee.name, "libelle": "Tranche 1",
                                "montant": 50000, "date_echeance": frappe.utils.add_days(frappe.utils.nowdate(), 30),
                                "filiere": self.fos.name, "actif": 1}).insert(ignore_permissions=True)
        bilan = self._bilan([self._ligne()])
        student = frappe.db.get_value("Student", {"matricule": bilan["lignes"][0]["matricule"]}, "name")
        self.assertEqual(frappe.db.count("Echeance Etudiant", {"student": student, "frais": frais.name}), 1)

    # ------------------------------------------------------------------ #
    #  Export
    # ------------------------------------------------------------------ #
    def test_export_csv_et_xlsx_respectent_les_filtres(self):
        self._bilan([self._ligne(), self._ligne(filiere=self.fos_b.name, niveau="Licence 2")])
        avant = frappe.db.sql("SELECT name, matricule FROM `tabInscription Academique` ORDER BY name")

        exporter_inscriptions(format="csv", filiere=self.fos.name, annee_academique=self.annee.name)
        lignes = list(csv.reader(io.StringIO(frappe.response["filecontent"].decode("utf-8-sig")), delimiter=";"))
        self.assertEqual(lignes[0][0], "Matricule")
        self.assertIn("État de l'inscription", lignes[0])
        self.assertTrue(len(lignes) > 1)
        idx = lignes[0].index("Code filière")
        self.assertEqual({l[idx] for l in lignes[1:]}, {self.fos.name})

        exporter_inscriptions(format="xlsx", filiere=self.fos_b.name, niveau="Licence 2", annee_academique=self.annee.name)
        ws = load_workbook(io.BytesIO(frappe.response["filecontent"])).active
        rows = list(ws.iter_rows(values_only=True))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][rows[0].index("Code filière")], self.fos_b.name)

        exporter_inscriptions(format="csv", filiere=self.fos.name, annee_academique=self.annee.name,
                              recherche="aucun-resultat-xyz")
        self.assertEqual(len(frappe.response["filecontent"].decode("utf-8-sig").strip().splitlines()), 1)

        self.assertEqual(
            frappe.db.sql("SELECT name, matricule FROM `tabInscription Academique` ORDER BY name"), avant,
            "l'export ne crée ni ne modifie rien",
        )

    # ------------------------------------------------------------------ #
    #  Permissions
    # ------------------------------------------------------------------ #
    def test_permissions(self):
        sans_droit = make_user_with_role("Teacher")
        frappe.set_user(sans_droit.name)
        with self.assertRaises(frappe.PermissionError):
            exporter_inscriptions(format="csv")
        with self.assertRaises(frappe.PermissionError):
            importer_inscriptions("/private/files/inexistant.csv")
        with self.assertRaises(frappe.PermissionError):
            telecharger_modele_import()

        # Comptable : lecture/export oui, import non
        frappe.set_user("Administrator")
        comptable = make_user_with_role("Comptable")
        frappe.set_user(comptable.name)
        exporter_inscriptions(format="csv")
        with self.assertRaises(frappe.PermissionError):
            importer_inscriptions("/private/files/inexistant.csv")

        # Registration Manager : import autorisé
        frappe.set_user("Administrator")
        responsable = make_user_with_role("Registration Manager")
        file_url = self._fichier([self._ligne()])
        frappe.db.set_value("File", {"file_url": file_url}, "owner", responsable.name)
        frappe.set_user(responsable.name)
        with suppress_commits():
            bilan = importer_inscriptions(file_url, annee_academique=self.annee.name, valider=1)
        self.assertEqual(bilan["importees"], 1, bilan)
        self.assertTrue(re.match(rf"^{self._prefixe()}\d{{3}}$", bilan["lignes"][0]["matricule"]))
