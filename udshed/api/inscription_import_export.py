# -*- coding: utf-8 -*-
"""Inscriptions hors candidature : arrivée en cours d'année, import et export.

Page « Liste des inscriptions » :
  - liste et export (Excel / CSV) des Inscription Academique filtrées, dans
    le respect des permissions Frappe ;
  - modèle d'importation et import (Excel / CSV) d'étudiants en masse.

Formulaire « Inscription Academique » :
  - un responsable saisit un étudiant arrivé en cours d'année ; son
    matricule (format des réglages, ex. 26C095) est généré au téléchargement de la fiche.

Les deux parcours partagent `finaliser_inscription_hors_candidature` :
matricule unique, Student, inscription aux UE, compte utilisateur, e-mail —
comme le parcours de candidature (udshed.api.inscription).
"""

import csv
import io
import re
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import cint, cstr, getdate, nowdate, validate_email_address

from udshed.api.inscription import (
    _annee_academique_courante,
    _auto_enroll_student_bulk,
    _cree_compte_utilisateur,
    _envoyer_email_matricule_async,
    _generer_matricule_atomique,
    _normaliser_texte,
    _telephone_237,
)

ROLES_GESTION = ("System Manager", "Registration Manager", "Agent de scolarité")
VERROU = "udshed_inscription_hors_candidature"
MAX_LIGNES_IMPORT = 2000

STATUT_INSCRIT = "Inscrit"
STATUT_EN_ATTENTE = "En attente de matricule"
STATUT_SANS_FICHE = "Sans inscription académique"

ORIGINE_CANDIDATURE = "Candidature"
ORIGINE_HORS_CANDIDATURE = "Hors candidature"

_RE_MATRICULE = re.compile(r"^[A-Z0-9][A-Z0-9/_-]{2,29}$")

# (clé, en-tête du modèle, obligatoire, aide)
COLONNES = [
    ("matricule", "Matricule", False,
     "Laisser vide pour un nouvel étudiant : son matricule (format des réglages, ex. 26C095) est "
     "généré à l'import. Renseigner uniquement pour un étudiant qui possède déjà un matricule."),
    ("nom", "Nom", True, "Nom de famille."),
    ("prenom", "Prénom", True, "Prénom(s)."),
    ("sexe", "Sexe", True, "M ou F (Masculin / Féminin)."),
    ("date_naissance", "Date de naissance", True, "Format JJ/MM/AAAA (ex. 15/03/2004)."),
    ("lieu_naissance", "Lieu de naissance", True, ""),
    ("email", "Email", True, "Adresse unique de l'étudiant : identifiant de son compte."),
    ("telephone", "Téléphone", True, "Sans indicatif, +237 est ajouté automatiquement."),
    ("filiere", "Filière", True, "Code ou libellé de la filière (voir l'onglet « Filières »)."),
    ("niveau", "Niveau", True, "Niveau de la filière, ex. Licence 1 (voir l'onglet « Filières »)."),
    ("annee_academique", "Année académique", False,
     "Ex. 2025-2026. Vide : année choisie dans la fenêtre d'importation."),
    ("nationalite", "Nationalité", False, ""),
    ("region_origine", "Région d'origine", False, ""),
    ("nom_prenom_pere", "Nom et prénom du père", False, ""),
    ("pere_telephone", "Téléphone du père", False, ""),
    ("nom_prenom_mere", "Nom et prénom de la mère", False, ""),
    ("telephone_mere", "Téléphone de la mère", False, ""),
    ("nom_prenom_sponsor", "Nom et prénom du sponsor", False, ""),
    ("telephone_sponsor", "Téléphone du sponsor", False, ""),
    ("dernier_etablissement", "Dernier établissement fréquenté", False, ""),
    ("type_admission", "Type d'admission", False,
     "Entrée directe à un niveau supérieur : Admission sur titre, Transfert LMD, Validation des acquis, ou Reprise "
     "de l'historique (niveaux suivis dans l'établissement avant Udshed). Vide : première année, ou reprise de "
     "l'historique pour un nouvel étudiant inscrit à un niveau supérieur."),
    ("niveaux_reconnus", "Niveaux reconnus", False,
     "Niveaux acquis avant le niveau du fichier, ex. « Licence 1, Licence 2 ». Vide : tous les niveaux qui le "
     "précèdent. Proposés au doyen, qui les valide."),
]
CHAMPS_OPTIONNELS_IA = [
    "nationalite", "region_origine", "nom_prenom_pere", "pere_telephone",
    "nom_prenom_mere", "telephone_mere", "nom_prenom_sponsor", "telephone_sponsor",
    "dernier_etablissement", "type_admission", "niveaux_reconnus",
]
CHAMPS_TELEPHONE = ("telephone", "pere_telephone", "telephone_mere", "telephone_sponsor")

# Champs « parents » de la page : candidature -> Inscription Academique
PARENTS_CANDIDATURE_VERS_IA = {
    "father_name": "nom_prenom_pere",
    "father_phone": "pere_telephone",
    "father_profession": "pere_profession",
    "father_email": None,
    "father_city": "pere_ville",
    "father_country": None,
    "mother_name": "nom_prenom_mere",
    "mother_phone": "telephone_mere",
    "mother_profession": "profession_mere",
    "mother_email": None,
    "mother_city": "mere_ville",
    "mother_country": None,
    "sponsor_name": "nom_prenom_sponsor",
    "sponsor_phone": "telephone_sponsor",
    "sponsor_profession": "profession_sponsor",
    "sponsor_email": None,
    "sponsor_city": "sponsor_ville",
    "sponsor_country": None,
    "parent_phone": None,
    "email_parent": None,
}


# ====================================================================== #
#  Liste des inscriptions (page) et export
# ====================================================================== #
ETAT_NOUVEAU, ETAT_REINSCRIT, ETAT_A_COMPLETER = "Inscrit (nouveau)", "Réinscrit", "À compléter"
ETAT_ATTENTE, ETAT_NON_INSCRIT = "En attente de matricule", "Non inscrit"
ETATS = (ETAT_NOUVEAU, ETAT_REINSCRIT, ETAT_A_COMPLETER, ETAT_ATTENTE, ETAT_NON_INSCRIT)


