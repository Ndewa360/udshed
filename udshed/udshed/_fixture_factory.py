# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Fabrique de fixtures (données de test) pour UDSHED.

Chaque helper crée un document unique et autonome. Aucune donnée de
démonstration n'est insérée : ces fixtures sont réservées aux tests
d'intégration de l'application.
"""

import contextlib

import frappe

from udshed.grade_calculation import GRILLE_OFFICIELLE

from udshed.grade_calculation import SEUILS_DEFAUT, combinaison_detectee

TYPE_NORMALE = "Examen de session normal"


def _lignes_grille_officielle():
    """Lignes « Grade Config » construites depuis la grille officielle du moteur.

    Aucune grille locale : les tests utilisent exactement la même source de
    vérité que l'application (``udshed.grade_calculation.GRILLE_OFFICIELLE``).
    """
    rows = []
    for note_min_20, note_max_20, note_min_pct, note_max_pct, grade, point, mention in GRILLE_OFFICIELLE:
        capitalise = note_min_20 >= 10.0
        rows.append({
            "note_min_20": note_min_20,
            "note_max_20": note_max_20,
            "note_min_100": note_min_pct,
            "note_max_100": note_max_pct,
            "note_min": note_min_pct,
            "note_max": note_max_pct,
            "grade": grade,
            "point": point,
            "mention": mention,
            "type_resultat": (
                "Crédits capitalisés et transférables"
                if capitalise
                else "Non capitalisé"
            ),
        })
    return rows

_COMPTEUR = {"n": 0}


def _next(prefix="TEST"):
    _COMPTEUR["n"] += 1
    return f"{prefix}-{_COMPTEUR['n']:04d}"


def unique_code(base="TEST"):
    """Variante ``unique`` d'un code lisible, pour les tests.

    `IntegrationTestCase` ne fait le rollback qu'en fin de classe : les
    documents créés par un test restent donc visibles des suivants. Or
    `Teaching Unit Value.code` et `Course.code` portent une contrainte
    d'unicité : un code figé (« UTI308 ») planterait dès le deuxième test.
    """
    return f"{base}-{_next('T')}"


@contextlib.contextmanager
def suppress_commits():
    """Neutralise les frappe.db.commit() pendant un bloc (tests)."""
    original = frappe.db.commit
    frappe.db.commit = lambda *args, **kwargs: None
    try:
        yield
    finally:
        frappe.db.commit = original


# ---------------------------------------------------------------------- #
#  Académie
# ---------------------------------------------------------------------- #
def make_academic_year(start="2026", end="2027", is_current=False):
    """Crée (ou réutilise) une Academic Year unique."""
    name = f"{start}-{end}"
    if frappe.db.exists("Academic Year", name):
        doc = frappe.get_doc("Academic Year", name)
        if is_current:
            frappe.db.set_value("Academic Year", name, "is_current_year", 1)
        return doc
    doc = frappe.new_doc("Academic Year")
    doc.start_year = start
    doc.end_year = end
    doc.start_month = "Septembre"
    doc.end_month = "Juin"
    doc.is_current_year = 1 if is_current else 0
    doc.insert(ignore_permissions=True)
    return doc


def make_calendar_planing():
    doc = frappe.new_doc("Calendar Planing")
    doc.nom_du_planing = _next("CAL")
    doc.insert(ignore_permissions=True)
    return doc


def make_faculty():
    doc = frappe.new_doc("Faculty")
    doc.faculty_name = _next("Faculté")
    doc.faculty_code = _next("FAC")
    doc.insert(ignore_permissions=True)
    return doc


def make_teacher():
    n = _COMPTEUR["n"] + 1
    _COMPTEUR["n"] = n
    doc = frappe.new_doc("Teacher")
    doc.grade = "Dr"
    doc.first_name = f"Professeur {n}"
    doc.last_name = f"Testeur {n}"
    doc.email = f"teacher{n}@example.com"
    doc.status = "Permanent"
    doc.insert(ignore_permissions=True)
    return doc


def make_field_of_study(faculty, calendar=None, teacher=None):
    doc = frappe.new_doc("Field of study")
    doc.name_of_field = _next("Filière")
    doc.field_of_study_code = _next("FOS")
    doc.faculte = faculty.name
    if teacher:
        doc.department_coordinator = teacher.name
    doc.insert(ignore_permissions=True)
    doc._test_calendar = calendar
    doc._test_teacher = teacher
    return doc


def make_level(fos, level="Licence 1", order=1):
    """Ajoute un niveau (ligne enfant) à la Field of study et le retourne."""
    calendar = getattr(fos, "_test_calendar", None) or make_calendar_planing()
    teacher = getattr(fos, "_test_teacher", None) or make_teacher()
    fos.append(
        "field_of_study_level",
        {
            "level": level,
            "order": order,
            "coordonateur": teacher.name,
            "calendrier": calendar.name,
        },
    )
    fos.save(ignore_permissions=True)
    return fos.field_of_study_level[-1]


def make_course(code=None, intitule=None, semestre="Semestre 1"):
    doc = frappe.new_doc("Course")
    doc.code = code or _next("COU")
    doc.intitule = intitule or f"Cours {doc.code}"
    doc.semestre = semestre
    doc.nombre_dheure_cm = 20
    doc.nombre_dheure_td = 10
    doc.insert(ignore_permissions=True)
    return doc


def make_teaching_unit_value(academic_year, code=None, intitule=None, semestre="Semestre 1"):
    """Crée une UE (`Teaching Unit Value`), point d'entrée de la grille."""
    doc = frappe.new_doc("Teaching Unit Value")
    doc.academic_year = academic_year.name
    doc.code = code or _next("UE")
    doc.intitule = intitule or f"Unité de valeur {doc.code}"
    doc.semestre = semestre or "Semestre 1"
    doc.insert(ignore_permissions=True)
    return doc