def lister_inscriptions(filiere=None, annee_academique=None, niveau=None, statut=None, origine=None, cycle=None):
    """Étudiants et leur inscription pour l'année (page « Liste des inscriptions »).

    Une ligne par étudiant ACTIF (diplômés de leur cycle et exclus définitivement écartés, sauf s'ils sont
    inscrits cette année), avec l'état de son inscription annuelle, plus les inscriptions de l'année encore
    sans matricule. Compteurs : inscrits a / étudiants b (dans les filtres de classe), par filière et niveau.
    `statut` filtre l'état (ETATS) ; `origine` est conservé pour compatibilité.
    """
    from udshed.utils.session_academique import annee_session

    annee = annee_academique or annee_session() or _annee_academique_courante()
    rows = _lignes_annuelles(annee) if frappe.has_permission("Student", "read") else []

    def dans_classe(r):
        if filiere and r["filiere"] != filiere:
            return False
        if niveau and (r["niveau"] or "") != niveau:
            return False
        return not cycle or (r["niveau"] or "").startswith(cycle)

    portee = [r for r in rows if dans_classe(r)]
    inscrit = lambda r: r["etat"] != ETAT_NON_INSCRIT  # noqa: E731
    par_filiere, par_niveau, par_statut = {}, {}, {}
    for r in portee:
        for cle, dico in ((r["filiere_label"], par_filiere), (r["niveau"] or "Non défini", par_niveau)):
            d = dico.setdefault(cle, {"inscrits": 0, "total": 0})
            d["total"] += 1
            d["inscrits"] += 1 if inscrit(r) else 0
        par_statut[r["etat"]] = par_statut.get(r["etat"], 0) + 1
    visibles = [r for r in portee if (not statut or r["etat"] == statut) and (
        not origine or bool(r["dossier_origine"]) == (origine == ORIGINE_CANDIDATURE))]
    return {
        "annee": annee,
        "rows": visibles,
        "total": len(visibles),
        "inscrits": sum(1 for r in portee if inscrit(r)),
        "etudiants": len(portee),
        "par_filiere": par_filiere,
        "par_niveau": par_niveau,
        "par_statut": par_statut,
        "etats": list(ETATS),
        "annee_courante": _annee_academique_courante(),
        "peut_gerer": _peut_gerer(),
        "peut_exporter": bool(frappe.has_permission("Inscription Academique", "export")),
    }


def _lignes_annuelles(annee):
    from udshed.utils.inscriptions_annuelles import INSCRIPTION, etudiants_inactifs

    etudiants = frappe.get_list(
        "Student", fields=["name", "matricule", "nom", "prenom", "email", "phone", "sexe", "birth_date", "birth_place",
                           "filiere", "niveau_actuel"], limit_page_length=0)
    noms = [s.name for s in etudiants]
    inscriptions = {r.student: r for r in frappe.get_all(
        "Academic Reregistration", filters={"academic_year": annee, "student": ["in", noms or [""]]},
        fields=["name", "student", "filiere", "niveau", "origine_inscription", "a_completer", "elements_a_completer"])}
    # Dossier d'entrée (contacts, parents) : dernière inscription initiale de chaque étudiant.
    champs_parents_ia = sorted({c for c in PARENTS_CANDIDATURE_VERS_IA.values() if c})
    dossiers = {}
    for ia in frappe.get_all("Inscription Academique",
                             filters={"matricule": ["in", [s.matricule for s in etudiants if s.matricule] or [""]]},
                             fields=["name", "matricule", "dossier_origine", "annee_academique"] + champs_parents_ia,
                             order_by="annee_academique asc, creation asc"):
        dossiers[ia.matricule] = ia
    inactifs = etudiants_inactifs()
    libelles = _libelles_filieres({s.filiere for s in etudiants} | {r.filiere for r in inscriptions.values()})
    rows = []
    for s in etudiants:
        r = inscriptions.get(s.name)
        if not r and s.name in inactifs:
            continue
        if r:
            etat = ETAT_A_COMPLETER if r.a_completer else (
                ETAT_NOUVEAU if r.origine_inscription == INSCRIPTION else ETAT_REINSCRIT)
            fil, niv = r.filiere, r.niveau
        else:
            etat, fil, niv = ETAT_NON_INSCRIT, s.filiere, s.niveau_actuel
        ia = dossiers.get(s.matricule) or {}
        rows.append({
            "name": s.name, "student": s.name, "inscription": ia.get("name") or "", "reinscription": r.name if r else "",
            "dossier_origine": ia.get("dossier_origine") or "",
            "nom_complet": " ".join(x for x in [(s.nom or "").upper(), s.prenom] if x),
            "email": s.email or "", "phone": s.phone or "", "sexe": s.sexe or "",
            "date_naissance": cstr(s.birth_date or ""), "lieu_naissance": s.birth_place or "",
            "matricule": s.matricule or s.name, "annee_academique": annee,
            "filiere": fil or "", "filiere_label": libelles.get(fil, fil or "Non défini"), "niveau": niv or "",
            "etat": etat, "statut": etat, "origine": (r.origine_inscription if r else ""),
            "elements_a_completer": (r.elements_a_completer if r else "") or "",
            "examination_centre": "Non défini",
            **{cle: (ia.get(champ) if champ else "") or "" for cle, champ in PARENTS_CANDIDATURE_VERS_IA.items()},
        })
    # Inscriptions de l'année encore sans matricule (nouveaux étudiants à finaliser).
    if frappe.has_permission("Inscription Academique", "read"):
        for i in frappe.get_list("Inscription Academique",
                                 filters={"annee_academique": annee, "matricule": ["is", "not set"]},
                                 fields=["name", "dossier_origine", "nom_prenom", "email", "telephone", "sexe",
                                         "date_naissance", "lieu_naissance", "filiere", "classe"] + champs_parents_ia,
                                 limit_page_length=0):
            rows.append({
                "name": i.name, "student": "", "inscription": i.name, "reinscription": "",
                "dossier_origine": i.dossier_origine or "", "nom_complet": i.nom_prenom or "", "email": i.email or "",
                "phone": i.telephone or "", "sexe": i.sexe or "", "date_naissance": cstr(i.date_naissance or ""),
                "lieu_naissance": i.lieu_naissance or "", "matricule": "", "annee_academique": annee,
                "filiere": i.filiere or "", "filiere_label": _libelles_filieres({i.filiere}).get(i.filiere, i.filiere or ""),
                "niveau": i.classe or "", "etat": ETAT_ATTENTE, "statut": ETAT_ATTENTE, "origine": "Inscription",
                "elements_a_completer": "", "examination_centre": "Non défini",
                **{cle: (i.get(champ) if champ else "") or "" for cle, champ in PARENTS_CANDIDATURE_VERS_IA.items()},
            })
    rows.sort(key=lambda r: (r["nom_complet"] or "").lower())
    return rows


def _libelles_filieres(codes):
    codes = [c for c in codes if c]
    if not codes:
        return {}
    return {
        f.name: f.name_of_field or f.name
        for f in frappe.get_all(
            "Field of study", filters={"name": ["in", codes]}, fields=["name", "name_of_field"]
        )
    }


COLONNES_EXPORT = [
    ("matricule", "Matricule"),
    ("nom_complet", "Nom et prénom"),
    ("email", "Email"),
    ("phone", "Téléphone"),
    ("sexe", "Sexe"),
    ("date_naissance", "Date de naissance"),
    ("lieu_naissance", "Lieu de naissance"),
    ("annee_academique", "Année académique"),
    ("filiere", "Code filière"),
    ("filiere_label", "Filière"),
    ("niveau", "Niveau"),
    ("etat", "État de l'inscription"),
    ("origine", "Origine"),
    ("elements_a_completer", "À compléter"),
    ("dossier_origine", "N° de dossier"),
]


@frappe.whitelist()
def exporter_inscriptions(
    format="xlsx", filiere=None, annee_academique=None, niveau=None, statut=None, recherche=None,
    origine=None, cycle=None,
):
    """Exporte (Excel ou CSV) les inscriptions affichées sur la page, filtres
    et recherche compris. Lecture seule : aucune donnée n'est créée ni modifiée."""
    frappe.has_permission("Inscription Academique", "export", throw=True)

    rows = lister_inscriptions(filiere, annee_academique, niveau, statut, origine, cycle)["rows"]
    rows = [r for r in rows if _correspond_recherche(r, recherche)]

    data = [[libelle for _cle, libelle in COLONNES_EXPORT]]
    data += [[r.get(cle) or "" for cle, _libelle in COLONNES_EXPORT] for r in rows]

    nom_fichier = "inscriptions_" + nowdate()
    if (format or "").lower() == "csv":
        _repondre_csv(data, nom_fichier)
    else:
        from frappe.utils.xlsxutils import build_xlsx_response

        build_xlsx_response(data, nom_fichier)


def _correspond_recherche(row, recherche):
    """Même recherche que la barre de recherche de la page."""
    q = (recherche or "").strip().lower()
    if not q:
        return True
    cles = (
        "matricule", "nom_complet", "email", "phone", "filiere_label", "niveau",
        "father_name", "mother_name", "sponsor_name",
    )
    return any(q in cstr(row.get(cle)).lower() for cle in cles)


def _repondre_csv(data, nom_fichier):
    flux = io.StringIO()
    writer = csv.writer(flux, delimiter=";")
    for ligne in data:
        writer.writerow([_cellule_csv_sure(v) for v in ligne])
    frappe.response["type"] = "binary"
    frappe.response["filename"] = nom_fichier + ".csv"
    # BOM : accents correctement lus par Excel
    frappe.response["filecontent"] = ("﻿" + flux.getvalue()).encode("utf-8")


def _cellule_csv_sure(valeur):
    """Neutralise l'injection de formule à l'ouverture dans un tableur."""
    texte = cstr(valeur)
    return "'" + texte if texte[:1] in ("=", "@") else texte


# ====================================================================== #
#  Modèle d'importation
# ====================================================================== #
@frappe.whitelist()
def telecharger_modele_import(format="xlsx"):
    _verifier_droits_gestion()
    entetes = [libelle for _cle, libelle, _obl, _aide in COLONNES]
    nom_fichier = "modele_import_inscriptions"

    if (format or "").lower() == "csv":
        _repondre_csv([entetes], nom_fichier)
        return

    from frappe.desk.utils import provide_binary_file

    # Classeur écrit directement (udshed.utils.excel) : make_xlsx(wb=...) change
    # de comportement selon la version de Frappe et plantait en production.
    from udshed.utils.excel import classeur_xlsx

    instructions = [
        ["Colonne", "Obligatoire", "Comment la remplir"],
        *[[libelle, "Oui" if obl else "Non", aide] for _cle, libelle, obl, aide in COLONNES],
        [],
        ["Règles", "", ""],
        ["", "", "Remplir l'onglet « Étudiants » : une ligne par étudiant, sans modifier les en-têtes."],
        ["", "", "Un étudiant déjà enregistré (même matricule, e-mail ou identité) n'est jamais "
                  "dupliqué : son dossier et son matricule sont réutilisés."],
        ["", "", "Une inscription déjà existante pour l'année est signalée et non recréée."],
        ["", "", "Chaque nouvel étudiant est inscrit aux UE de son niveau, reçoit un compte et "
                  "l'e-mail de son matricule (option de la fenêtre d'importation)."],
        ["", "", "Un bilan détaillé (importées / ignorées / rejetées + motif) est affiché avant "
                  "et après la validation."],
    ]
    filieres = [["Code filière", "Filière", "Niveaux acceptés"]]
    for f in frappe.get_all("Field of study", fields=["name", "name_of_field"], order_by="name asc"):
        niveaux = frappe.get_all(
            "Field of study Level", filters={"parent": f.name}, fields=["level"],
            order_by="order asc, level asc",
        )
        filieres.append([f.name, f.name_of_field or "", ", ".join(n.level for n in niveaux if n.level)])
    contenu = classeur_xlsx([
        ([entetes], "Étudiants", [22] * len(entetes)),
        (instructions, "Instructions", [30, 12, 100]),
        (filieres, "Filières", [18, 40, 60]),
    ])

    provide_binary_file(nom_fichier, "xlsx", contenu)


# ====================================================================== #
#  Importation
# ====================================================================== #
@frappe.whitelist(methods=["POST"])
def importer_inscriptions(file_url, annee_academique=None, valider=0, envoyer_email=1):
    """Importe un fichier Excel/CSV d'étudiants.

    valider=0 : simulation (aucune écriture) -> bilan prévisionnel.
    valider=1 : création effective, sérialisée par un verrou (un seul import
    ou génération de matricule hors candidature à la fois).
    """
    _verifier_droits_gestion()
    frappe.has_permission("Inscription Academique", "create", throw=True)

    lignes = _lire_fichier(file_url)
    annee = (annee_academique or "").strip() or _annee_academique_courante()

    if not cint(valider):
        return _traiter_import(lignes, annee, executer=False)

    with _verrou(attente=0):
        try:
            bilan = _traiter_import(lignes, annee, executer=True, envoyer_email=cint(envoyer_email))
            frappe.db.commit()
        except Exception:
            frappe.db.rollback()
            raise
    return bilan


def _lire_fichier(file_url):
    if not file_url:
        frappe.throw(_("Veuillez joindre un fichier."))
    nom = frappe.db.get_value("File", {"file_url": file_url}, "name")
    if not nom:
        frappe.throw(_("Fichier introuvable."))
    fichier = frappe.get_doc("File", nom)
    fichier.check_permission("read")

    extension = (fichier.file_name or file_url).lower().rsplit(".", 1)[-1]
    contenu = fichier.get_content()
    if extension == "xlsx":
        from frappe.utils.xlsxutils import read_xlsx_file_from_attached_file

        if isinstance(contenu, str):
            contenu = contenu.encode("utf-8")
        return read_xlsx_file_from_attached_file(fcontent=contenu) or []
    if extension == "csv":
        from frappe.utils.csvutils import read_csv_content

        return read_csv_content(contenu, use_sniffer=True) or []
    frappe.throw(_("Format non pris en charge : utilisez un fichier Excel (.xlsx) ou CSV (.csv)."))