def make_teaching_unit(
    course, academic_year, fos, niveau, credits=3, type_ue="Sans TP", unite_de_valeur=None,
    est_un_stage=False,
):
    doc = frappe.new_doc("Teaching Unit")
    doc.course = course.name
    doc.academic_year = academic_year.name
    doc.mode = "En présentiel"
    doc.semestre = "Semestre 1"
    doc.credits = credits
    doc.type_ue = type_ue
    doc.est_un_stage = 1 if est_un_stage else 0
    if unite_de_valeur:
        doc.unite_de_valeur = getattr(unite_de_valeur, "name", unite_de_valeur)
    doc.append(
        "course_levels",
        {"filiere": fos.name, "niveau": niveau.name, "course_poid": credits},
    )
    doc.insert(ignore_permissions=True)
    return doc


def make_student(fos, niveau, cycle="Licence", niveau_actuel=None):
    n = _COMPTEUR["n"] + 1
    _COMPTEUR["n"] = n
    doc = frappe.new_doc("Student")
    doc.nom = f"Test {n}"
    doc.prenom = f"Étudiant {n}"
    doc.matricule = _next("MAT")
    doc.email = f"etudiant{n}@example.com"
    doc.sexe = "Homme"
    doc.phone = "+237655000000"
    doc.birth_date = "2000-01-01"
    doc.birth_place = "Dshang"
    doc.filiere = fos.name
    doc.cycle = cycle
    doc.niveau_actuel = niveau_actuel or niveau.level
    doc.insert(ignore_permissions=True)
    return doc


def make_session_examen(
    academic_year,
    calendar,
    filiere=None,
    niveau=None,
    type_dexamen=TYPE_NORMALE,
    semestre="Semestre 1",
    date_debut="2026-10-15",
    date_de_fin="2026-10-30",
):
    doc = frappe.new_doc("Session Examen")
    doc.academic_year = academic_year.name
    doc.calendar = calendar.name
    doc.type_dexamen = type_dexamen
    doc.semestre = semestre
    doc.date_debut = date_debut
    doc.date_de_fin = date_de_fin
    doc.name = _next("SESS")
    if filiere and niveau:
        doc.append("classes_concernees", {"filiere": filiere.name, "niveau": niveau.name})
    doc.insert(ignore_permissions=True)
    return doc