def _traiter_import(lignes, annee_defaut, executer, envoyer_email=True):
    entetes, donnees, colonnes_ignorees = _decouper_fichier(lignes)
    contexte = _ContexteImport()
    deja_vus = {"matricule": {}, "email": {}, "identite": {}}
    resultats = []

    for numero, brut in donnees:
        valeurs, erreurs = _analyser_ligne(brut, annee_defaut, contexte)
        nom_affiche = f"{valeurs.get('nom', '')} {valeurs.get('prenom', '')}".strip()
        if erreurs:
            resultats.append(_resultat(numero, "Rejetée", valeurs.get("matricule"), nom_affiche, " ; ".join(erreurs)))
            continue

        plan = _planifier(valeurs, deja_vus, numero)
        if plan["action"] in ("ignorer", "rejeter"):
            statut = "Ignorée" if plan["action"] == "ignorer" else "Rejetée"
            resultats.append(_resultat(numero, statut, plan.get("matricule") or valeurs.get("matricule"), nom_affiche, plan["motif"]))
            continue

        if not executer:
            prevu = {"creer": "À importer", "reinscrire": "À réinscrire", "deplacer": "À déplacer"}[plan["action"]]
            r = _resultat(numero, prevu, plan.get("matricule") or "", nom_affiche, plan["motif"])
            r["a_completer"] = bool(plan.get("manques"))
            resultats.append(r)
            continue

        resultats.append(_executer_ligne(numero, valeurs, plan, nom_affiche, envoyer_email))

    compte = lambda *statuts: sum(1 for r in resultats if r["statut"] in statuts)  # noqa: E731
    return {
        "valide": bool(executer),
        "annee_academique": annee_defaut,
        "total": len(resultats),
        # Lignes qui seront / ont été enregistrées : nouveaux, réinscrits, déplacés.
        "importees": compte(*STATUTS_ENREGISTRES),
        "nouveaux": compte("Importée", "À importer"),
        "reinscrits": compte("Réinscrite", "À réinscrire"),
        "deplaces": compte("Déplacée", "À déplacer"),
        "a_completer": sum(1 for r in resultats if r.get("a_completer")),
        "ignorees": compte("Ignorée"),
        "rejetees": compte("Rejetée"),
        "colonnes_ignorees": colonnes_ignorees,
        "lignes": resultats,
    }


STATUTS_ENREGISTRES = ("Importée", "À importer", "Réinscrite", "À réinscrire", "Déplacée", "À déplacer")


def _resultat(numero, statut, matricule, nom, motif):
    return {"ligne": numero, "statut": statut, "matricule": matricule or "", "nom": nom, "motif": motif}


def _executer_ligne(numero, valeurs, plan, nom_affiche, envoyer_email):
    """Crée l'inscription d'une ligne ; une erreur n'annule que cette ligne."""
    point = "udshed_import_ligne"
    nb_messages = len(frappe.local.message_log or [])
    frappe.db.savepoint(point)
    if plan["action"] in ("reinscrire", "deplacer"):
        # Étudiant déjà connu : inscription annuelle dans la classe du fichier (adoption).
        from udshed.utils.inscriptions_annuelles import IMPORT, inscrire_annee

        try:
            _nom, action = inscrire_annee(plan["student"], valeurs["annee_academique"], valeurs["filiere"],
                                          valeurs["niveau"], IMPORT, plan.get("manques") or [])
        except Exception as e:
            frappe.db.rollback(save_point=point)
            if frappe.local.message_log is not None:
                del frappe.local.message_log[nb_messages:]
            if not isinstance(e, frappe.ValidationError):
                frappe.log_error(frappe.get_traceback(), "Import inscriptions")
            return _resultat(numero, "Rejetée", plan.get("matricule"), nom_affiche,
                             re.sub(r"<[^>]+>", "", cstr(e) or e.__class__.__name__))
        r = _resultat(numero, "Déplacée" if action == "deplacee" else "Réinscrite", plan.get("matricule"), nom_affiche,
                      plan["motif"])
        r["a_completer"] = bool(plan.get("manques"))
        # Étudiant déjà connu : acquis antérieurs seulement s'ils sont indiqués dans le fichier.
        from udshed.utils import acquis_anterieurs as acquis

        type_indique = valeurs.get("type_admission") and valeurs["type_admission"] != acquis.PREMIERE_ANNEE
        if type_indique or valeurs.get("niveaux_reconnus"):
            niveaux, _inconnus = acquis.analyser_niveaux(valeurs.get("niveaux_reconnus"), valeurs["filiere"])
            if acquis.proposer(plan["student"], valeurs["filiere"], valeurs["niveau"],
                               valeurs.get("type_admission") or acquis.REPRISE, niveaux or None,
                               valeurs.get("dernier_etablissement")):
                r["motif"] += " — " + _("acquis antérieurs proposés au doyen")
        return r
    try:
        ia = frappe.get_doc({
            "doctype": "Inscription Academique",
            "matricule": plan.get("matricule") or None,
            "nom_prenom": nom_affiche,
            "email": valeurs["email"],
            "date_naissance": valeurs["date_naissance"],
            "lieu_naissance": valeurs["lieu_naissance"],
            "telephone": valeurs["telephone"],
            "sexe": valeurs["sexe"],
            "annee_academique": valeurs["annee_academique"],
            "filiere": valeurs["filiere"],
            "classe": valeurs["niveau"],
            **{c: valeurs[c] for c in CHAMPS_OPTIONNELS_IA if valeurs.get(c)},
        })
        ia.flags.import_annuel = True  # type d'admission vide à un niveau supérieur : reprise de l'historique
        ia.insert()  # permissions Frappe de l'utilisateur sur Inscription Academique
        res = finaliser_inscription_hors_candidature(
            ia, nom=valeurs["nom"], prenom=valeurs["prenom"],
            student=plan.get("student"), envoyer_email=envoyer_email,
        )
    except Exception as e:
        frappe.db.rollback(save_point=point)
        if frappe.local.message_log is not None:
            del frappe.local.message_log[nb_messages:]
        motif = cstr(e) or e.__class__.__name__
        if not isinstance(e, frappe.ValidationError):
            frappe.log_error(frappe.get_traceback(), "Import inscriptions")
        return _resultat(numero, "Rejetée", plan.get("matricule"), nom_affiche, re.sub(r"<[^>]+>", "", motif))

    motif = plan["motif"]
    if res.get("nouveau_matricule"):
        motif = _("Nouvel étudiant — matricule généré : {0}").format(res["matricule"])
    if res.get("ue_ignorees"):
        motif += " — " + res["ue_ignorees"]
    return _resultat(numero, "Importée", res["matricule"], nom_affiche, motif)


def _decouper_fichier(lignes):
    """Repère la ligne d'en-tête et retourne (entêtes, [(n° ligne, {clé: valeur})], ignorées)."""
    lignes = list(lignes or [])
    index_entete = next((i for i, l in enumerate(lignes) if any(cstr(v).strip() for v in (l or []))), None)
    if index_entete is None:
        frappe.throw(_("Le fichier est vide."))

    alias = _alias_colonnes()
    entetes, colonnes_ignorees = [], []
    for valeur in lignes[index_entete]:
        libelle = cstr(valeur).replace("﻿", "").strip()
        cle = alias.get(_cle_entete(libelle))
        entetes.append(cle)
        if libelle and not cle:
            colonnes_ignorees.append(libelle)

    manquantes = [libelle for cle, libelle, obl, _aide in COLONNES if obl and cle not in entetes]
    if manquantes:
        frappe.throw(
            _("Colonnes obligatoires absentes du fichier : {0}. Utilisez le modèle d'importation.").format(
                ", ".join(manquantes)
            )
        )

    donnees = []
    for i, ligne in enumerate(lignes[index_entete + 1:], start=index_entete + 2):
        ligne = list(ligne or [])
        if not any(cstr(v).strip() for v in ligne):
            continue
        donnees.append((i, {cle: ligne[j] if j < len(ligne) else None for j, cle in enumerate(entetes) if cle}))

    if not donnees:
        frappe.throw(_("Le fichier ne contient aucun étudiant."))
    if len(donnees) > MAX_LIGNES_IMPORT:
        frappe.throw(_("Le fichier dépasse {0} lignes : découpez-le en plusieurs fichiers.").format(MAX_LIGNES_IMPORT))
    return entetes, donnees, colonnes_ignorees


def _cle_entete(texte):
    return re.sub(r"[^a-z0-9]+", "_", _normaliser_texte(texte)).strip("_")


def _alias_colonnes():
    alias = {}
    for cle, libelle, _obl, _aide in COLONNES:
        alias[_cle_entete(cle)] = cle
        alias[_cle_entete(libelle)] = cle
    alias.update({
        "prenoms": "prenom",
        "e_mail": "email",
        "adresse_e_mail": "email",
        "adresse_email": "email",
        "courriel": "email",
        "tel": "telephone",
        "classe": "niveau",
        "annee": "annee_academique",
        "genre": "sexe",
        "code_filiere": "filiere",
    })
    return alias


class _ContexteImport:
    """Caches des filières / niveaux / années pour la durée d'un import."""

    def __init__(self):
        self.filieres = {}
        for f in frappe.get_all("Field of study", fields=["name", "name_of_field"]):
            self.filieres[_normaliser_texte(f.name)] = f.name
            if f.name_of_field:
                self.filieres.setdefault(_normaliser_texte(f.name_of_field), f.name)
        self._niveaux = {}
        self._annees = {}

    def filiere(self, valeur):
        return self.filieres.get(_normaliser_texte(valeur))

    def niveaux(self, filiere):
        if filiere not in self._niveaux:
            self._niveaux[filiere] = frappe.get_all(
                "Field of study Level", filters={"parent": filiere}, fields=["name", "level"],
                order_by="order asc, level asc",
            )
        return self._niveaux[filiere]

    def niveau(self, filiere, valeur):
        """Libellé officiel du niveau (même correspondance que _resolve_niveau_grid)."""
        cible = _normaliser_texte(valeur)
        for ligne in self.niveaux(filiere):
            if _normaliser_texte(ligne.level) == cible or cstr(ligne.name) == cstr(valeur).strip():
                return ligne.level
        return None

    def annee_existe(self, annee):
        if annee not in self._annees:
            self._annees[annee] = bool(frappe.db.exists("Academic Year", annee))
        return self._annees[annee]


def _texte(valeur):
    if isinstance(valeur, float) and valeur.is_integer():
        valeur = int(valeur)
    return " ".join(cstr(valeur if valeur is not None else "").split())


def _analyser_ligne(brut, annee_defaut, contexte):
    """Normalise et valide une ligne. Retourne (valeurs, erreurs)."""
    v, erreurs = {}, []
    for cle, _libelle, _obl, _aide in COLONNES:
        if cle != "date_naissance":
            v[cle] = _texte(brut.get(cle))

    v["matricule"] = v["matricule"].upper()
    if v["matricule"] and not _RE_MATRICULE.match(v["matricule"]):
        erreurs.append(_("Matricule invalide « {0} » (lettres, chiffres, / - _ ; 3 à 30 caractères)").format(v["matricule"]))

    for cle, libelle in (("nom", "Nom"), ("prenom", "Prénom"), ("lieu_naissance", "Lieu de naissance")):
        if not v[cle]:
            erreurs.append(_("{0} manquant").format(libelle))

    sexe = _sexe(v["sexe"])
    if not sexe:
        erreurs.append(_("Sexe invalide « {0} » (M ou F)").format(v["sexe"]))
    v["sexe"] = sexe

    v["date_naissance"] = _date(brut.get("date_naissance"))
    if not v["date_naissance"]:
        erreurs.append(_("Date de naissance invalide (format JJ/MM/AAAA)"))
    elif v["date_naissance"] >= date.today():
        erreurs.append(_("Date de naissance dans le futur"))

    email = (validate_email_address(v["email"]) or "").strip().lower() if v["email"] else ""
    if not email:
        erreurs.append(_("E-mail manquant ou invalide « {0} »").format(v["email"]) if v["email"] else _("E-mail manquant"))
    v["email"] = email

    for cle in CHAMPS_TELEPHONE:
        if v.get(cle):
            v[cle] = _telephone_237(v[cle])
    if not v["telephone"]:
        erreurs.append(_("Téléphone manquant"))
    elif len(re.sub(r"\D", "", v["telephone"])) < 8:
        erreurs.append(_("Téléphone invalide « {0} »").format(v["telephone"]))

    filiere = contexte.filiere(v["filiere"]) if v["filiere"] else None
    if not filiere:
        erreurs.append(_("Filière inconnue « {0} »").format(v["filiere"]) if v["filiere"] else _("Filière manquante"))
    else:
        niveau = contexte.niveau(filiere, v["niveau"]) if v["niveau"] else None
        if not niveau:
            valides = ", ".join(n.level for n in contexte.niveaux(filiere) if n.level) or _("aucun niveau configuré")
            erreurs.append(_("Niveau « {0} » inconnu pour la filière {1} (niveaux : {2})").format(v["niveau"], filiere, valides))
        v["niveau"] = niveau
    v["filiere"] = filiere

    from udshed.utils import acquis_anterieurs as acquis

    type_admission = acquis.type_admission_de(v.get("type_admission"))
    if type_admission is None:
        erreurs.append(_("Type d'admission inconnu « {0} » (Admission sur titre, Transfert LMD, Validation des "
                         "acquis, Reprise de l'historique)").format(v.get("type_admission")))
    v["type_admission"] = type_admission or ""
    if v.get("niveaux_reconnus") and filiere:
        trouves, inconnus = acquis.analyser_niveaux(v["niveaux_reconnus"], filiere)
        if inconnus:
            erreurs.append(_("Niveaux reconnus inconnus pour la filière {0} : {1}").format(filiere, ", ".join(inconnus)))
        v["niveaux_reconnus"] = ", ".join(trouves)

    v["annee_academique"] = v["annee_academique"] or annee_defaut
    if not v["annee_academique"]:
        erreurs.append(_("Année académique manquante"))
    elif not contexte.annee_existe(v["annee_academique"]):
        erreurs.append(_("Année académique inconnue « {0} »").format(v["annee_academique"]))

    return v, erreurs