def make_session_examen_note(
    session,
    student,
    teaching_unit,
    note_cc=None,
    note_examen=None,
    note_tp=None,
    note_cctp=None,
    note_examtp=None,
    note_examen_rattrapage=None,
    statut="Publié",
):
    doc = frappe.new_doc("Session Examen Note")
    doc.session_examen = session.name
    doc.student = student.name
    doc.teaching_unit = teaching_unit.name
    doc.type_ue = teaching_unit.type_ue
    if note_cc is not None:
        doc.append("notes_cc", {"cc_label": "CC 1", "cc_weight": 1, "note_cc": note_cc})
    # Une valeur fournie (0 compris) est une note saisie : drapeau *_saisi posé.
    for champ, drapeau, valeur in (
        ("note_examen", "examen_saisi", note_examen),
        ("note_tp", "tp_saisi", note_tp),
        ("note_cctp", "cctp_saisi", note_cctp),
        ("note_examtp", "examtp_saisi", note_examtp),
        ("note_examen_rattrapage", "rattrapage_saisi", note_examen_rattrapage),
    ):
        doc.set(champ, valeur)
        if valeur is not None:
            doc.set(drapeau, 1)
    doc.statut = statut
    doc.insert(ignore_permissions=True)
    return doc


def autoriser_dimanche(classe):
    """Rend le dimanche planifiable pour toute une classe de tests dont les dates dépendent du jour d'exécution.

    Simulé (et non enregistré dans les réglages) : le retour arrière de la base après chaque test ne l'annule
    pas, et il cesse à la fin de la classe."""
    from unittest.mock import patch

    simulation = patch("udshed.utils.jours_planning.inclure_dimanche", return_value=True)
    simulation.start()
    classe.addClassCleanup(simulation.stop)


def make_planning_item(
    teaching_unit,
    academic_year,
    calendar=None,
    type_dexamen=TYPE_NORMALE,
    date="2026-10-15 08:00:00",
    heure_debut="08:00:00",
    heure_fin="12:00:00",
):
    """Crée une programmation (Planning Item) pour une UE dans le planning.

    La période horaire (Planning Period, table enfant du calendrier) est
    créée si le calendrier n'en possède pas encore, puis référencée par
    l'item de planning.
    """
    calendar = calendar or make_calendar_planing()
    existing = frappe.db.get_value(
        "Planning Period", {"parent": calendar.name}, "name"
    )
    if existing:
        period_name = existing
    else:
        period_row = calendar.append("heure_planification", {})
        period_row.libelle = f"Période {_COMPTEUR['n']}"
        period_row.heure_de_debut = heure_debut
        period_row.heure_de_fin = heure_fin
        calendar.save(ignore_permissions=True)
        period_name = period_row.name

    item = frappe.new_doc("Planning Item")
    item.cours = teaching_unit.name
    item.type = type_dexamen
    item.academic_year = academic_year.name
    item.mode = "En présentiel"
    item.date = date
    item.period = period_name
    item.insert(ignore_permissions=True)
    return item


def _session_reinscription_ouverte(academic_year_name):
    """Retrouve une session de réinscription ouverte, ou en crée une seule.

    Toutes les fixtures partagent la même session ouverte : le doctype
    n'autorise qu'une seule « Session Reinscription » ouverte à la fois, et
    créer une nouvelle à chaque exécution polluerait la base partagée.
    """
    ouverte = frappe.db.get_value(
        "Session Reinscription", {"statut": "Ouverte"}, "name"
    )
    if ouverte:
        return frappe.get_doc("Session Reinscription", ouverte)

    doc = frappe.new_doc("Session Reinscription")
    doc.academic_year = academic_year_name
    doc.statut = "Ouverte"
    # Période encadrant la date du jour : la réinscription vérifie les dates.
    doc.date_ouverture = frappe.utils.add_days(frappe.utils.nowdate(), -30)
    doc.date_cloture = frappe.utils.add_days(frappe.utils.nowdate(), 90)
    doc.insert(ignore_permissions=True)
    return doc


def make_progression(student, annee_source, filiere, niveau_label, statut="Admis au niveau supérieur"):
    """Progression Academique calculée (comme après publication) autorisant la réinscription."""
    doc = frappe.new_doc("Progression Academique")
    doc.student = student.name if hasattr(student, "name") else student
    doc.annee_source = annee_source
    doc.statut = statut
    doc.filiere_cible = filiere
    doc.niveau_cible = niveau_label
    doc.flags.calcul_automatique = True
    doc.flags.ignore_links = True
    doc.insert(ignore_permissions=True)
    return doc