def _sexe(valeur):
    cle = _normaliser_texte(valeur)
    if cle in ("m", "masculin", "homme", "h", "male", "garcon"):
        return "Masculin"
    if cle in ("f", "feminin", "femme", "female", "fille"):
        return "Féminin"
    return None


def _date(valeur):
    if valeur in (None, ""):
        return None
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    if isinstance(valeur, (int, float)):  # numéro de série Excel
        try:
            return date(1899, 12, 30) + timedelta(days=int(valeur))
        except (OverflowError, ValueError):
            return None
    texte = cstr(valeur).strip().split(" ")[0]
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(texte, fmt).date()
        except ValueError:
            continue
    return None


def _cle_identite(nom_complet, date_naissance):
    """Identité = noms (ordre indifférent, sans accents) + date de naissance."""
    mots = sorted(_normaliser_texte(nom_complet).replace("-", " ").split())
    return (" ".join(mots), cstr(getdate(date_naissance)) if date_naissance else "")


def _planifier(v, deja_vus, numero):
    """Décide du sort d'une ligne valide : créer, ignorer ou rejeter.

    Retourne {"action", "motif", "student", "matricule"}. Aucune écriture.
    """
    identite = _cle_identite(f"{v['nom']} {v['prenom']}", v["date_naissance"])
    annee = v["annee_academique"]

    # 1. Doublons à l'intérieur du fichier
    for type_cle, valeur, libelle in (
        ("matricule", v["matricule"], _("matricule")),
        ("email", v["email"], _("e-mail")),
        ("identite", identite, _("identité")),
    ):
        if valeur and valeur in deja_vus[type_cle]:
            return _rejet(_("Doublon dans le fichier ({0} identique à la ligne {1})").format(libelle, deja_vus[type_cle][valeur]))
    for type_cle, valeur in (("matricule", v["matricule"]), ("email", v["email"]), ("identite", identite)):
        if valeur:
            deja_vus[type_cle][valeur] = numero

    # 2. Étudiant déjà enregistré ?
    par_matricule = _student_par_matricule(v["matricule"]) if v["matricule"] else None
    par_email = _student_par_email(v["email"])
    par_identite = _students_par_identite(v["nom"], v["prenom"], v["date_naissance"])

    if v["matricule"]:
        if par_matricule:
            autres = {s for s in [par_email] + par_identite if s and s != par_matricule}
            if autres:
                return _rejet(_("Conflit : l'e-mail ou l'identité correspond à l'étudiant {0}, pas au matricule {1}").format(
                    ", ".join(sorted(autres)), v["matricule"]))
            student = par_matricule
        else:
            existants = {s for s in [par_email] + par_identite if s}
            if existants:
                return _rejet(_("Cet étudiant existe déjà avec le matricule {0} (différent de celui du fichier)").format(
                    ", ".join(sorted(_matricule_de(s) for s in existants))))
            insc = _inscription_par_matricule(v["matricule"])
            if insc:  # inscription sans dossier étudiant (matricule réservé) : ne rien dupliquer
                return _deja_inscrit(insc, annee, v["matricule"])
            student = None
        matricule = v["matricule"]
    else:
        existants = {s for s in [par_email] + par_identite if s}
        if len(existants) > 1:
            return _rejet(_("L'e-mail et l'identité correspondent à des étudiants différents ({0})").format(
                ", ".join(sorted(existants))))
        student = existants.pop() if existants else None
        matricule = _matricule_de(student) if student else None

    # 3. Étudiant déjà connu : réinscrit pour l'année dans la classe du fichier (adoption). Une inscription de la
    #    même année dans une autre classe est remplacée ; les années précédentes restent dans l'historique.
    if student:
        from udshed.utils.inscriptions_annuelles import elements_manquants, inscription_de_l_annee

        actuelle = inscription_de_l_annee(student, annee)
        if actuelle and actuelle.filiere == v["filiere"] and (actuelle.niveau or "").lower() == (v["niveau"] or "").lower():
            return {"action": "ignorer", "matricule": matricule,
                    "motif": _("Déjà inscrit en {0} dans cette classe").format(annee)}
        manques = elements_manquants(student, annee, v["filiere"], v["niveau"])
        if actuelle:
            motif = _("Étudiant existant ({0}) — désinscrit de {1} {2}, inscrit en {3} {4} pour {5}").format(
                matricule, actuelle.filiere, actuelle.niveau, v["filiere"], v["niveau"], annee)
        else:
            motif = _("Étudiant existant ({0}) — réinscrit en {1} {2} pour {3}").format(matricule, v["filiere"],
                                                                                       v["niveau"], annee)
        if manques:
            motif += " — " + _("À compléter : {0}").format(" ; ".join(manques))
        return {"action": "deplacer" if actuelle else "reinscrire", "motif": motif, "student": student,
                "matricule": matricule, "manques": manques}

    # 4. Nouvel étudiant : inscription déjà présente pour l'année (ex. issue d'une candidature, matricule à générer)
    doublon = _inscription_meme_annee(v["email"], identite, annee)
    if doublon:
        return {"action": "ignorer", "matricule": doublon.matricule,
                "motif": _("Inscription déjà existante pour {0} ({1})").format(annee, doublon.matricule or doublon.name)}

    if matricule:
        motif = _("Nouvel étudiant — matricule du fichier conservé")
    else:
        motif = _("Nouvel étudiant — matricule généré à la validation (format des réglages)")
    return {"action": "creer", "motif": motif, "student": student, "matricule": matricule}


def _rejet(motif):
    return {"action": "rejeter", "motif": motif}


def _deja_inscrit(insc, annee, matricule):
    if insc.annee_academique == annee:
        return {"action": "ignorer", "matricule": matricule,
                "motif": _("Inscription déjà existante pour {0}").format(annee)}
    # L'étudiant est permanent : seule son inscription change d'une année à l'autre. Pour une nouvelle
    # année, elle passe par la réinscription (niveau fixé par ses résultats, règles LMD) : la ligne
    # n'est pas une erreur, l'étudiant n'est simplement pas recréé.
    return {"action": "ignorer", "matricule": matricule,
            "motif": _("Étudiant déjà enregistré (inscrit en {0}) : non recréé. Son inscription pour {1} se fait par "
                       "la réinscription, qui fixe son niveau selon ses résultats.").format(insc.annee_academique, annee)}


def _student_par_matricule(matricule):
    return frappe.db.get_value("Student", {"matricule": matricule}, "name") if matricule else None


def _student_par_email(email):
    return frappe.db.get_value("Student", {"email": email}, "name") if email else None


def _students_par_identite(nom, prenom, date_naissance):
    if not date_naissance:
        return []
    cible = _cle_identite(f"{nom} {prenom}", date_naissance)
    return [
        s.name
        for s in frappe.get_all(
            "Student", filters={"birth_date": date_naissance}, fields=["name", "nom", "prenom", "birth_date"]
        )
        if _cle_identite(f"{s.nom or ''} {s.prenom or ''}", s.birth_date) == cible
    ]


def _matricule_de(student):
    return frappe.db.get_value("Student", student, "matricule") or student


def _inscription_par_matricule(matricule):
    return frappe.db.get_value(
        "Inscription Academique", {"matricule": matricule}, ["name", "annee_academique"], as_dict=True
    )


def _inscription_meme_annee(email, identite, annee):
    if email:
        insc = frappe.db.get_value(
            "Inscription Academique", {"annee_academique": annee, "email": email},
            ["name", "matricule"], as_dict=True,
        )
        if insc:
            return insc
    if identite[1]:
        for insc in frappe.get_all(
            "Inscription Academique",
            filters={"annee_academique": annee, "date_naissance": identite[1]},
            fields=["name", "matricule", "nom_prenom", "date_naissance"],
        ):
            if _cle_identite(insc.nom_prenom, insc.date_naissance) == identite:
                return insc
    return None


# ====================================================================== #
#  Arrivée en cours d'année (formulaire Inscription Academique)
# ====================================================================== #
@frappe.whitelist(methods=["POST"])
def generer_matricule_et_fiche(inscription):
    """Bouton « Générer le matricule et télécharger la fiche ».

    Au premier appel : matricule (format des réglages), Student, UE, compte, e-mail.
    Aux appels suivants : rien n'est régénéré, seule l'URL de la fiche est
    renvoyée.
    """
    _verifier_droits_gestion()
    ia = frappe.get_doc("Inscription Academique", inscription)
    ia.check_permission("write")

    if not ia.dossier_origine and not _est_finalisee(ia):
        with _verrou(attente=10):
            try:
                ia.reload()
                if not _est_finalisee(ia):
                    finaliser_inscription_hors_candidature(ia)
                frappe.db.commit()
            except Exception:
                frappe.db.rollback()
                raise

    if not ia.matricule:
        frappe.throw(_("Cette inscription n'a pas encore de matricule."))
    return {"matricule": ia.matricule, "pdf_url": url_fiche(ia.name)}


def url_fiche(nom_inscription):
    return (
        "/api/method/udshed.api.inscription.telecharger_fiche_inscription"
        f"?nom={quote(nom_inscription)}"
    )


def _est_finalisee(ia):
    return bool(ia.matricule and frappe.db.exists("Student", {"matricule": ia.matricule}))


def finaliser_inscription_hors_candidature(ia, nom=None, prenom=None, student=None, envoyer_email=True):
    """Attribue le matricule et crée le dossier étudiant d'une inscription
    hors candidature (formulaire ou import).

    - étudiant déjà enregistré (matricule, e-mail ou identité) : son dossier
      et son matricule sont réutilisés, jamais modifiés ;
    - sinon : matricule de l'inscription s'il est fourni, ou nouveau
      matricule au format des réglages, puis création du Student (+ compte utilisateur
      via Student.after_insert) ;
    - inscription aux UE de l'année courante (si pas déjà faite) ;
    - e-mail du matricule (asynchrone, après commit).

    Le contrôle d'accès est fait par l'appelant (rôle + permission sur
    Inscription Academique) ; les documents dérivés (Student, User, Academic
    Reregistration) sont créés comme dans le parcours de candidature.
    """
    if ia.dossier_origine:
        frappe.throw(_("Cette inscription provient d'une candidature : son matricule est attribué par le parcours de candidature."))

    if not (nom and prenom):
        nom, prenom = _scinder_nom(ia.nom_prenom)

    if not student:
        if ia.matricule:
            student = _student_par_matricule(ia.matricule)
        else:
            student = _trouver_student(ia.email, nom, prenom, ia.date_naissance)

    nouveau_matricule = False
    if student:
        s = frappe.db.get_value("Student", student, ["name", "matricule", "email", "nom", "prenom", "utilisateur"], as_dict=True)
        if ia.matricule and ia.matricule != s.matricule:
            frappe.throw(_("Le matricule {0} ne correspond pas à l'étudiant {1} ({2}).").format(ia.matricule, s.name, s.matricule))
        if not ia.matricule:
            autre = frappe.db.get_value(
                "Inscription Academique",
                {"matricule": s.matricule, "name": ["!=", ia.name]},
                ["name", "annee_academique"], as_dict=True,
            )
            if autre:
                frappe.throw(_("L'étudiant {0} est déjà inscrit en {1} ({2}) : utilisez la réinscription.").format(
                    s.matricule, autre.annee_academique, autre.name))
            ia.db_set("matricule", s.matricule)
        if not s.utilisateur:
            _cree_compte_utilisateur(s.name, frappe._dict(email=s.email, first_name=s.nom, last_name=s.prenom))
        student_name = s.name
    else:
        if not ia.matricule:
            ia.db_set("matricule", _generer_matricule_atomique(
                academic_year=ia.annee_academique, filiere=ia.filiere))
            nouveau_matricule = True
        student_name = _creer_student(ia, nom, prenom)

    ue_inscrites, ue_ignorees = [], ""
    # UE de l'année de l'inscription (année en cours OU année de rentrée suivante).
    if not frappe.db.exists("Academic Reregistration", {"student": student_name, "academic_year": ia.annee_academique}):
        ue_inscrites = _auto_enroll_student_bulk(
            student_name, ia.filiere, ia.classe, academic_year=ia.annee_academique
        )
        if not ue_inscrites:
            ue_ignorees = _("Aucune UE n'existe encore pour {0} {1} en {2}").format(
                ia.filiere, ia.classe, ia.annee_academique)
            # Inscrit dans sa classe pour l'année même sans grille ; les UE s'ajouteront ensuite.
            from udshed.api.inscription import _alerter_inscription_sans_ue
            from udshed.utils.inscriptions_annuelles import INSCRIPTION, inscrire_annee

            inscrire_annee(student_name, ia.annee_academique, ia.filiere, ia.classe, INSCRIPTION)
            _alerter_inscription_sans_ue(ia.name, ia.matricule,
                                         frappe._dict(filiere=ia.filiere, niveau=ia.classe), ia.annee_academique)
    from udshed.utils.inscriptions_annuelles import synchroniser_etudiant

    synchroniser_etudiant(student_name)

    # Admission directe : niveaux reconnus proposés à la validation du doyen.
    from udshed.utils.acquis_anterieurs import proposer_depuis_inscription

    proposer_depuis_inscription(ia, student_name)

    # Frais de l'année : générés même sans UE (la grille peut être saisie plus tard ; sans doublon).
    from udshed.utils import frais

    frais.generer_echeances(student_name, ia.annee_academique, ia.filiere, ia.classe)

    if envoyer_email and ia.email:
        _envoyer_email_matricule_async(
            frappe._dict(email=ia.email, full_name=ia.nom_prenom, name=ia.name), ia.matricule, ia.name
        )

    return {
        "matricule": ia.matricule,
        "student": student_name,
        "nouveau_matricule": nouveau_matricule,
        "ue_inscrites": len(ue_inscrites or []),
        "ue_ignorees": ue_ignorees,
    }