def _annee_precedente(academic_year_name):
    """'2026-2027' -> '2025-2026' (année académique antérieure).

    L'année est créée si elle n'existe pas : le lien Academic Year de la
    réinscription d'ancrage échouait sinon sur une base où elle n'avait
    jamais été saisie (LinkValidationError).
    """
    debut = (academic_year_name or "").split("-")[0]
    try:
        debut = int(debut)
    except (TypeError, ValueError):
        return None
    return make_academic_year(str(debut - 1), str(debut)).name


def make_academic_reregistration(
    fos, niveau_label, academic_year, ues, student=None, semestre="Semestre 1", cycle="Licence"
):
    """Crée une réinscription académique validée avec les UE inscrites.

    Reproduit le parcours de la Saisie des notes : réinscription
    « Validée » + lignes Reregistration Course Item « Inscrit ».

    Args:
        fos: Document Field of study
        niveau_label (str): label du niveau (ex : "BTS 1")
        academic_year: Document Academic Year
        ues (list): Teaching Units inscrites
        student (Document, optional): étudiant (sinon créé)
        semestre (str): "Semestre 1" / "Semestre 2"

    Returns:
        tuple: (reinscription, academic_reregistration, student)
    """
    if student is None:
        niveau = None
        for row in fos.field_of_study_level:
            if row.level == niveau_label:
                niveau = row
                break
        if niveau is None:
            niveau = make_level(fos, level=niveau_label)
        student = make_student(fos, niveau, cycle=cycle)

    reinscription = _session_reinscription_ouverte(academic_year.name)

    # Ancrage « année précédente » : ces tests ciblent la saisie des notes,
    # pas le workflow de réinscription. La règle verifier_annee_suivante exige
    # une année antérieure à l'étudiant ; on l'ancre sur l'année qui précède
    # avec la validation métier désactivée (dépendance propre à la fixture).
    nom_prenom = (
        f"{getattr(student, 'prenom', '')} {getattr(student, 'nom', '')}".strip()
    )
    annee_precedente = _annee_precedente(academic_year.name)
    if annee_precedente:
        ancrage = frappe.new_doc("Academic Reregistration")
        ancrage.student = student.name
        ancrage.nom_prenom = nom_prenom
        ancrage.reinscription_session = reinscription.name
        ancrage.academic_year = annee_precedente
        ancrage.filiere = fos.name
        ancrage.niveau = niveau_label
        ancrage.semestre = semestre
        ancrage.flags.ignore_validate = True
        ancrage.insert(ignore_permissions=True)
        # La réinscription exige la progression calculée à la publication.
        make_progression(student, annee_precedente, fos.name, niveau_label, statut="Redoublement")

    doc = frappe.new_doc("Academic Reregistration")
    doc.student = student.name
    doc.nom_prenom = nom_prenom
    doc.academic_year = academic_year.name
    doc.filiere = fos.name
    doc.niveau = niveau_label
    doc.semestre = semestre
    doc.reinscription_session = reinscription.name
    doc.statut = "Validée"
    for ue in ues:
        doc.append(
            "cours_inscrits",
            {
                "teaching_unit": ue.name,
                "intitule": ue.intitule_cours or ue.name,
                "semestre": semestre,
                "statut": "Inscrit",
            },
        )
    doc.insert(ignore_permissions=True)
    return reinscription, doc, student


# ---------------------------------------------------------------------- #
#  Formules et grilles
# ---------------------------------------------------------------------- #
def seed_formule(cycle, composantes, pourcentages, seuil=None):
    """Crée (ou réutilise) une formule active pour un (cycle, combinaison).

    La combinaison est déduite des composantes (pourcentage > 0), dans
    l'ordre canonique du moteur (identique à la Grade Formula).

    Exemple :
        seed_formule("BTS", ["Controle Continu(CC)", "Examen"], [40, 60])

    Args:
        cycle (str): "Licence", "BTS" ou "Master"
        composantes (list[str]): labels des composantes principales
        pourcentages (list[float]): pourcentages alignés sur composantes
        seuil (float, optional): seuil de validation (défaut : SEUILS_DEFAUT)

    Returns:
        Document: Grade Formula active
    """
    combinaison = combinaison_detectee(composantes)
    active = frappe.db.get_value(
        "Grade Formula",
        {"cycle": cycle, "combinaison": combinaison, "active": 1},
        "name",
    )
    if active:
        doc = frappe.get_doc("Grade Formula", active)
        # Une formule par défaut (CC 40 / Examen 60…) peut déjà exister : on lui applique les
        # pourcentages demandés pour que le test calcule avec SES poids.
        voulu = [(l, float(p)) for l, p in zip(composantes, pourcentages)]
        actuel = [(c.composante, float(c.pourcentage or 0)) for c in doc.components]
        if sorted(voulu) != sorted(actuel) or (seuil is not None and doc.seuil_validation != seuil):
            doc.set("components", [])
            for label, pct in voulu:
                doc.append("components", {"composante": label, "pourcentage": pct})
            if seuil is not None:
                doc.seuil_validation = seuil
            doc.save(ignore_permissions=True)
        return doc

    existing = frappe.db.get_value(
        "Grade Formula", {"cycle": cycle, "combinaison": combinaison}, "name"
    )
    if existing:
        frappe.db.set_value(
            "Grade Formula", {"cycle": cycle, "combinaison": combinaison}, "active", 0
        )
        doc = frappe.get_doc("Grade Formula", existing)
        doc.active = 1
        doc.save(ignore_permissions=True)
        return doc

    doc = frappe.new_doc("Grade Formula")
    doc.name = _next("FORMULE")
    doc.cycle = cycle
    doc.active = 1
    doc.seuil_validation = (
        seuil if seuil is not None else SEUILS_DEFAUT.get(cycle, 50)
    )
    doc.methode_arrondi = "Au plus proche"
    doc.methode_calcul_cc = "Moyenne arithmétique"
    doc.nb_meilleures_notes_cc = 2
    for label, pct in zip(composantes, pourcentages):
        doc.append("components", {"composante": label, "pourcentage": pct})
    doc.insert(ignore_permissions=True)
    return doc


def seed_grade_formula(cycle, cc=30, examen=50, tp=20, seuil=None):
    """Crée (ou remplace) la formule active CC+Examen+TP (Avec TP) d'un cycle.

    Décompose les pourcentages en composantes principales. Le total doit
    être 100 % (ex: seed_grade_formula("BTS", 30, 50, 20)).

    Returns:
        Document: Grade Formula active
    """
    frappe.db.set_value(
        "Grade Formula", {"cycle": cycle, "active": 1}, "active", 0
    )
    return seed_formule(
        cycle,
        ["Controle Continu(CC)", "Examen", "Travaux Pratique (TP)"],
        [cc, examen, tp],
        seuil=seuil,
    )


def seed_grille_grades():
    """Renseigne la grille des grades dans Udshed Setting (grille officielle)."""
    setting = frappe.get_single("Udshed Setting")
    setting.set("grille_grades", [])
    for row in _lignes_grille_officielle():
        setting.append("grille_grades", dict(row))
    setting.save(ignore_permissions=True)
    return setting


def make_role(role):
    """Crée un rôle s'il n'existe pas, puis le retourne."""
    if frappe.db.exists("Role", role):
        return frappe.get_doc("Role", role)
    doc = frappe.new_doc("Role")
    doc.role_name = role
    doc.desk_access = 1
    doc.insert(ignore_permissions=True)
    return doc


def make_agent_scolarite(*filieres, email=None):
    """Agent de scolarité rattaché aux filières données (fiche filière, tableau des agents)."""
    user = make_user_with_role("Agent de scolarité", email)
    for filiere in filieres:
        fos = frappe.get_doc("Field of study", getattr(filiere, "name", filiere))
        fos.append("agents_scolarite", {"utilisateur": user.name})
        fos.save(ignore_permissions=True)
    return user


def make_user_with_role(role, email=None):
    """Crée un utilisateur portant un rôle donné (les deux si absents).

    Returns:
        Document: User fraîchement créé
    """
    make_role(role)
    doc = frappe.new_doc("User")
    doc.email = email or "utilisateur-{0}@udshed.test".format(_next("USR"))
    doc.first_name = "Utilisateur {0}".format(role)
    doc.insert(ignore_permissions=True)
    doc.add_roles(role)
    return doc