def _student_de_l_inscription(ia):
    return _student_par_matricule(ia.matricule) if ia.matricule else None


def completer_ue(reinscription):
    """Ajoute à une inscription annuelle sans UE les UE de sa classe (grille saisie après l'inscription).
    Retourne le nombre d'UE ajoutées (0 si elle en a déjà, ou si la grille est toujours vide)."""
    from udshed.utils.inscriptions_annuelles import _lignes_cours, ues_de_la_classe

    doc = frappe.get_doc("Academic Reregistration", reinscription)
    if doc.get("cours_inscrits"):
        return 0
    ues = ues_de_la_classe(doc.filiere, doc.niveau, doc.academic_year)
    if not ues:
        return 0
    doc.set("cours_inscrits", _lignes_cours(ues))
    doc.flags.ignore_validate = True  # mise à jour administrative de l'inscription
    doc.flags.ignore_mandatory = True
    doc.save(ignore_permissions=True)
    return len(ues)


def _inscrire_aux_ue(ia):
    """Inscription initiale : UE de la classe pour l'année (inscription annuelle créée si besoin)."""
    student = _student_de_l_inscription(ia)
    if not student:
        frappe.throw(_("Générez d'abord le matricule de {0}.").format(ia.nom_prenom))
    from udshed.utils.inscriptions_annuelles import INSCRIPTION, inscrire_annee, inscription_de_l_annee

    existante = inscription_de_l_annee(student, ia.annee_academique)
    if not existante:
        nom, _action = inscrire_annee(student, ia.annee_academique, ia.filiere, ia.classe, INSCRIPTION)
        return len(frappe.get_doc("Academic Reregistration", nom).cours_inscrits)
    return completer_ue(existante.name)


@frappe.whitelist(methods=["POST"])
def inscrire_aux_ue(inscription):
    """Bouton de la fiche : inscrire l'étudiant aux UE de sa classe (grille saisie après l'inscription)."""
    _verifier_droits_gestion()
    ia = frappe.get_doc("Inscription Academique", inscription)
    ia.check_permission("write")
    n = _inscrire_aux_ue(ia)
    if not n and not frappe.db.sql("""select 1 from `tabReregistration Course Item` c
            inner join `tabAcademic Reregistration` r on r.name = c.parent
            where r.student = %s and r.academic_year = %s limit 1""",
                                   (_student_de_l_inscription(ia), ia.annee_academique)):
        frappe.throw(_("Aucune UE n'existe encore pour {0} {1} en {2} : saisissez d'abord la grille.").format(
            ia.filiere, ia.classe, ia.annee_academique))
    return n


def inscriptions_sans_ue(annee_academique):
    """Inscriptions annuelles de l'année (1re année ou réinscription) sans aucune UE."""
    return frappe.db.sql("""
        select r.name from `tabAcademic Reregistration` r
        where r.academic_year = %(annee)s
          and not exists (select 1 from `tabReregistration Course Item` c where c.parent = r.name)""",
                         {"annee": annee_academique}, pluck=True)


@frappe.whitelist(methods=["POST"])
def inscrire_sans_ue(annee_academique=None):
    """Liste des inscriptions : inscrit aux UE de leur classe tous les inscrits de l'année qui n'en ont pas."""
    _verifier_droits_gestion()
    from udshed.utils import perimetre

    annee = annee_academique or _annee_academique_courante()
    inscrits, toujours_sans = 0, []
    for nom in inscriptions_sans_ue(annee):
        r = frappe.db.get_value("Academic Reregistration", nom, ["filiere", "niveau", "nom_prenom", "student"], as_dict=True)
        if not perimetre.autorisee(r.filiere):
            continue
        if completer_ue(nom):
            inscrits += 1
        else:
            toujours_sans.append(f"{r.nom_prenom or r.student} ({r.filiere} {r.niveau})")
    return {"inscrits": inscrits, "sans_grille": toujours_sans}


def _trouver_student(email, nom, prenom, date_naissance):
    trouves = {s for s in [_student_par_email(email)] + _students_par_identite(nom, prenom, date_naissance) if s}
    if len(trouves) > 1:
        frappe.throw(_("L'e-mail et l'identité correspondent à des étudiants différents ({0}).").format(", ".join(sorted(trouves))))
    return trouves.pop() if trouves else None


def _scinder_nom(nom_prenom):
    """« NOM Prénom(s) » -> (nom, prénoms)."""
    mots = (nom_prenom or "").split()
    if len(mots) < 2:
        frappe.throw(_("Renseignez le nom ET le prénom de l'étudiant (« NOM Prénom »)."))
    return mots[0], " ".join(mots[1:])


def _creer_student(ia, nom, prenom):
    niveau = (ia.classe or "").upper()
    cycle = "BTS" if "BTS" in niveau else "Master" if "MASTER" in niveau else "Licence"
    student = frappe.get_doc({
        "doctype": "Student",
        "matricule": ia.matricule,
        "nom": nom,
        "prenom": prenom,
        "email": ia.email,
        "cycle": cycle,
        "filiere": ia.filiere,
        "sexe": "Femme" if ia.sexe == "Féminin" else "Homme",
        "phone": ia.telephone,
        "birth_date": ia.date_naissance,
        "birth_place": ia.lieu_naissance,
        "niveau_actuel": ia.classe,
        "parent_phone": ia.pere_telephone or ia.telephone_mere or "",
    })
    student.insert(ignore_permissions=True)
    return student.name


# ====================================================================== #
#  Utilitaires
# ====================================================================== #
def _peut_gerer():
    return frappe.session.user == "Administrator" or bool(set(ROLES_GESTION) & set(frappe.get_roles()))


def _verifier_droits_gestion():
    frappe.only_for(ROLES_GESTION)


@contextmanager
def _verrou(attente=10):
    """Sérialise les imports et les générations de matricules hors candidature."""
    lignes = frappe.db.sql("SELECT GET_LOCK(%s, %s)", (VERROU, attente))
    if not lignes or lignes[0][0] != 1:
        frappe.throw(_("Une importation ou une génération de matricules est déjà en cours. Réessayez dans quelques instants."))
    try:
        yield
    finally:
        try:
            frappe.db.sql("SELECT RELEASE_LOCK(%s)", (VERROU,))
        except Exception:
            pass
