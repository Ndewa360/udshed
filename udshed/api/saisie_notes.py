# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

import re
import unicodedata

import frappe
from frappe import _
from frappe.utils import flt, today

from udshed.grade_calculation import (
    CC,
    CCTP,
    EXAM,
    EXAMTP,
    TP,
    composantes_requises,
    formule_matiere,
    get_seuil_validation,
    get_student_cycle,
    methode_cc,
)

TYPE_CC = "Controlle Continue (CC)"
TYPE_NORMALE = "Examen de session normal"
TYPE_RATTRAPAGE = "Examen de rattrapage"

TYPES_EVAL = [TYPE_CC, TYPE_NORMALE, TYPE_RATTRAPAGE]

NOTE_MAX = 20

# Libellés du « Type d'évaluation » choisi côté interface -> mode interne de la
# fonction d'enregistrement (cc / examen / rattrapage).
TYPE_SAISIE_ALIASES = {
    "Contrôle continu (CC)": "cc",
    "Controle continue (CC)": "cc",
    "Controle continu (CC)": "cc",
    "Contrôle continu": "cc",
    "CC": "cc",
    "Examen normal": "examen",
    "Examen": "examen",
    "Rattrapage": "rattrapage",
}

# Clé de session (« cc » / « normale » / « rattrapage ») -> libellé interne du
# type d'évaluation, et mode de saisie correspondant. Le sélecteur de session
# de la page utilise ces clés pour router la session choisie vers le bon type.
TYPE_DE_SESSION = {
    "cc": TYPE_CC,
    "normale": TYPE_NORMALE,
    "rattrapage": TYPE_RATTRAPAGE,
}
SESSION_DE_MODE = {"cc": "cc", "normale": "examen", "rattrapage": "rattrapage"}


def _mode_saisie(type_dexamen=None):
    """Normalise le type d'évaluation choisi côté interface en un mode interne.

    Les libellés internes aux sessions (« Examen de session normal », « Examen
    de rattrapage », « Controlle Continue (CC) ») sont aussi reconnus : sans
    cela, un appel passé avec `TYPE_RATTRAPAGE` retombait sur « examen » et
    produisait la fiche de report — et les codes — de la session normale.

    Repli sur « examen » si le libellé est inconnu ou absent afin de préserver
    le comportement historique de la saisie unifiée (CC + CCTP + EXAMTP + EXAM).
    """
    cle = (type_dexamen or "").strip()
    if cle in TYPE_SAISIE_ALIASES:
        return TYPE_SAISIE_ALIASES[cle]
    if cle == TYPE_RATTRAPAGE:
        return "rattrapage"
    if cle == TYPE_CC:
        return "cc"
    return "examen"


def _cle_session(type_dexamen):
    """Clé de session (« normale » / « rattrapage ») depuis un libellé d'interface.

    Le contrôle continu est saisi sur la note de la session NORMALE (source unique de la note de la
    matière) : il n'a plus de session propre.
    """
    mode = _mode_saisie(type_dexamen)
    if mode == "rattrapage":
        return "rattrapage"
    return "normale"


def _cycle_pour_niveau(niveau_label):
    """Cycle (Licence / BTS / Master) déduit du libellé d'un niveau.

    Les libellés de niveau sont normalisés par la grille de la filière
    (ex : « Licence 1 », « Master 2 », « BTS 1 »). Repli sur Licence.
    """
    label = (niveau_label or "").lower()
    if label.startswith("master"):
        return "Master"
    if label.startswith("bts"):
        return "BTS"
    return "Licence"


def _serialiser_formule(formula, cycle, combinaison=None):
    """Représentation lisible d'une Grade Formula pour la page de saisie.

    Source de vérité des poids : les composantes de la formule active.
    Aucun poids n'est saisi manuellement dans la saisie des notes.
    """
    from udshed.grade_calculation import combinaison_formule

    methode, n = methode_cc(formula)
    composantes = [
        {"composante": c.composante, "pourcentage": float(c.pourcentage or 0)}
        for c in formula.components
        if (c.pourcentage or 0) > 0
    ]
    return {
        "nom": formula.name,
        "cycle": cycle,
        "combinaison": combinaison or combinaison_formule(formula),
        "composantes": composantes,
        "requises": composantes_requises(formula),
        "methode_calcul_cc": methode,
        "nb_meilleures_notes_cc": n,
        "seuil_validation": formula.seuil_validation,
        "methode_arrondi": formula.methode_arrondi,
    }


def _cycle_classe(niveau, students=None):
    """Cycle de la classe : celui des étudiants (même règle que le calcul), sinon déduit du libellé."""
    for s in students or []:
        cycle = frappe.db.get_value("Student", s["student"] if isinstance(s, dict) else s, "cycle")
        if cycle:
            return get_student_cycle(s["student"] if isinstance(s, dict) else s)
    return _cycle_pour_niveau(niveau or "")


def _formule_matiere(teaching_unit, niveau=None, students=None):
    """Formule de la matière (Document | None) et cycle utilisé."""
    type_ue = frappe.db.get_value("Teaching Unit", teaching_unit, "type_ue") or "Sans TP"
    cycle = _cycle_classe(niveau, students)
    return formule_matiere(cycle, type_ue), cycle


def _formule_pour_ue(teaching_unit, filiere=None, niveau=None, students=None):
    """Formule de la matière, sérialisée pour l'écran (None si aucune formule active)."""
    formula, cycle = _formule_matiere(teaching_unit, niveau, students)
    return _serialiser_formule(formula, cycle) if formula else None


def _formule_detectee(teaching_unit, filiere, niveau, notes=None, students=None):
    """Compatibilité : la formule n'est plus détectée, c'est celle de la matière."""
    return _formule_pour_ue(teaching_unit, filiere, niveau, students)


def _get_enseignant_courant():
    """Enseignant (Teacher) lié à l'utilisateur connecté, ou None."""
    if frappe.session.user == "Administrator":
        return None
    from udshed.api.planning_permission import _teacher_name

    return _teacher_name(frappe.session.user)


def _get_enseignant_full_name(enseignant):
    if not enseignant:
        return ""
    return frappe.db.get_value("Teacher", enseignant, "full_name") or enseignant


def _semestre_effectif(args):
    """Semestre demandé, ou celui de l'UE si le client n'en a pas transmis."""
    semestre = args.get("semestre")
    if semestre:
        return semestre
    return frappe.db.get_value("Teaching Unit", args["teaching_unit"], "semestre")


def _get_config():
    setting = frappe.get_single("Udshed Setting")
    return {
        "methode_calcul_cc": setting.methode_calcul_cc or "Moyenne arithmétique",
        "nb_meilleures_notes_cc": setting.nb_meilleures_notes_cc or 2,
        "exiger_programmation": bool(setting.exiger_programmation),
        "note_max": 20,
        "seuil_licence": setting.seuil_validation_licence or 50,
        "seuil_master": setting.seuil_validation_master or 60,
    }


def _get_niveau_name(filiere, niveau_label):
    """Ligne de niveau de la filière (ID) depuis son libellé (« Licence 3 ») ou son ID.

    Les écrans envoient le libellé, les notes et les sessions stockent l'ID : les deux sont acceptés.
    """
    if not niveau_label or not filiere:
        return None
    filiere_doc = frappe.get_doc("Field of study", filiere)
    for row in filiere_doc.field_of_study_level:
        if row.level == niveau_label or row.name == niveau_label:
            return row.name
    return None


def _get_calendar_defaut():
    calendar = frappe.db.get_value("Calendar Planing", {}, "name")
    if calendar:
        return calendar
    doc = frappe.new_doc("Calendar Planing")
    doc.nom_du_planing = "Défaut"
    doc.insert(ignore_permissions=True)
    return doc.name


def _sessions_du_contexte(args, type_dexamen):
    """Sessions d'un type pour (année, semestre), de la plus ancienne à la plus récente.

    `order_by="creation asc"` est explicite et indispensable : sans tri, Frappe
    renvoie la dernière session *modifiée*, si bien qu'enregistrer une note
    ailleurs suffisait à faire basculer la page de saisie sur une autre
    session. Le tri par création rend le choix stable et reproductible.
    """
    return frappe.get_all(
        "Session Examen",
        filters={
            "academic_year": args["academic_year"],
            "semestre": args.get("semestre"),
            "type_dexamen": type_dexamen,
        },
        fields=["name", "statut", "date_debut", "date_de_fin", "date_publication", "creation"],
        order_by="creation asc",
    )


def _sessions_couvrant(args, type_dexamen):
    """Sessions d'un type couvrant réellement la filière/niveau du contexte."""
    filiere = args.get("filiere")
    if not filiere:
        return _sessions_du_contexte(args, type_dexamen)
    niveau = _get_niveau_name(filiere, args.get("niveau"))
    if not niveau:
        return []
    return [
        s
        for s in _sessions_du_contexte(args, type_dexamen)
        if frappe.db.exists(
            "Session Examen Field of study Level",
            {"parent": s["name"], "filiere": filiere, "niveau": niveau},
        )
    ]


def _valider_session_cible(args, session_examen, type_dexamen):
    """Contrôle la session fournie par le sélecteur avant de l'utiliser.

    Sans ce contrôle, un client pourrait écrire dans la session d'une autre
    filière, d'un autre semestre ou d'un autre type d'évaluation.
    """
    if not session_examen or session_examen in ("auto", "Nouvelle", ""):
        return None
    if not frappe.db.exists("Session Examen", session_examen):
        frappe.throw(
            _("La session d'examen {0} est introuvable.").format(session_examen)
        )
    data = frappe.db.get_value(
        "Session Examen", session_examen, ["academic_year", "semestre", "type_dexamen"], as_dict=True
    )
    if data.academic_year != args["academic_year"] or data.semestre != args.get("semestre"):
        frappe.throw(
            _("La session {0} n'appartient pas à {1} / {2}.").format(
                session_examen, args["academic_year"], args.get("semestre")
            )
        )
    if data.type_dexamen != type_dexamen:
        frappe.throw(
            _("La session {0} n'est pas une session « {1} ».").format(session_examen, type_dexamen)
        )
    filiere = args.get("filiere")
    if filiere:
        niveau = _get_niveau_name(filiere, args.get("niveau"))
        if niveau and not frappe.db.exists(
            "Session Examen Field of study Level",
            {"parent": session_examen, "filiere": filiere, "niveau": niveau},
        ):
            frappe.throw(
                _("La session {0} ne couvre pas la classe {1} / {2}.").format(
                    session_examen, filiere, niveau
                )
            )
    return session_examen


def _get_or_create_session(args, type_dexamen, session_examen=None):
    """Retrouve ou crée la Session Examen d'un type pour (année, semestre, filière, niveau).

    `session_examen` permet de forcer une session existante (sélecteur de
    session de la page de saisie). Elle est validée avant usage.
    """
    session_cible = _valider_session_cible(args, session_examen, type_dexamen)
    if session_cible:
        return session_cible
    academic_year = args["academic_year"]
    semestre = args.get("semestre")
    filiere = args["filiere"]
    niveau = _get_niveau_name(filiere, args["niveau"])
    if not niveau:
        frappe.throw(_("Le niveau {0} est introuvable pour la filière {1}.").format(args["niveau"], filiere))

    sessions = _sessions_du_contexte(args, type_dexamen)

    for session in sessions:
        if frappe.db.exists(
            "Session Examen Field of study Level",
            {"parent": session.name, "filiere": filiere, "niveau": niveau},
        ):
            return session.name

    # Aucune session ne couvre la classe : on l'ajoute à une session non publiée de la même faculté
    # (jamais à une session publiée ni à celle d'une autre faculté), sinon on en crée une.
    faculte = frappe.db.get_value("Field of study", filiere, "faculte")
    for session in sessions:
        if session.statut == "Publiée":
            continue
        filieres = frappe.get_all("Session Examen Field of study Level", filters={"parent": session.name},
                                  pluck="filiere")
        facultes = {frappe.db.get_value("Field of study", f, "faculte") for f in filieres if f}
        if facultes and facultes != {faculte}:
            continue
        doc = frappe.get_doc("Session Examen", session.name)
        doc.append("classes_concernees", {"filiere": filiere, "niveau": niveau})
        doc.save(ignore_permissions=True)
        return doc.name

    doc = frappe.new_doc("Session Examen")
    doc.academic_year = academic_year
    doc.calendar = _get_calendar_defaut()
    doc.type_dexamen = type_dexamen
    doc.semestre = semestre
    doc.date_debut = today()
    doc.date_de_fin = today()
    doc.append("classes_concernees", {"filiere": filiere, "niveau": niveau})
    doc.insert(ignore_permissions=True)
    return doc.name


def _chercher_session(args, type_dexamen):
    """Retrouve (sans la créer) la Session Examen d'un type pour la filière/niveau.

    La plus ancienne l'emporte : c'est la session d'origine du couple
    (année, semestre, filière, niveau, type). Le sélecteur de session de la
    page permet d'afficher et de saisir les autres.
    """
    # Seules les sessions qui couvrent la classe : jamais la session d'une autre classe.
    candidates = _sessions_couvrant(args, type_dexamen)
    return candidates[0]["name"] if candidates else None


def _verifier_programmation(academic_year, teaching_unit, type_dexamen=None):
    """Vérifie l'existence d'une programmation (Planning Item) pour une UE.

    Sans ``type_dexamen``, accepte n'importe quelle évaluation (CC, examen,
    rattrapage). Avec ``type_dexamen``, la programmation doit correspondre
    exactement au type d'examen passé.
    """
    from frappe.query_builder import DocType

    from udshed.utils.planning_conflits import groupe_du_cours

    planning = DocType("Planning Item")
    # Cours liés (même enseignement, intitulé propre à chaque grille) : l'examen
    # commun peut avoir été programmé via le cours d'une autre classe.
    query = (
        frappe.qb.from_(planning)
        .select(planning.name)
        .where(
            (planning.cours.isin(list(groupe_du_cours(teaching_unit))))
            & (planning.academic_year == academic_year)
            & (planning.status.isnull() | (planning.status != "Annulée"))
        )
    )
    if type_dexamen:
        query = query.where(planning.type == type_dexamen)
    else:
        query = query.where(planning.type.isin(TYPES_EVAL))
    return bool(query.limit(1).run())


def _verifier_programmation_sessions(session):
    """Bloque la validation / publication si l'examen n'est pas programmé.

    Règle métier : une session d'examen ne peut être validée ni publiée que
    si chaque UE ayant des notes dans la session dispose d'une programmation
    (Planning Item) du même type d'examen dans le planning académique.
    """
    doc = frappe.get_doc("Session Examen", session)
    teaching_units = frappe.db.sql_list(
        """SELECT DISTINCT teaching_unit
           FROM `tabSession Examen Note`
           WHERE session_examen = %s AND teaching_unit IS NOT NULL""",
        session,
    )
    if not teaching_units:
        return
    non_programmees = [
        tu
        for tu in teaching_units
        if not _verifier_programmation(doc.academic_year, tu, doc.type_dexamen)
    ]
    if non_programmees:
        frappe.throw(
            _("Impossible de valider ou publier : l'examen « {0} » n'est pas programmé "
              "dans le planning académique pour l'UE {1} (année {2}).").format(
                doc.type_dexamen,
                ", ".join(non_programmees),
                doc.academic_year,
            )
        )


def _verifier_programmation_requise(academic_year, teaching_unit):
    """Lève une erreur si la configuration exige que l'évaluation soit programmée."""
    config = _get_config()
    if config["exiger_programmation"] and not _verifier_programmation(academic_year, teaching_unit):
        frappe.throw(
            _(
                "L'UE {0} n'a aucune évaluation (CC, examen ou rattrapage) programmée pour {1} "
                "dans le planning académique."
            ).format(teaching_unit, academic_year)
        )


def peut_gerer_session():
    """Vrai si l'utilisateur peut valider / publier des sessions d'examen.

    Suit la permission « write » du DocType Session Examen (par défaut :
    System Manager, Coordonateur, Planning Manager), réglable dans Frappe.
    """
    if frappe.session.user == "Guest":
        return False
    return bool(frappe.has_permission("Session Examen", "write"))


def _verifier_droit_session(session):
    """Valider ou publier une session touche toutes ses notes : réservé aux
    responsables ayant le droit de modifier la Session Examen."""
    if frappe.session.user == "Guest" or not frappe.has_permission(
        "Session Examen", "write", doc=session
    ):
        frappe.throw(
            _("Vous n'êtes pas autorisé(e) à valider ou publier la session <b>{0}</b>.").format(session),
            frappe.PermissionError,
        )


def _verifier_acces_enseignant(teaching_unit, ecriture=False):
    """Droits sur les notes d'une matière (udshed/utils/acces.py).

    - Saisie / modification (``ecriture``) : uniquement l'enseignant chargé de la matière (cours liés d'une
      séance commune compris) et l'administrateur système.
    - Consultation : l'enseignant de la matière, le coordonnateur de la classe, la scolarité et la direction
      (dans leur périmètre de filières).
    """
    from udshed.utils import acces

    if ecriture:
        acces.exiger_saisie_matiere(teaching_unit)
    elif teaching_unit:  # sans matière (modèle vierge) : rien d'individuel n'est exposé
        acces.exiger_lecture_matiere(teaching_unit)


def peut_saisir(teaching_unit):
    """Pour l'écran : la matière est-elle modifiable par l'utilisateur ? (sinon consultation seule)."""
    from udshed.utils import acces

    return acces.peut_saisir_matiere(teaching_unit)


def _valider_lignes(rows):
    """Valide les lignes avant enregistrement : aucune ligne vide ni en double, notes dans [0, 20] ou ABS.

    Retourne la liste des lignes (accepte aussi une chaîne JSON).
    """
    if isinstance(rows, str):
        try:
            rows = frappe.parse_json(rows) or []
        except Exception:
            frappe.throw(_("Les lignes de notes envoyées ne sont pas valides (format JSON)."))
    if not isinstance(rows, list):
        frappe.throw(_("Les lignes de notes doivent être une liste."))
    vus = set()
    for row in rows:
        student = row.get("student")
        if not student:
            frappe.throw(_("Une ligne d'étudiant est vide : impossible d'enregistrer."))
        if student in vus:
            frappe.throw(
                _("L'étudiant <b>{0}</b> apparaît plusieurs fois dans les notes à enregistrer.").format(student)
            )
        vus.add(student)
        if isinstance(row.get("valeurs"), str):
            row["valeurs"] = frappe.parse_json(row["valeurs"]) or {}
        for item in row.get("notes_cc") or []:
            _lire(item.get("note_cc"), student, item.get("cc_label") or "CC")
        for champ in ("cc",) + tuple(ANCIENNES_CLES):
            _lire(row.get(champ), student, champ.replace("note_", "").upper())
        for cle, valeur in (row.get("valeurs") or {}).items():
            _lire(valeur, student, cle.replace("cc:", "").upper())
    return rows


def _credits_ue(teaching_unit, filiere=None, niveau=None):
    """Crédits d'une UE : priorité à la grille de matière (course_poid filière/niveau), sinon le champ Teaching Unit."""
    if filiere and niveau:
        fos_doc = frappe.get_doc("Field of study", filiere)
        niveau_name = None
        for row in fos_doc.field_of_study_level or []:
            if row.level == niveau:
                niveau_name = row.name
                break
        if niveau_name:
            poid = frappe.db.get_value(
                "Course Field of study level item",
                {"parent": teaching_unit, "filiere": filiere, "niveau": niveau_name},
                "course_poid",
            )
            if poid:
                return poid
    credits = frappe.db.get_value("Teaching Unit", teaching_unit, "credits")
    return credits or 0


def _get_ue_info(teaching_unit, filiere=None, niveau=None):
    tu = frappe.get_doc("Teaching Unit", teaching_unit)
    course = {}
    if tu.course:
        course_doc = frappe.get_value("Course", tu.course, ["code", "intitule"], as_dict=True)
        course = course_doc or {}

    enseignants = []
    vus = set()
    for row in tu.table_enseignant or []:
        if not row.enseignant or row.enseignant in vus:
            continue
        vus.add(row.enseignant)
        nom = frappe.db.get_value("Teacher", row.enseignant, "full_name") or ""
        enseignants.append({"name": row.enseignant, "full_name": nom})

    return {
        "name": tu.name,
        "code": course.get("code") or "",
        "intitule": course.get("intitule") or tu.intitule_cours or tu.name,
        "credits": _credits_ue(teaching_unit, filiere, niveau),
        "type_ue": tu.type_ue,
        "semestre": tu.semestre,
        "enseignants": enseignants,
    }


def _get_etudiants(academic_year, filiere, niveau_label, teaching_unit):
    """Tous les étudiants de la classe (filière/niveau) présents sur le cours.

    La liste est construite depuis les réinscriptions académiques validées de la
    filière/niveau (Semestre 1, Semestre 2 ou Les deux), pour prendre en compte
    toute la classe : dès qu'une grille est importée, tous les étudiants inscrits
    dans la classe apparaissent sur les cours, sauf ceux explicitement marqués
    « Dispensé » ou « Reporté » sur ce cours.
    """
    regs = frappe.get_all(
        "Academic Reregistration",
        filters={
            "academic_year": academic_year,
            "filiere": filiere,
            "niveau": niveau_label,
            "statut": "Validée",
        },
        fields=["name", "student"],
    )

    parents = [r.name for r in regs]
    lignes = frappe.get_all(
        "Reregistration Course Item",
        filters={"parent": ["in", parents or [""]], "parenttype": "Academic Reregistration"},
        fields=["parent", "teaching_unit", "inscrire", "statut"],
    )
    par_reinscription = {}
    for ligne in lignes:
        par_reinscription.setdefault(ligne.parent, []).append(ligne)

    def suit_le_cours(reg_name):
        """Réinscription avec choix de cours : seuls les cours cochés comptent.
        Ancienne réinscription sans détail des cours : toute la classe."""
        cours = par_reinscription.get(reg_name)
        if not cours:
            return True
        return any(
            c.teaching_unit == teaching_unit and c.inscrire and c.statut not in ("Dispensé", "Reporté")
            for c in cours
        )

    # Un même étudiant peut apparaître sur plusieurs réinscriptions validées
    # (saisie en double) : on déduplique pour ne renvoyer qu'une seule ligne.
    students = []
    vus = set()
    for r in regs:
        if not suit_le_cours(r.name):
            continue
        if r.student in vus:
            continue
        vus.add(r.student)
        students.append(r.student)

    # Étudiants d'une autre classe qui portent ce cours en DETTE (unité non
    # validée l'an passé, reportée sur ce cours) : notés dans la classe d'origine.
    # Seules les vraies dettes comptent (verrouillées) ; pour une matière commune à
    # plusieurs filières, l'étudiant n'apparaît que dans la classe de sa filière.
    filieres_matiere = set(frappe.get_all("Course Field of study level item", filters={"parent": teaching_unit},
                                          pluck="filiere"))
    for dette in frappe.get_all(
        "Reregistration Course Item",
        filters={"teaching_unit": teaching_unit, "source": "dette", "inscrire": 1, "verrouille": 1,
                 "parenttype": "Academic Reregistration"},
        fields=["parent"],
    ):
        reg = frappe.db.get_value("Academic Reregistration", dette.parent,
                                  ["student", "academic_year", "statut", "filiere"], as_dict=True)
        if reg and reg.filiere != filiere and reg.filiere in filieres_matiere:
            continue
        if reg and reg.statut == "Validée" and reg.academic_year == academic_year and reg.student not in vus:
            vus.add(reg.student)
            students.append(reg.student)

    resultats = []
    for student in students:
        info = frappe.db.get_value("Student", student, ["matricule", "nom", "prenom"], as_dict=True)
        if not info:
            continue
        resultats.append(
            {
                "student": student,
                "matricule": info.matricule or student,
                "nom": info.nom or "",
                "prenom": info.prenom or "",
            }
        )

    def _cle_nom(s):
        norm = unicodedata.normalize("NFD", "{} {}".format(s["nom"] or "", s["prenom"] or ""))
        return norm.encode("ascii", "ignore").decode().lower()

    resultats.sort(key=lambda s: (_cle_nom(s), (s["matricule"] or s["student"]).lower()))
    return resultats


def _codes_fiches_anonymat(teaching_unit, type_dexamen="", session=None):
    """Codes d'anonymat faisant foi, par étudiant, pour une matière et un type.

    L'anonymat est unique dans l'application : il est porté par le document
    « Examen Anonymat », c'est-à-dire par la fiche d'anonymat, au format
    AN0001, AN0002, AN0003…, et c'est ce code qui est écrit sur les copies.
    Toutes les feuilles qui doivent correspondre à ces copies (fiche de
    report, feuille de saisie, relevés, exports) lisent donc cette source.

    Aucun code n'est inventé ici : un code calculé localement donnait un
    numéro différent de celui des copies pour un même étudiant.

    Returns:
        dict[str, str]: ``{student: code}`` pour les fiches existantes.
    """
    if not teaching_unit:
        return {}

    # `Session Examen.type_dexamen` stocke le libellé long (« Examen de session
    # normal »), tandis que l'interface peut envoyer « Examen ». Toutes les
    # écritures possibles du type sont donc admises.
    mode = _mode_saisie(type_dexamen)
    if mode == "rattrapage":
        variantes = {TYPE_RATTRAPAGE, "Rattrapage", "RATTRAPAGE"}
    elif mode == "cc":
        variantes = {TYPE_CC, "CC", "Controle continu (CC)", "CONTROLE CONTINU (CC)"}
    else:
        variantes = {TYPE_NORMALE, "Examen", "Examen normal", "EXAMEN"}
    variantes = {v for v in variantes if v}

    conditions = " or ".join(
        "s.type_dexamen = %(v{0})s".format(i) for i in range(len(variantes))
    )
    params = {"teaching_unit": teaching_unit, "session": session}
    params.update({"v{0}".format(i): v for i, v in enumerate(sorted(variantes))})

    sql = (
        "select a.student, a.code_anonymat "
        "from `tabExamen Anonymat` a "
        "inner join `tabSession Examen` s on s.name = a.session_examen "
        "where a.teaching_unit = %(teaching_unit)s "
        + ("and a.session_examen = %(session)s " if session else "")
        + "and (" + conditions + ") "
        "order by s.creation desc"
    )

    fiches = frappe.db.sql(sql, params, as_dict=True)

    codes = {}
    for fiche in fiches:
        # Première fiche rencontrée (sessions les plus récentes) : une seule
        # valeur par étudiant.
        codes.setdefault(fiche.student, fiche.code_anonymat)
    return codes


def _codes_anonymes(students, teaching_unit=None, type_dexamen=""):
    """Code d'anonymat à afficher pour chaque étudiant (source unique).

    Ne renvoie que des codes réellement portés par une fiche d'anonymat. Un
    étudiant sans code n'est pas inventorié : aucun numéro n'est fabriqué à la
    volée, sinon la fiche imprimée ne correspondrait à aucune copie.
    """
    codes = _codes_fiches_anonymat(teaching_unit, type_dexamen)
    return {s["student"]: codes[s["student"]] for s in students or [] if s["student"] in codes}


def _exiger_codes_anonymes(students, teaching_unit, type_dexamen, libelle=""):
    """Codes d'anonymat de la matière, en refusant de travailler sans.

    Sans fiche d'anonymat, il n'existe aucun code : lTeacher doit d'abord
    lancer la génération des codes de la session, faute de quoi la fiche
    imprimée porterait des numéros qui ne correspondent à aucune copie.
    """
    codes = _codes_anonymes(students, teaching_unit, type_dexamen)
    manquants = [s for s in students or [] if not codes.get(s["student"])]
    if manquants:
        frappe.throw(
            _("Aucun code d'anonymat n'a été généré pour cette matière. Générez les "
              "codes d'anonymat de la session avant d'utiliser {0}, afin que les "
              "numéros imprimés correspondent aux copies.").format(
                libelle or _("ces codes d'anonymat")
            )
        )
    return codes


def _identite_export(s, anonymes, codes):
    """Cellules (Matricule, Nom, Prénom) d'un export, anonymisées si demandé."""
    if anonymes:
        return [codes.get(s["student"], ""), "", ""]
    return [s["matricule"], s["nom"], s["prenom"]]


def _get_or_create_note(session, student, args):
    teaching_unit = args["teaching_unit"]
    existing = frappe.db.get_value(
        "Session Examen Note",
        {"session_examen": session, "student": student, "teaching_unit": teaching_unit},
        "name",
    )
    if existing:
        return frappe.get_doc("Session Examen Note", existing)

    doc = frappe.new_doc("Session Examen Note")
    doc.session_examen = session
    doc.student = student
    doc.teaching_unit = teaching_unit
    doc.filiere = args["filiere"]
    doc.niveau = _get_niveau_name(args["filiere"], args["niveau"])
    doc.type_ue = frappe.db.get_value("Teaching Unit", teaching_unit, "type_ue")
    return doc


# ---------------------------------------------------------------------- #
#  Valeurs saisies : nombre, vide (effacé) ou « ABS » (absent = 0)
# ---------------------------------------------------------------------- #
ABS = "ABS"

# Clé de saisie -> (champ de la note, drapeau de saisie, libellé de formule)
CHAMPS_SAISIE = {
    "cctp": ("note_cctp", "cctp_saisi", CCTP),
    "examtp": ("note_examtp", "examtp_saisi", EXAMTP),
    "tp": ("note_tp", "tp_saisi", TP),
    "examen": ("note_examen", "examen_saisi", EXAM),
    "rapport": ("note_rapport", "rapport_saisi", "Rapport"),
    "competence": ("note_competence", "competence_saisi", "Competence"),
    "rattrapage": ("note_examen_rattrapage", "rattrapage_saisi", None),
}
# Anciennes clés des lignes (API historique, saisie groupée) -> clés de saisie.
ANCIENNES_CLES = {
    "note_cctp": "cctp",
    "note_examtp": "examtp",
    "note_tp": "tp",
    "note_examen": "examen",
    "note_rapport": "rapport",
    "note_competence": "competence",
    "note_examen_rattrapage": "rattrapage",
}
# Colonnes de chaque écran (CC / examen) parmi les composantes de la formule.
COMPOSANTES_ECRAN = {
    "cc": [(CCTP, "cctp", "CCTP"), (TP, "tp", "TP")],
    "examen": [(EXAM, "examen", "EXAM"), (EXAMTP, "examtp", "EXAMTP"), ("Rapport", "rapport", "Rapport"),
               ("Competence", "competence", "Compétence")],
}
LIBELLES_COMPOSANTES = {CC: "CC", CCTP: "CCTP", EXAM: "Examen", EXAMTP: "EXAMTP", TP: "TP", "Rapport": "Rapport",
                        "Competence": "Compétence"}


def _est_vide(v):
    return v is None or (isinstance(v, str) and not v.strip())


def _est_abs(v):
    return isinstance(v, str) and v.strip().upper() in ("ABS", "ABSENT")


def _lire(v, student=None, libelle=""):
    """(valeur, absent) d'une saisie ; (None, False) si vide. Refuse une note hors de [0, 20]."""
    if _est_vide(v):
        return None, False
    if _est_abs(v):
        return 0.0, True
    try:
        valeur = flt(str(v).replace(",", ".")) if isinstance(v, str) else flt(v)
        if isinstance(v, str) and not re.match(r"^\s*-?\d+([.,]\d+)?\s*$", v):
            raise ValueError
    except (TypeError, ValueError):
        frappe.throw(_("La note <b>{0}</b> de l'étudiant <b>{1}</b> n'est pas valide (nombre ou ABS).").format(
            frappe.utils.escape_html(str(v)), student or ""))
    if valeur < 0 or valeur > NOTE_MAX:
        frappe.throw(_("La note <b>{0}</b> de l'étudiant <b>{1}</b> doit être comprise entre 0 et {2}.").format(
            libelle or "", student or "", NOTE_MAX))
    return valeur, False


def _valeurs_note(note):
    """Valeurs saisies d'une note : {clé: nombre | "ABS"} (les clés non saisies sont absentes)."""
    res = {}
    for row in note.get("notes_cc") or []:
        res["cc:" + (row.cc_label or "CC")] = ABS if row.absent else flt(row.note_cc)
    absences = note.absences_set() if hasattr(note, "absences_set") else set()
    for cle, (champ, drapeau, _l) in CHAMPS_SAISIE.items():
        if note.get(drapeau):
            res[cle] = ABS if champ in absences else flt(note.get(champ))
    return res


def _normaliser_ligne(row, teaching_unit):
    """Ligne reçue -> (valeurs {clé: brut}, remplacer_cc).

    Formats acceptés :
    - nouveau : {"valeurs": {"cc:CC1": 12, "cc:CC2": "ABS", "cctp": 14, "examen": 9, ...}} ;
    - historique : cc (CC unique), notes_cc [{cc_label, note_cc}], note_cctp, note_examtp, note_examen,
      note_tp, note_examen_rattrapage. Les anciennes formes de CC remplacent tous les CC de la note.
    """
    from udshed.utils import colonnes_cc

    valeurs = dict(row.get("valeurs") or {})
    remplacer_cc = False
    if "notes_cc" in row:
        remplacer_cc = True
        for item in row.get("notes_cc") or []:
            if _est_vide(item.get("note_cc")):
                continue
            valeurs["cc:" + (item.get("cc_label") or "CC")] = ABS if item.get("absent") else item.get("note_cc")
    if "cc" in row:
        remplacer_cc = True
        if not _est_vide(row.get("cc")):
            premiere = colonnes_cc.colonnes_affichees(teaching_unit)[0].libelle
            valeurs["cc:" + premiere] = row.get("cc")
    for ancienne, cle in ANCIENNES_CLES.items():
        if ancienne in row and cle not in valeurs:
            valeurs[cle] = row.get(ancienne)
    return valeurs, remplacer_cc


def _appliquer_valeurs(note, valeurs, remplacer_cc=False):
    """Pose les valeurs sur la note (CC par colonne, composantes, ABS, effacements)."""
    from udshed.utils import colonnes_cc

    coefs = {c.libelle: c.coefficient for c in colonnes_cc.colonnes(note.teaching_unit)}
    cc_recus = {k[3:]: v for k, v in valeurs.items() if k.startswith("cc:")}
    if remplacer_cc or cc_recus:
        lignes = {} if remplacer_cc else {r.cc_label: r for r in note.notes_cc}
        for libelle, brut in cc_recus.items():
            valeur, absent = _lire(brut, note.student, libelle)
            if valeur is None:
                lignes.pop(libelle, None)
                continue
            lignes[libelle] = frappe._dict(cc_label=libelle, cc_weight=coefs.get(libelle, 1), note_cc=valeur,
                                           absent=1 if absent else 0)
        ordre = [c for c in coefs] + [l for l in lignes if l not in coefs]
        note.set("notes_cc", [])
        for libelle in ordre:
            if libelle in lignes:
                r = lignes[libelle]
                note.append("notes_cc", {"cc_label": r.cc_label, "cc_weight": r.cc_weight, "note_cc": r.note_cc,
                                         "absent": r.absent})
    for cle, brut in valeurs.items():
        if cle.startswith("cc:") or cle not in CHAMPS_SAISIE:
            continue
        champ, drapeau, _l = CHAMPS_SAISIE[cle]
        valeur, absent = _lire(brut, note.student, cle.upper())
        note.set(champ, valeur)
        note.set(drapeau, 0 if valeur is None else 1)
        note.marquer_absent(champ, absent)


def _passer_saisi(note):
    """Fait passer une note au statut « Saisi » dès qu'une saisie est enregistrée.

    Le statut ne recule jamais : une note « Validé » ou « Publié » le reste.
    """
    if note.statut in (None, "", "Brouillon"):
        note.statut = "Saisi"


def _anonymat_leve(session, teaching_unit, student):
    """Vrai si la note d'examen de l'étudiant vient de la levée d'anonymat (copie corrigée)."""
    return bool(session and frappe.db.exists("Examen Anonymat", {
        "session_examen": session, "teaching_unit": teaching_unit, "student": student, "statut": "Levé"}))


def _libelle_etudiant(student):
    return frappe.db.get_value("Student", student, "matricule") or student


def _verifier_codes_anonymes(rows, args, type_session=None, session=None, cle="examen", champ_code="code_anonyme"):
    """Code d'anonymat <-> étudiant, pour chaque ligne qui porte une note d'examen.

    Le code attendu est celui de la fiche d'anonymat de la session (format AN0001) : c'est lui qui est
    imprimé sur les copies. Seules les lignes envoyées sont contrôlées : un étudiant sans code ne bloque
    pas la saisie des autres.
    """
    codes = _codes_fiches_anonymat(args["teaching_unit"], type_session or TYPE_NORMALE, session)
    for row in rows:
        valeurs, _r = _normaliser_ligne(row, args["teaching_unit"])
        if _est_vide(valeurs.get(cle)):
            continue
        attendu = codes.get(row["student"])
        if not attendu:
            frappe.throw(_("Aucun code d'anonymat n'a été généré pour l'étudiant <b>{0}</b> dans cette session : "
                           "générez les codes d'anonymat avant de saisir ses notes.").format(
                _libelle_etudiant(row["student"])))
        valeur = (row.get(champ_code) or "").strip()
        if not valeur:
            frappe.throw(
                _("Le code d'anonymat de l'étudiant <b>{0}</b> est manquant pour l'examen.").format(
                    _libelle_etudiant(row["student"])
                )
            )
        if attendu != valeur:
            frappe.throw(
                _("Le code d'anonymat <b>{0}</b> ne correspond pas à l'étudiant <b>{1}</b> pour cette matière.").format(
                    valeur, _libelle_etudiant(row["student"])
                )
            )


def _exiger_modifiable(note, avant, apres, depuis_anonymat=False):
    """Note validée ou publiée : plus de modification par la saisie (demande de correction)."""
    if depuis_anonymat or note.is_new() or avant == apres:
        return
    if note.statut in ("Validé", "Publié"):
        frappe.throw(
            _("La note de <b>{0}</b> est {1} : toute modification passe par une demande de correction "
              "(approuvée par le doyen ou le vice-doyen).").format(
                _libelle_etudiant(note.student), _("validée") if note.statut == "Validé" else _("publiée")),
            title=_("Note verrouillée"),
        )


def _exiger_hors_anonymat(note, session, valeurs, avant, cle="examen"):
    """L'examen d'une copie dont l'anonymat est levé vient de la correction : la page ne le modifie plus."""
    if cle not in valeurs:
        return
    nouveau = _valeurs_note_simulees(avant, valeurs, cle)
    if nouveau == avant.get(cle):
        return
    if _anonymat_leve(session, note.teaching_unit, note.student):
        frappe.throw(_("La note d'examen de <b>{0}</b> provient de la correction des copies anonymes (anonymat "
                       "levé) : elle se modifie par une demande de correction.").format(
            _libelle_etudiant(note.student)), title=_("Note issue des copies"))


def _valeurs_note_simulees(avant, valeurs, cle):
    brut = valeurs.get(cle)
    if _est_vide(brut):
        return None
    return ABS if _est_abs(brut) else flt(str(brut).replace(",", "."))


def _enregistrer_lignes(args, rows, session, depuis_anonymat=False):
    """Enregistre des lignes sur la note de la session (une note par étudiant et matière, jamais dupliquée)."""
    n = 0
    for row in rows:
        note = _get_or_create_note(session, row["student"], args)
        valeurs, remplacer_cc = _normaliser_ligne(row, args["teaching_unit"])
        avant = _valeurs_note(note)
        if not depuis_anonymat:
            _exiger_hors_anonymat(note, session, valeurs, avant)
        _appliquer_valeurs(note, valeurs, remplacer_cc)
        apres = _valeurs_note(note)
        _exiger_modifiable(note, avant, apres, depuis_anonymat)
        if not note.is_new() and avant == apres:
            n += 1
            continue
        _passer_saisi(note)
        if note.is_new():
            note.insert(ignore_permissions=True)
        else:
            note.save(ignore_permissions=True)
        n += 1
    return n


def _sauvegarder_cc(args, rows):
    rows = _valider_lignes(rows)
    _verifier_programmation_requise(args["academic_year"], args["teaching_unit"])
    session = _get_or_create_session(args, TYPE_NORMALE, args.get("session_examen"))
    return _enregistrer_lignes(args, rows, session)


def _sauvegarder_examen(args, rows, depuis_anonymat=False):
    rows = _valider_lignes(rows)
    if not depuis_anonymat:
        _verifier_programmation_requise(args["academic_year"], args["teaching_unit"])
    session = _get_or_create_session(args, TYPE_NORMALE, args.get("session_examen"))
    return _enregistrer_lignes(args, rows, session, depuis_anonymat)


def _sauvegarder_rattrapage(args, rows, depuis_anonymat=False):
    """Note de rattrapage : seule la note de rattrapage est saisie, les autres composantes sont reprises de la
    session normale à chaque calcul (Session Examen Note.synchroniser_depuis_normale)."""
    from udshed.utils import rattrapage as regle

    rows = _valider_lignes(rows)
    if not depuis_anonymat:
        _verifier_programmation_requise(args["academic_year"], args["teaching_unit"])
    session = _get_or_create_session(args, TYPE_RATTRAPAGE, args.get("session_examen"))
    cache = {}
    n = 0
    for row in rows:
        valeurs, _r = _normaliser_ligne(row, args["teaching_unit"])
        valeurs = {"rattrapage": valeurs.get("rattrapage")}
        note = _get_or_create_note(session, row["student"], args)
        avant = _valeurs_note(note)
        if not depuis_anonymat:
            if not _est_vide(valeurs["rattrapage"]):
                e = regle.eligibilite(row["student"], args["teaching_unit"], args["academic_year"], args.get("semestre"),
                                      args["filiere"], args["niveau"], cache)
                if not e.eligible:
                    frappe.throw(_("<b>{0}</b> n'est pas concerné(e) par le rattrapage de cette matière ({1}).").format(
                        _libelle_etudiant(row["student"]), _(regle.RAISONS.get(e.raison, e.raison))))
            _exiger_hors_anonymat(note, session, valeurs, avant, cle="rattrapage")
        _appliquer_valeurs(note, valeurs)
        if row.get("date_rattrapage"):
            note.date_rattrapage = row.get("date_rattrapage")
        apres = _valeurs_note(note)
        _exiger_modifiable(note, {"r": avant.get("rattrapage")}, {"r": apres.get("rattrapage")}, depuis_anonymat)
        _passer_saisi(note)
        if note.is_new():
            note.insert(ignore_permissions=True)
        else:
            note.save(ignore_permissions=True)
        n += 1
    return n


# ---------------------------------------------------------------------- #
#  Lecture : notes de la classe pour l'écran, les PV et les exports
# ---------------------------------------------------------------------- #
def _docs_notes(students, teaching_unit, session):
    if not session or not students:
        return {}
    noms = frappe.get_all("Session Examen Note", filters={
        "session_examen": session, "teaching_unit": teaching_unit,
        "student": ["in", [s["student"] for s in students]]}, fields=["name", "student"])
    return {n.student: frappe.get_doc("Session Examen Note", n.name) for n in noms}


def _resultat(note):
    """Résultat d'une note pour l'affichage : vide tant que la note est incomplète."""
    complete = bool(note and note.note_complete)
    return {
        "note_finale": note.note_finale if complete else None,
        "note_pct": note.note_pct if complete else None,
        "grade": note.grade if complete else None,
        "point": note.point if complete else None,
        "mention": note.mention if complete else None,
        "complete": 1 if complete else 0,
        "manquantes": [LIBELLES_COMPOSANTES.get(c, c) for c in note.composantes_manquantes()] if note else [],
        "statut": note.statut if note else None,
    }


def _charger_notes(students, teaching_unit, sessions):
    """Notes de la classe par évaluation (CC, Examen, TP, Rattrapage), lues sur les notes des sessions.

    Le CC est porté par la note de la session NORMALE (source unique). Les champs *_saisi indiquent ce qui
    est réellement saisi ; un résultat (note finale, %, grade) n'est rendu que pour une note complète.
    """
    resultats = {"CC": {}, "Examen": {}, "TP": {}, "Rattrapage": {}}
    if not students:
        return resultats
    normales = _docs_notes(students, teaching_unit, sessions.get("normale"))
    rattrapages = _docs_notes(students, teaching_unit, sessions.get("rattrapage"))
    for s in students:
        nom = s["student"]
        normale = normales.get(nom)
        if normale:
            items = [{"cc_label": r.cc_label, "cc_weight": r.cc_weight, "note_cc": r.note_cc, "absent": r.absent}
                     for r in normale.notes_cc]
            res = _resultat(normale)
            resultats["CC"][nom] = {"notes_cc": items, "note_cc_moyenne": normale.note_cc_moyenne,
                                    "cc_saisi": normale.cc_saisi, **res}
            resultats["Examen"][nom] = {
                "note_cc_moyenne": normale.note_cc_moyenne, "cc_saisi": normale.cc_saisi,
                "note_examen": normale.note_examen, "examen_saisi": normale.examen_saisi,
                "note_tp": normale.note_tp, "tp_saisi": normale.tp_saisi,
                "note_cctp": normale.note_cctp, "cctp_saisi": normale.cctp_saisi,
                "note_examtp": normale.note_examtp, "examtp_saisi": normale.examtp_saisi,
                "note_rapport": normale.note_rapport, "rapport_saisi": normale.rapport_saisi,
                "note_competence": normale.note_competence, "competence_saisi": normale.competence_saisi,
                "note_examen_active": normale.note_examen_active,
                "valeurs": _valeurs_note(normale),
                **res,
            }
            resultats["TP"][nom] = {"note_tp": normale.note_tp, "tp_saisi": normale.tp_saisi}
        rattrapage = rattrapages.get(nom)
        if rattrapage:
            resultats["Rattrapage"][nom] = {
                "note_examen": rattrapage.note_examen if rattrapage.examen_saisi else None,
                "note_examen_rattrapage": rattrapage.note_examen_rattrapage if rattrapage.rattrapage_saisi else None,
                "rattrapage_saisi": rattrapage.rattrapage_saisi,
                "valeur": _valeurs_note(rattrapage).get("rattrapage"),
                "date_rattrapage": rattrapage.date_rattrapage,
                "note_examen_active": rattrapage.note_examen_active,
                "note_cc_moyenne": rattrapage.note_cc_moyenne if rattrapage.cc_saisi else None,
                "cc_saisi": rattrapage.cc_saisi,
                **_resultat(rattrapage),
            }
        elif normale and normale.examen_saisi:
            resultats["Rattrapage"][nom] = {
                "note_examen": normale.note_examen, "note_examen_rattrapage": None, "rattrapage_saisi": 0,
                "valeur": None, "date_rattrapage": None, "note_examen_active": normale.note_examen_active,
                "note_cc_moyenne": normale.note_cc_moyenne if normale.cc_saisi else None, "cc_saisi": normale.cc_saisi,
                "note_finale": None, "note_pct": None, "grade": None, "point": None, "mention": None,
                "complete": 0, "manquantes": ["Rattrapage"], "statut": None,
            }
    return resultats


def _sessions_avec_choix(args, session_examen=None, type_dexamen=None):
    """Sessions normale et rattrapage de la classe, en respectant le sélecteur. Lecture seule : aucune
    session n'est créée par un PV ou un export. La clé « cc » désigne la session normale (le CC y est porté)."""
    sessions = {
        "normale": _chercher_session(args, TYPE_NORMALE),
        "rattrapage": _chercher_session(args, TYPE_RATTRAPAGE),
    }
    if session_examen:
        cle = _cle_session(type_dexamen)
        sessions[cle] = _valider_session_cible(args, session_examen, TYPE_DE_SESSION[cle]) or sessions[cle]
    sessions["cc"] = sessions["normale"]
    return sessions


@frappe.whitelist()
def lister_sessions(academic_year, filiere, niveau, semestre, teaching_unit=None):
    """Sessions d'examen disponibles pour le contexte de saisie (sélecteur de session).

    Le contrôle continu est porté par la session normale : la liste « cc » est celle des sessions normales.
    """
    if teaching_unit:
        _verifier_acces_enseignant(teaching_unit)
    args = {
        "academic_year": academic_year,
        "filiere": filiere,
        "niveau": niveau,
        "semestre": _semestre_effectif(
            {"academic_year": academic_year, "semestre": semestre, "teaching_unit": teaching_unit}
        )
        if teaching_unit
        else semestre,
    }
    resultat = {}
    for cle, type_dexamen in (
        ("normale", TYPE_NORMALE),
        ("rattrapage", TYPE_RATTRAPAGE),
    ):
        items = []
        for s in _sessions_couvrant(args, type_dexamen):
            ues = frappe.get_all(
                "Session Examen Note",
                filters={"session_examen": s["name"]},
                fields=["teaching_unit"],
                distinct=True,
                pluck="teaching_unit",
            )
            items.append(
                {
                    "name": s["name"],
                    "statut": s["statut"],
                    "date_debut": s["date_debut"],
                    "date_de_fin": s["date_de_fin"],
                    "date_publication": s["date_publication"],
                    "nb_notes": frappe.db.count("Session Examen Note", {"session_examen": s["name"]}),
                    "nb_ues": len(ues),
                    "ues": sorted(ues),
                }
            )
        resultat[cle] = items
    resultat["cc"] = resultat["normale"]
    return resultat


def _colonnes_saisie(teaching_unit, formula, libelles_cc=()):
    """Colonnes de l'écran pour chaque évaluation, d'après la formule de la matière.

    CC : une colonne par contrôle continu réglé (CC1, CC2…) + CCTP / TP si la formule les prévoit.
    Examen : EXAM + EXAMTP / Rapport / Compétence si la formule les prévoit. Sans formule, les colonnes
    usuelles du type de matière sont proposées (la note restera en attente tant qu'aucune formule n'existe).
    """
    from udshed.utils import colonnes_cc

    if formula:
        requises = set(composantes_requises(formula))
    else:
        type_ue = frappe.db.get_value("Teaching Unit", teaching_unit, "type_ue") or "Sans TP"
        requises = {CC, EXAM} | ({CCTP, EXAMTP} if type_ue == "Avec TP" else set()) \
            | ({"Rapport"} if type_ue == "Stage SMSB" else set())
        if type_ue == "Examen seul":
            requises = {EXAM}
    cols = {"cc": [], "examen": []}
    if CC in requises:
        for c in colonnes_cc.colonnes_affichees(teaching_unit, libelles_cc):
            cols["cc"].append({"field": "cc:" + c.libelle, "label": c.libelle, "coefficient": c.coefficient,
                               "type": "cc"})
    for mode, liste in COMPOSANTES_ECRAN.items():
        for composante, cle, libelle in liste:
            if composante in requises:
                cols[mode].append({"field": cle, "label": libelle, "type": cle})
    return cols


def _lignes_unifiees(students, notes, teaching_unit=None, sessions=None, eligibles=None):
    """Lignes de l'écran : une ligne par étudiant inscrit.

    Source unique : la note de la session normale (CC par colonne, CCTP, TP, EXAM, EXAMTP, rapport,
    compétence) et, pour le rattrapage, la note de la session de rattrapage. Chaque ligne porte :
    - ``valeurs`` : {clé de colonne: nombre | "ABS"} ;
    - le résultat (vide tant que la note est incomplète) et les évaluations manquantes ;
    - ``verrouillee`` : note validée / publiée (modification par demande de correction) ;
    - les codes d'anonymat de la matière (examen et rattrapage) et l'admissibilité au rattrapage.
    """
    sessions = sessions or {}
    codes = _codes_anonymes(students, teaching_unit, TYPE_NORMALE)
    codes_rt = _codes_anonymes(students, teaching_unit, TYPE_RATTRAPAGE)
    lignes = []
    for s in students or []:
        nom = s["student"]
        ex = (notes or {}).get("Examen", {}).get(nom, {})
        rt = (notes or {}).get("Rattrapage", {}).get(nom, {})
        valeurs = ex.get("valeurs") or {}
        lignes.append(
            {
                "matricule": s.get("matricule") or "",
                "nom": s.get("nom") or "",
                "prenom": s.get("prenom") or "",
                "code_anonyme": codes.get(nom, ""),
                "code_anonyme_rattrapage": codes_rt.get(nom, ""),
                "student": nom,
                "valeurs": valeurs,
                # Valeurs numériques historiques (PV, exports) : ABS vaut 0.
                "cc": ex.get("note_cc_moyenne") if ex.get("cc_saisi") else None,
                "cctp": ex.get("note_cctp") if ex.get("cctp_saisi") else None,
                "examtp": ex.get("note_examtp") if ex.get("examtp_saisi") else None,
                "examen": ex.get("note_examen") if ex.get("examen_saisi") else None,
                "tp": ex.get("note_tp") if ex.get("tp_saisi") else None,
                "rapport": ex.get("note_rapport") if ex.get("rapport_saisi") else None,
                "competence": ex.get("note_competence") if ex.get("competence_saisi") else None,
                "note_finale": ex.get("note_finale"),
                "note_pct": ex.get("note_pct"),
                "grade": ex.get("grade"),
                "point": ex.get("point"),
                "mention": ex.get("mention"),
                "statut": ex.get("statut"),
                "complete": ex.get("complete", 0),
                "manquantes": ex.get("manquantes") or [],
                "verrouillee": ex.get("statut") in ("Validé", "Publié"),
                "examen_leve": _anonymat_leve(sessions.get("normale"), teaching_unit, nom),
                "rattrapage": {
                    "valeur": rt.get("valeur"),
                    "note_examen": rt.get("note_examen"),
                    "note_cc_moyenne": rt.get("note_cc_moyenne"),
                    "note_examen_active": rt.get("note_examen_active"),
                    "note_finale": rt.get("note_finale"),
                    "note_pct": rt.get("note_pct"),
                    "grade": rt.get("grade"),
                    "point": rt.get("point"),
                    "complete": rt.get("complete", 0),
                    "manquantes": rt.get("manquantes") or [],
                    "verrouillee": rt.get("statut") in ("Validé", "Publié"),
                    "leve": _anonymat_leve(sessions.get("rattrapage"), teaching_unit, nom),
                    "eligible": None if eligibles is None else bool(eligibles.get(nom)),
                },
            }
        )
    return lignes


@frappe.whitelist()
def charger_data(academic_year, filiere, niveau, semestre, teaching_unit, type_dexamen=None, session_examen=None):
    """Configuration, matière, étudiants et notes pour l'écran de saisie.

    Lecture seule : aucune session n'est créée au chargement (elle l'est au premier enregistrement).
    """
    _verifier_acces_enseignant(teaching_unit)
    from udshed.utils import perimetre

    perimetre.exiger_filiere(filiere)
    config = _get_config()

    if config["exiger_programmation"] and not _verifier_programmation(academic_year, teaching_unit):
        frappe.throw(
            _(
                "L'UE {0} n'a aucune évaluation (CC, examen ou rattrapage) programmée pour {1} "
                "dans le planning académique."
            ).format(teaching_unit, academic_year)
        )

    ue_info = _get_ue_info(teaching_unit, filiere, niveau)
    students = _get_etudiants(academic_year, filiere, niveau, teaching_unit)

    semestre_effectif = _semestre_effectif({
        "academic_year": academic_year,
        "semestre": semestre,
        "teaching_unit": teaching_unit,
    })
    args = {
        "academic_year": academic_year,
        "semestre": semestre_effectif,
        "filiere": filiere,
        "niveau": niveau,
        "teaching_unit": teaching_unit,
    }
    sessions_raw = _sessions_avec_choix(args, session_examen, type_dexamen)

    sessions_meta = {}
    for cle, type_session in (("normale", TYPE_NORMALE), ("rattrapage", TYPE_RATTRAPAGE)):
        session = sessions_raw.get(cle)
        meta = (frappe.db.get_value("Session Examen", session, ["statut", "date_publication"], as_dict=True)
                or {}) if session else {}
        sessions_meta[cle] = {
            "name": session,
            "statut": meta.get("statut"),
            "date_publication": meta.get("date_publication"),
            "planifie": _verifier_programmation(academic_year, teaching_unit, type_session),
        }
    sessions_meta["cc"] = dict(sessions_meta["normale"], planifie=_verifier_programmation(
        academic_year, teaching_unit, TYPE_CC) or sessions_meta["normale"]["planifie"])

    notes = _charger_notes(students, teaching_unit, sessions_raw)
    formula, cycle = _formule_matiere(teaching_unit, niveau, students)
    libelles_cc = [i["cc_label"] for n in notes["CC"].values() for i in n.get("notes_cc") or []]

    eligibles = None
    if _mode_saisie(type_dexamen) == "rattrapage":
        from udshed.utils import rattrapage as regle

        eligibles = regle.eligibles([s["student"] for s in students], teaching_unit, academic_year,
                                    semestre_effectif, filiere, niveau)

    return {
        "config": config,
        "saisie": _etats_saisie(academic_year, semestre_effectif, teaching_unit, filiere, niveau, sessions_raw),
        "ue_info": ue_info,
        "formule": _serialiser_formule(formula, cycle) if formula else None,
        "colonnes": _colonnes_saisie(teaching_unit, formula, libelles_cc),
        "methode_cc": dict(zip(("methode", "n"), methode_cc(formula))),
        "students": students,
        "sessions": sessions_meta,
        "sessions_liste": lister_sessions(
            academic_year, filiere, niveau, semestre_effectif, teaching_unit
        ),
        "notes": notes,
        "lignes": _lignes_unifiees(students, notes, teaching_unit, sessions_raw, eligibles),
        # Seul l'enseignant de la matière saisit : les autres consultent (grille en lecture seule).
        "modifiable": peut_saisir(teaching_unit),
    }


@frappe.whitelist()
def colonnes_cc(teaching_unit):
    """Colonnes de contrôle continu de la matière (CC1, CC2… et coefficients)."""
    from udshed.utils import colonnes_cc as cc

    _verifier_acces_enseignant(teaching_unit)
    return [dict(c) for c in cc.colonnes_affichees(teaching_unit, cc._libelles_saisis(teaching_unit))]


@frappe.whitelist(methods=["POST"])
def definir_colonnes_cc(teaching_unit, colonnes):
    """Règle les colonnes de contrôle continu de la matière (réservé à l'enseignant de la matière)."""
    from udshed.utils import colonnes_cc as cc

    _verifier_acces_enseignant(teaching_unit, ecriture=True)
    if isinstance(colonnes, str):
        colonnes = frappe.parse_json(colonnes) or []
    return [dict(c) for c in cc.definir(teaching_unit, colonnes)]


# ---------------------------------------------------------------------- #
#  Saisie par matière : tronc commun et cours liés regroupés, raccourci entre classes
# ---------------------------------------------------------------------- #
CHAMP_SAISI_PAR_MODE = {"cc": "cc_saisi", "examen": "examen_saisi", "rattrapage": "rattrapage_saisi"}


def _classes_de(teaching_unit, filtre_filiere):
    lignes = frappe.db.sql("""
        select l.filiere, l.niveau, fl.level, f.name_of_field, f.faculte
        from `tabCourse Field of study level item` l
        join `tabField of study Level` fl on fl.name = l.niveau
        join `tabField of study` f on f.name = l.filiere
        where l.parent = %s and l.parenttype = 'Teaching Unit'
        order by f.name_of_field, fl.idx""", teaching_unit, as_dict=True)
    return [l for l in lignes if filtre_filiere(l.filiere)]


def _avancement(academic_year, semestre, teaching_unit, filiere, niveau_label, mode):
    """(effectif, saisies) de la classe pour le type d'évaluation : étudiants attendus sur la feuille, et ceux dont
    la note de ce type est saisie. Au rattrapage, l'effectif est celui des admissibles."""
    etudiants = [e["student"] for e in _get_etudiants(academic_year, filiere, niveau_label, teaching_unit)]
    if mode == "rattrapage" and etudiants:
        from udshed.utils import rattrapage as regle

        try:
            ok = regle.eligibles(etudiants, teaching_unit, academic_year, semestre, filiere, niveau_label)
            etudiants = [e for e in etudiants if ok.get(e)]
        except Exception:
            frappe.log_error(frappe.get_traceback(), "Saisie par matière : admissibles au rattrapage")
    if not etudiants:
        return 0, 0
    saisis = frappe.db.sql(f"""
        select count(distinct n.student) from `tabSession Examen Note` n
        where n.teaching_unit = %s and n.student in %s and n.{CHAMP_SAISI_PAR_MODE[mode]} = 1""",
                           (teaching_unit, tuple(etudiants)))[0][0]
    return len(etudiants), saisis


@frappe.whitelist()
def matieres_de_saisie(academic_year, semestre=None, type_dexamen=None, teaching_unit=None):
    """Matières de l'utilisateur pour la saisie « par matière » : un tronc commun (une matière, plusieurs classes)
    ou des cours liés (même groupe de cours commun, souvent le même enseignant) forment UNE entrée, avec ses
    classes. Avec `teaching_unit` : seulement l'entrée qui contient ce cours, avec l'avancement de chaque classe
    (raccourci entre classes de la page de saisie).

    [{cle, libelle, classes: [{teaching_unit, intitule, filiere, filiere_label, faculte, niveau, niveau_label,
      effectif?, saisies?}]}] — chaque classe reste saisie dans son propre contexte (session, période, formule)."""
    from udshed.utils import acces, perimetre

    lisibles = acces.matieres_lisibles()
    filtre_filiere = (lambda f: True) if lisibles is not None else (lambda f: perimetre.autorisee(f))
    tu_dt = frappe.qb.DocType("Teaching Unit")
    champs = [tu_dt.name, tu_dt.intitule_cours, tu_dt.course, tu_dt.semestre, tu_dt.groupe_cours_commun]
    q = frappe.qb.from_(tu_dt).select(*champs).where(tu_dt.academic_year == academic_year)
    if teaching_unit:
        groupe = frappe.db.get_value("Teaching Unit", teaching_unit, "groupe_cours_commun")
        q = q.where((tu_dt.groupe_cours_commun == groupe) if groupe else (tu_dt.name == teaching_unit))
    elif semestre:
        q = q.where(tu_dt.semestre == semestre)
    cours = [c for c in q.run(as_dict=True) if lisibles is None or c.name in lisibles]

    groupes = {}
    for c in cours:
        classes = _classes_de(c.name, filtre_filiere)
        if not classes:
            continue
        g = groupes.setdefault(c.groupe_cours_commun or c.name, {"cle": c.groupe_cours_commun or c.name,
                                                                "intitules": [], "classes": []})
        intitule = c.intitule_cours or c.course or c.name
        if intitule not in g["intitules"]:
            g["intitules"].append(intitule)
        for l in classes:
            g["classes"].append({"teaching_unit": c.name, "intitule": intitule, "semestre": c.semestre,
                                 "filiere": l.filiere,
                                 "filiere_label": l.name_of_field or l.filiere, "faculte": l.faculte,
                                 "niveau": str(l.niveau), "niveau_label": l.level})

    mode = _mode_saisie(type_dexamen)
    resultat = []
    for g in groupes.values():
        if teaching_unit:
            for cl in g["classes"]:
                cl["effectif"], cl["saisies"] = _avancement(academic_year, cl["semestre"] or semestre, cl["teaching_unit"],
                                                            cl["filiere"], cl["niveau_label"], mode)
        resultat.append({"cle": g["cle"], "libelle": " / ".join(g["intitules"]), "classes": g["classes"]})
    resultat.sort(key=lambda g: g["libelle"].lower())
    return resultat


@frappe.whitelist()
def portee_saisie(academic_year):
    """Filtres de la page de saisie limités aux matières de l'utilisateur pour l'année (comme le planning) :
    facultés, filières et niveaux où il a une matière assignée (enseignant, cours liés compris ; coordonnateur :
    ses classes). {"libre": True} pour les rôles qui lisent toutes les notes de leur périmètre."""
    from udshed.utils import acces

    lisibles = acces.matieres_lisibles()
    if lisibles is None:
        return {"libre": True}
    lignes = frappe.db.sql("""
        select distinct l.filiere, l.niveau, fl.level, f.faculte
        from `tabCourse Field of study level item` l
        join `tabTeaching Unit` tu on tu.name = l.parent
        join `tabField of study Level` fl on fl.name = l.niveau
        join `tabField of study` f on f.name = l.filiere
        where l.parenttype = 'Teaching Unit' and tu.academic_year = %s and tu.name in %s""",
                           (academic_year, tuple(lisibles) or ("",)), as_dict=True) if lisibles else []
    niveaux = {}
    for l in lignes:
        niveaux.setdefault(l.filiere, []).append({"name": str(l.niveau), "level": l.level})
    return {
        "libre": False,
        "facultes": sorted({l.faculte for l in lignes if l.faculte}),
        "filieres": sorted(niveaux),
        "niveaux": niveaux,
    }


@frappe.whitelist()
def get_ues(academic_year, filiere, niveau, semestre=None, teacher=None):
    """Retourne les UE d'un (année, filière, niveau, semestre) pour les filtres de la page."""
    from frappe.query_builder import DocType

    filiere_doc = frappe.get_doc("Field of study", filiere)
    niveau_names = [row.name for row in filiere_doc.field_of_study_level if row.level == niveau]
    if not niveau_names:
        return []

    TeachingUnit = DocType("Teaching Unit")
    CourseLevel = DocType("Course Field of study level item")
    query = (
        frappe.qb.from_(TeachingUnit)
        .join(CourseLevel)
        .on(CourseLevel.parent == TeachingUnit.name)
        .select(
            TeachingUnit.name,
            TeachingUnit.intitule_cours,
            TeachingUnit.course,
            TeachingUnit.semestre,
            TeachingUnit.credits,
        )
        .where(
            (TeachingUnit.academic_year == academic_year)
            & (CourseLevel.filiere == filiere)
            & (CourseLevel.niveau.isin(niveau_names))
        )
        .distinct()
    )
    if semestre:
        query = query.where(TeachingUnit.semestre == semestre)
    lignes = query.run(as_dict=True)
    # Enseignant simple / coordonnateur : seulement les matières qui le concernent (contrôle serveur, quel que
    # soit le filtre choisi à l'écran).
    from udshed.utils import acces

    lisibles = acces.matieres_lisibles()
    if lisibles is not None:
        lignes = [ue for ue in lignes if ue.name in lisibles]
    if teacher:
        # Cours de la classe enseignés par cet enseignant, directement ou via
        # un cours lié d'une autre grille (séance commune).
        from udshed.utils.planning_conflits import enseignants_du_groupe

        lignes = [ue for ue in lignes if teacher in enseignants_du_groupe(ue.name)]

    resultats = []
    for ue in lignes:
        code = ""
        if ue.course:
            code = frappe.db.get_value("Course", ue.course, "code") or ""
        resultats.append(
            {
                "name": ue.name,
                "intitule": ue.intitule_cours or ue.name,
                "code": code,
                "semestre": ue.semestre,
                "credits": ue.credits,
            }
        )
    resultats.sort(key=lambda u: (u["intitule"] or u["name"]).lower())
    return resultats


@frappe.whitelist()
def get_enseignant_courant():
    """Infos sur l'enseignant lié à l'utilisateur connecté (filtre Enseignant / droits)."""
    enseignant = _get_enseignant_courant()
    if not enseignant:
        return None
    return {"name": enseignant, "full_name": _get_enseignant_full_name(enseignant)}


@frappe.whitelist()
def calculer_apercu(student, teaching_unit, notes_cc=None, note_examen=None, note_tp=None, note_examen_rattrapage=None,
                    note_cctp=None, note_examtp=None, valeurs=None, mode=None, academic_year=None, semestre=None):
    """Calcule à la volée (sans enregistrer) la moyenne CC, la note retenue, la note finale et le grade.

    Même moteur que l'enregistrement (Session Examen Note) : l'aperçu affiché est exactement le résultat
    qui sera enregistré. ``valeurs`` suit le format de l'écran ({"cc:CC1": 12, "examen": "ABS", ...}).
    Au rattrapage (``mode="rattrapage"``), les autres composantes sont celles de la session normale.
    """
    _verifier_acces_enseignant(teaching_unit)
    from udshed.udshed.doctype.session_examen_note.session_examen_note import SessionExamenNote  # noqa: F401

    doc = frappe.new_doc("Session Examen Note")
    doc.student = student
    doc.teaching_unit = teaching_unit
    doc.type_ue = frappe.db.get_value("Teaching Unit", teaching_unit, "type_ue") or "Sans TP"

    if isinstance(valeurs, str):
        valeurs = frappe.parse_json(valeurs) or {}
    if isinstance(notes_cc, str):
        try:
            notes_cc = frappe.parse_json(notes_cc) or []
        except Exception:
            notes_cc = []
    ligne = {"valeurs": dict(valeurs or {})}
    if notes_cc is not None:
        ligne["notes_cc"] = notes_cc
    for cle, v in (("note_examen", note_examen), ("note_tp", note_tp), ("note_cctp", note_cctp),
                   ("note_examtp", note_examtp), ("note_examen_rattrapage", note_examen_rattrapage)):
        if v is not None:
            ligne[cle] = v

    if mode == "rattrapage":
        normale = _note_normale_contexte(student, teaching_unit, academic_year, semestre)
        if normale:
            for r in normale.notes_cc:
                doc.append("notes_cc", {"cc_label": r.cc_label, "cc_weight": r.cc_weight, "note_cc": r.note_cc,
                                        "absent": r.absent})
            from udshed.udshed.doctype.session_examen_note.session_examen_note import CHAMPS_REPRIS

            for champ, drapeau in CHAMPS_REPRIS:
                doc.set(champ, normale.get(champ))
                doc.set(drapeau, normale.get(drapeau))
            doc.absences = normale.absences
        doc._type_session = "Examen de rattrapage"
        brut = ligne["valeurs"].get("rattrapage", note_examen_rattrapage)
        valeurs_rt, _r = {"rattrapage": brut}, False
        _appliquer_valeurs(doc, valeurs_rt)
    else:
        doc._type_session = TYPE_NORMALE
        valeurs_n, remplacer = _normaliser_ligne(ligne, teaching_unit)
        _appliquer_valeurs(doc, valeurs_n, remplacer)

    doc.deriver_drapeaux_saisie()
    doc.valider_saisie()
    doc.calculer_note_cc_moyenne()
    doc.calculer_note_examen_active()
    doc.calculer_note_finale()
    doc.determiner_grade()

    formula = doc.formule()
    cycle = get_student_cycle(student)
    complete = bool(doc.note_complete)
    return {
        "note_cc_moyenne": doc.note_cc_moyenne,
        "note_examen_active": doc.note_examen_active,
        "note_finale": doc.note_finale if complete else None,
        "note_pct": doc.note_pct if complete else None,
        "grade": doc.grade,
        "point": doc.point,
        "mention": doc.mention,
        "type_resultat": doc.type_resultat,
        "complete": 1 if complete else 0,
        "manquantes": [LIBELLES_COMPOSANTES.get(c, c) for c in doc.composantes_manquantes()],
        "combinaison": doc.combinaison_detectee(),
        "formule_manquante": formula is None,
        "formule": _serialiser_formule(formula, cycle) if formula else None,
    }


def _note_normale_contexte(student, teaching_unit, academic_year=None, semestre=None):
    filtres = ""
    valeurs = [TYPE_NORMALE, student, teaching_unit]
    if academic_year:
        filtres += " and s.academic_year = %s"
        valeurs.append(academic_year)
    if semestre:
        filtres += " and s.semestre = %s"
        valeurs.append(semestre)
    nom = frappe.db.sql(
        """select n.name from `tabSession Examen Note` n join `tabSession Examen` s on s.name = n.session_examen
        where s.type_dexamen = %s and n.student = %s and n.teaching_unit = %s""" + filtres +
        " order by n.note_complete desc, n.modified desc limit 1", valeurs)
    return frappe.get_doc("Session Examen Note", nom[0][0]) if nom else None


def _controle_saisie(academic_year, filiere, semestre, teaching_unit, mode, session_examen=None, niveau=None):
    """Filière dans le périmètre de l'utilisateur et saisie ouverte (période / dérogation de la classe)."""
    from udshed.utils import perimetre, periode_saisie

    perimetre.exiger_filiere(filiere)
    semestre = _semestre_effectif({"semestre": semestre, "teaching_unit": teaching_unit})
    periode_saisie.exiger_saisie_ouverte(academic_year, semestre, teaching_unit, filiere, mode,
                                         None if mode == "cc" else session_examen, niveau=niveau)


def _etats_saisie(academic_year, semestre, teaching_unit, filiere, niveau, sessions=None):
    """État de la saisie par évaluation (bandeau de l'écran).

    Chaque évaluation suit sa propre période : le CC la période « Contrôle continu », l'examen celle de
    la session normale affichée, le rattrapage celle de la session de rattrapage.
    """
    from udshed.utils import periode_saisie

    if isinstance(sessions, str) or sessions is None:
        sessions = {"normale": sessions, "rattrapage": None}
    par_mode = {"cc": None, "examen": sessions.get("normale"), "rattrapage": sessions.get("rattrapage")}
    etats = {}
    for mode, session in par_mode.items():
        e = periode_saisie.etat(academic_year, semestre, teaching_unit, filiere, mode, session, niveau)
        c = e.pop("confirmation", None)
        e["confirmation"] = {"par": frappe.utils.get_fullname(c.confirme_par), "le": c.confirme_le} if c else None
        etats[mode] = e
    return etats


def _args(academic_year, filiere, niveau, semestre, teaching_unit, session_examen=None):
    return {"academic_year": academic_year, "filiere": filiere, "niveau": niveau,
            "semestre": _semestre_effectif({"academic_year": academic_year, "semestre": semestre,
                                            "teaching_unit": teaching_unit}),
            "teaching_unit": teaching_unit, "session_examen": session_examen or None}


def _session_saisie(args, type_session):
    """Session visée sans la créer (pour le contrôle de période) : la session choisie, sinon celle de la classe."""
    return _valider_session_cible(args, args.get("session_examen"), type_session) or _chercher_session(args, type_session)


@frappe.whitelist()
def enregistrer_evaluations(academic_year, filiere, niveau, semestre, teaching_unit, rows, type_dexamen=None, session_examen=None):
    """Enregistre la saisie des évaluations d'une matière dans la session affichée.

    Chaque ligne : {"student", "valeurs": {"cc:CC1", "cctp", "tp", "examen", "examtp", "rapport",
    "competence"}, "code_anonyme"} — seules les clés envoyées sont modifiées ; une valeur vaut un nombre,
    vide (effacée) ou « ABS » (absent, compte 0). Les anciennes clés (cc, note_cctp, note_examen…) restent
    acceptées. type_dexamen = « Rattrapage » redirige vers enregistrer_rattrapage.
    """
    _verifier_acces_enseignant(teaching_unit, ecriture=True)
    mode = _mode_saisie(type_dexamen)
    if mode == "rattrapage":
        return enregistrer_rattrapage(
            academic_year, filiere, niveau, semestre, teaching_unit, rows, session_examen=session_examen
        )
    args = _args(academic_year, filiere, niveau, semestre, teaching_unit, session_examen)
    _controle_saisie(academic_year, filiere, semestre, teaching_unit, "cc" if mode == "cc" else "examen",
                     _session_saisie(args, TYPE_NORMALE), niveau)
    rows = _valider_lignes(rows)
    _verifier_programmation_requise(args["academic_year"], args["teaching_unit"])
    session = _get_or_create_session(args, TYPE_NORMALE, args.get("session_examen"))
    if type_dexamen and mode == "examen":
        _verifier_codes_anonymes(rows, args, TYPE_NORMALE, session)
    n = _enregistrer_lignes(args, rows, session)
    return {"saved": n, "type_dexamen": mode, "session_examen": session}


@frappe.whitelist()
def enregistrer_rattrapage(academic_year, filiere, niveau, semestre, teaching_unit, rows, session_examen=None):
    """Enregistre les notes de rattrapage (étudiants admissibles uniquement)."""
    _verifier_acces_enseignant(teaching_unit, ecriture=True)
    args = _args(academic_year, filiere, niveau, semestre, teaching_unit, session_examen)
    _controle_saisie(academic_year, filiere, semestre, teaching_unit, "rattrapage",
                     _session_saisie(args, TYPE_RATTRAPAGE), niveau)
    rows = _valider_lignes(rows)
    if any("code_anonyme" in r for r in rows):
        session = _session_saisie(args, TYPE_RATTRAPAGE)
        _verifier_codes_anonymes(rows, args, TYPE_RATTRAPAGE, session, cle="rattrapage")
    return {"saved": _sauvegarder_rattrapage(args, rows)}


CHAMP_SAISI = {TYPE_CC: "cc_saisi", TYPE_NORMALE: "examen_saisi", TYPE_RATTRAPAGE: "rattrapage_saisi"}


def notes_manquantes(session):
    """Notes de la session dont l'évaluation de la session n'est pas saisie, par matière.

    Returns:
        list[dict]: teaching_unit, intitule, manquantes (nombre d'étudiants)
    """
    type_dexamen = frappe.db.get_value("Session Examen", session, "type_dexamen")
    # Session normale : une note est manquante tant qu'elle est incomplète (une évaluation prévue manque).
    champ = "note_complete" if type_dexamen == TYPE_NORMALE else CHAMP_SAISI.get(type_dexamen)
    if not champ:
        return []
    lignes = frappe.db.sql(
        f"""SELECT teaching_unit, COUNT(*) AS n FROM `tabSession Examen Note`
            WHERE session_examen = %s AND statut IN ('Brouillon', 'Saisi') AND IFNULL(`{champ}`, 0) = 0
            GROUP BY teaching_unit""",
        session, as_dict=True,
    )
    return [{"teaching_unit": l.teaching_unit, "manquantes": l.n,
             "intitule": frappe.db.get_value("Teaching Unit", l.teaching_unit, "intitule_cours") or l.teaching_unit}
            for l in lignes]


@frappe.whitelist()
def apercu_validation(session):
    """Avant de valider : nombre de notes à valider et notes non saisies par matière."""
    _verifier_droit_session(session)
    a_valider = frappe.db.count("Session Examen Note", {"session_examen": session, "statut": ["in", ["Brouillon", "Saisi"]]})
    return {"a_valider": a_valider, "manquantes": notes_manquantes(session)}


@frappe.whitelist()
def valider_notes(session, forcer=0):
    """Valide toutes les notes d'une session d'examen (statut -> « Validé »).

    Étape obligatoire avant la publication : une session ne peut être
    publiée que si toutes ses notes sont validées. Des notes non saisies
    (absences, copies manquantes) bloquent la validation, sauf décision
    explicite (`forcer`) de la personne qui valide.

    Args:
        session: Nom du document Session Examen

    Returns:
        dict: {"session": ..., "validated": n}
    """
    _verifier_droit_session(session)
    _verifier_programmation_sessions(session)
    manquantes = notes_manquantes(session)
    if manquantes and not frappe.utils.cint(forcer):
        frappe.throw(
            _("{0} note(s) ne sont pas saisies : {1}. Complétez la saisie, ou confirmez la validation en l'état "
              "(les absents gardent une note vide).").format(
                sum(m["manquantes"] for m in manquantes),
                ", ".join("{0} ({1})".format(m["intitule"], m["manquantes"]) for m in manquantes)),
            title=_("Saisie incomplète"),
        )
    names = frappe.get_all(
        "Session Examen Note",
        filters={"session_examen": session, "statut": ["in", ["Brouillon", "Saisi"]]},
        pluck="name",
    )
    for name in names:
        frappe.db.set_value("Session Examen Note", name, "statut", "Validé")

    return {"session": session, "validated": len(names)}


@frappe.whitelist()
def publier_session(session):
    """Publie une session d'examen.

    Toutes les notes de la session passent au statut « Publié » et
    deviennent consultables au babillard public. La publication n'est pas
    définitive : les notes restent modifiables (corrections / réclamations)
    après publication.

    La publication est **idempotente** : republier une session déjà
    marquée « Publiée » publie les notes restées en attente (saisies ou
    validées après une correction) sans planter ni re-valider l'ensemble.
    C'est volontaire pour réparer les sessions dont le champ statut avait
    été positionné sur « Publiée » à la main, sans publier leurs notes.

    Args:
        session: Nom du document Session Examen

    Returns:
        dict: {"name", "statut", "date_publication", "publied"}
    """
    _verifier_droit_session(session)
    doc = frappe.get_doc("Session Examen", session)
    deja_publiee = doc.statut == "Publiée"

    if not deja_publiee:
        _verifier_programmation_sessions(session)

    # Garde métier : une session jamais publiée ne se publie qu'avec des
    # notes validées. Sauf si le document est déjà étiqueté « Publiée » :
    # c'est alors une re-publication (notes corrigées/ajoutées ensuite).
    if not deja_publiee:
        non_validees = frappe.db.count(
            "Session Examen Note",
            {"session_examen": session, "statut": ["not in", ["Validé", "Publié"]]},
        )
        if non_validees:
            frappe.throw(
                _("Impossible de publier : {0} note(s) de la session {1} ne sont pas validées. "
                  "Validez d'abord les notes avant de publier.").format(non_validees, session)
            )

    notes = frappe.get_all(
        "Session Examen Note",
        filters={"session_examen": session, "statut": ["!=", "Publié"]},
        pluck="name",
    )
    for name in notes:
        frappe.db.set_value("Session Examen Note", name, "statut", "Publié")

    doc.db_set("statut", "Publiée")
    if not doc.date_publication:
        doc.db_set("date_publication", today())

    echecs = _declencher_calcul_resultats_post_publication(doc)
    progressions = _declencher_progression_post_publication(doc)
    _declencher_notification_publication(doc)
    # Fin d'année : délibération préparée en brouillon, doyen prévenu (le jury décide).
    from udshed.notifications.evenements import apres_publication

    apres_publication(doc)

    if echecs:
        # La publication reste valide (les notes sont visibles au babillard),
        # mais le coordinateur doit voir que les résultats aval n'ont pas été
        # produits : sans ce retour, l'échec ne se lisait que dans l'Error Log.
        frappe.msgprint(
            _("Session publiée, mais le calcul des résultats a échoué pour {0} cas. "
              "Relancez « Calculer les résultats » une fois la cause corrigée.").format(
                len(echecs)
            ),
            title=_("Résultats incomplets"),
            indicator="orange",
        )

    return {
        "name": doc.name,
        "statut": doc.statut,
        "date_publication": doc.date_publication,
        "publied": len(notes),
        "echecs_resultats": echecs,
        "progressions": progressions,
    }


def _declencher_progression_post_publication(session_doc):
    """Calcule la progression académique des étudiants publiés.

    Exécuté uniquement ici, à la publication officielle : ni la saisie ni le
    calcul des moyennes ne font progresser un étudiant. Un échec est
    journalisé sans annuler la publication.
    """
    try:
        from udshed.api.progression import progression_apres_publication

        return progression_apres_publication(session_doc)
    except Exception:
        frappe.log_error(
            frappe.get_traceback(),
            "udshed: progression post-publication {}".format(session_doc.name),
        )
        return {"par_statut": {}, "echecs": []}


def _declencher_notification_publication(session_doc):
    """Planifie l'envoi des e-mails de publication (après le commit).

    L'envoi est confié à un worker RQ déclenché uniquement après la
    validation du commit : les notes sont alors effectivement publiées,
    ce qui garantit qu'aucun e-mail ne part avant la publication.
    """
    try:
        # Les e-mails sont déposés dans la file d'envoi (Email Queue) dans la transaction de
        # publication : ils ne partent qu'après le commit, et ne dépendent plus d'un worker RQ
        # (un job jamais exécuté laissait les étudiants sans e-mail).
        from udshed.api.note_notification import notifier_publication_matiere

        notifier_publication_matiere(session_doc.name, differe=True)
    except Exception:
        frappe.log_error(
            frappe.get_traceback(),
            "udshed: planification notification publication {}".format(session_doc.name),
        )


def _declencher_calcul_resultats_post_publication(session_doc):
    """Déclenche le calcul des Resultat Académique / Resultat Semestre
    pour les étudiants dont les notes viennent d'être publiées.

    Chaque student × session_normale du semestre est traité séparément.
    Un échec est journalisé **et renvoyé** : l'appelant peut ainsi prévenir
    l'utilisateur au lieu de laisser une session « Publiée » dont les
    résultats n'existent pas.

    Returns:
        list[dict]: une entrée par échec {student, session, message}
    """
    from udshed.api.resultat_academique import _calculer_resultat_session as calculer_resultat_session

    students = frappe.db.sql_list(
        """
        SELECT DISTINCT student
        FROM `tabSession Examen Note`
        WHERE session_examen = %s AND statut = 'Publié'
        """,
        session_doc.name,
    )
    if not students:
        return []

    sessions_normales = frappe.get_all(
        "Session Examen",
        filters={
            "academic_year": session_doc.academic_year,
            "semestre": session_doc.semestre,
            "type_dexamen": TYPE_NORMALE,
        },
        pluck="name",
    )

    echecs = []
    for student in students:
        for sess in sessions_normales:
            if not frappe.db.exists(
                "Session Examen Note",
                {"session_examen": sess, "student": student, "statut": "Publié"},
            ):
                continue
            try:
                calculer_resultat_session(student, sess)
            except Exception as exc:
                frappe.log_error(
                    frappe.get_traceback(),
                    "udshed: calcul résultat post-publication",
                )
                echecs.append({
                    "student": student,
                    "session": sess,
                    "message": str(exc),
                })
        # Persiste le Resultat Semestre (MPS / MPC) : c'est lui qui alimente
        # le relevé de notes et les résultats académiques du semestre.
        try:
            from udshed.api.resultat_academique import _calculer_et_sauvegarder_mps_mpc as calculer_et_sauvegarder_mps_mpc

            calculer_et_sauvegarder_mps_mpc(
                student, session_doc.semestre, session_doc.academic_year
            )
        except Exception as exc:
            frappe.log_error(
                frappe.get_traceback(),
                "udshed: sauvegarde Resultat Semestre post-publication",
            )
            echecs.append({
                "student": student,
                "session": session_doc.name,
                "message": _("Resultat Semestre non enregistré — {0}").format(exc),
            })

    return echecs


def _colonnes_cc(cc_columns):
    """Normalise la liste des colonnes CC envoyee par le client (labels [+ poids])."""
    if isinstance(cc_columns, str):
        try:
            cc_columns = frappe.parse_json(cc_columns)
        except Exception:
            cc_columns = None
    return [
        c if isinstance(c, dict) else {"label": c, "weight": 1}
        for c in (cc_columns or [])
    ]


def _en_tetes(type_dexamen, cc_columns):
    colonnes = [_("Matricule"), _("Nom"), _("Prénom"), _("Crédit")]
    if type_dexamen == "CC":
        return colonnes + [c.get("label") for c in cc_columns] + [_("Moyenne CC")]
    if type_dexamen == "Examen":
        return colonnes + [_("Note d'examen")]
    if type_dexamen == "TP":
        return colonnes + [_("Note de TP")]
    if type_dexamen == "Rattrapage":
        return [_("Matricule"), _("Nom"), _("Prénom"), _("Note d'examen initiale"), _("Note de rattrapage"), _("Note retenue")]
    return colonnes


def _ue_a_tp(teaching_unit):
    """Vrai si le cours (Teaching Unit) a des Travaux Pratiques (type UE « Avec TP »)."""
    if not teaching_unit:
        return False
    return (frappe.db.get_value("Teaching Unit", teaching_unit, "type_ue") or "") == "Avec TP"


def _entetes_avec_tp(entetes, type_dexamen, teaching_unit):
    """Insère la colonne « Note de TP » dans un modèle d'examen si le cours a un TP."""
    if type_dexamen != "Examen" or not _ue_a_tp(teaching_unit):
        return entetes
    entetes = list(entetes)
    if _("Note de TP") not in entetes:
        pos = entetes.index(_("Note d'examen")) if _("Note d'examen") in entetes else len(entetes)
        entetes.insert(pos, _("Note de TP"))
    return entetes


def _repondre_xlsx(rows, filename):
    from frappe.utils.xlsxutils import make_xlsx

    xlsx = make_xlsx(rows, "Notes")
    frappe.response["filename"] = filename
    frappe.response["filecontent"] = xlsx.getvalue()
    frappe.response["type"] = "download"
    frappe.response["content_type"] = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@frappe.whitelist()
def export_modele(type_dexamen, cc_columns=None):
    """Télécharge un modèle Excel vierge pour la saisie des notes."""
    cc_columns = _colonnes_cc(cc_columns)
    _repondre_xlsx([_en_tetes(type_dexamen, cc_columns)], "modele_{0}.xlsx".format(type_dexamen.lower()))


def _html_en_pdf(html):
    """Convertit du HTML en PDF (octets).

    Utilise d'abord le générateur standard de Frappe (wkhtmltopdf). S'il
    n'est pas installé, repli sur WeasyPrint (dépendance de Frappe, déjà
    utilisée par les autres PDF de l'app) avec la même page A4 paysage.
    """
    from udshed.utils import actes as moteur
    from udshed.utils.licence import avec_filigrane

    html = avec_filigrane(html)  # fiches d'anonymat, feuilles de saisie, notes de CC… : filigrane Udshed
    if moteur.MARQUE_MOTEUR in html:
        # Fiche produite par son modèle (éditeur de modèles) : rendu du moteur (format du modèle, pied de page,
        # « page n / n »). wkhtmltopdf ne sert qu'aux gabarits d'origine, sans modèle actif.
        return moteur.pdf_depuis_html(html)
    try:
        from frappe.utils.pdf import get_pdf

        return get_pdf(html)
    except Exception:
        pass  # wkhtmltopdf absent ou en échec : repli silencieux (cas normal sans wkhtmltopdf)

    from weasyprint import CSS, HTML

    page = CSS(string="@page { size: A4 landscape; margin: 18mm 14mm 14mm 14mm; }")
    return HTML(string=html, base_url=frappe.utils.get_url()).write_pdf(stylesheets=[page])



def _fmt(v):
    if v is None or v == "":
        return ""
    return str(flt(v))


def _fmt_pct(v):
    if v is None or v == "":
        return ""
    return "{0} %".format(flt(v))


def _code_classe(fos_code, niveau_label):
    """Code de classe compact pour le bandeau du PV (ex : IRT + Licence 3 -> IRT3)."""
    match = re.search(r"(\d+)", niveau_label or "")
    if match and fos_code:
        return "{0}{1}".format(fos_code, match.group(1))
    return niveau_label or ""


def _code_semestre(semestre_label):
    """Code semestre compact pour le bandeau du PV (ex : Semestre 6 -> SEM6)."""
    match = re.search(r"(\d+)", semestre_label or "")
    if match:
        return "SEM{0}".format(match.group(1))
    return semestre_label or ""


def _html_pv_matiere_pdf(
    ecole,
    institut,
    departement,
    logo_html,
    logo_wm,
    classe,
    annee,
    semestre_label,
    matiere,
    code_matiere,
    inscrits,
    admis,
    echecs,
    taux,
    evaluations,
    lignes,
):
    """Construit le HTML du procès-verbal de la matière (modèle UDM, A4 paysage).

    Toutes les valeurs affichées proviennent du moteur central
    (Session Examen Note) : composantes CC/CCTP/EXAMTP/EXAM, moyenne %,
    grade et points. Aucune donnée n'est recalculée ici.
    """

    def esc(v):
        return frappe.utils.escape_html(str(v) if v is not None else "")

    def note(v):
        return esc(_fmt(v))

    eval_rows = ""
    for ev in evaluations or []:
        eval_rows += (
            "<tr>"
            "<td>{0}</td><td>{1}</td><td>{2}</td><td>{3}</td>"
            "</tr>"
        ).format(esc(ev.get("type")), esc(ev.get("code")), esc(ev.get("matiere")), esc(ev.get("date")))

    notes_rows = ""
    for i, ligne in enumerate(lignes or [], start=1):
        nom_complet = "{0} {1}".format(ligne.get("nom") or "", ligne.get("prenom") or "").strip()
        pct = ligne.get("note_pct")
        notes_rows += (
            "<tr>"
            "<td>{0}</td>"
            "<td>{1}</td>"
            "<td class='nom-cell'>{2}</td>"
            "<td>{3}</td>"
            "<td>{4}</td>"
            "<td>{5}</td>"
            "<td>{6}</td>"
            "<td>{7}</td>"
            "<td>{8}</td>"
            "<td>{9}</td>"
            "</tr>"
        ).format(
            i,
            esc(ligne.get("matricule")),
            esc(nom_complet),
            note(ligne.get("cc")),
            note(ligne.get("cctp")),
            note(ligne.get("examtp")),
            note(ligne.get("examen")),
            esc("{0:.2f}%".format(flt(pct))) if pct is not None else "",
            esc(ligne.get("grade")),
            note(ligne.get("point")),
        )

    if not notes_rows:
        notes_rows = "<tr><td colspan='10' style='padding:12px;color:#666;'>Aucun étudiant inscrit</td></tr>"

    titre_matiere = esc(matiere or "")
    if code_matiere:
        titre_matiere += "({0})".format(esc(code_matiere))

    # Filigrane : logo UDSHED en image (data-URI embarquée) si dispo,
    # sinon repli sur le nom de l'établissement en texte.
    wm_html = ""
    if logo_wm:
        wm_html = '<img src="{0}" alt="">'.format(esc(logo_wm))
    else:
        wm_html = esc(ecole)

    # Rendu de secours (sans modèle « Procès-verbal de matière » actif) : mise en page d'origine.
    param = frappe._dict(titre="PROCES VERBAL DE LA MATIERE:")
    signatures_html = "".join(
        '<div class="signature">{0}</div>'.format(s)
        for s in ("VICE DOYEN", "COORDONATEUR", "RESP ACADEMIQUE", "CHEF UNITE")
    )
    mention_html = ""

    return """
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
    * {{ box-sizing: border-box; }}

    body {{
        margin: 0;
        padding: 0;
        background: #ffffff;
        font-family: "Times New Roman", Times, serif;
        color: #000;
    }}

    @page {{ size: A4 landscape; margin: 10mm 12mm; }}

    .page {{ position: relative; }}

    /* ================= HEADER ================= */
    .header {{
        border-bottom: 2px solid #999;
        position: relative;
        margin-bottom: 30px;
        padding-bottom: 8px;
        min-height: 85px;
    }}

    .universite {{
        position: absolute;
        left: 0;
        top: 0;
        color: #071c9d;
        line-height: 1.1;
    }}

    .universite .nom {{
        font-family: Arial, Helvetica, sans-serif;
        font-size: 21px;
        font-weight: bold;
    }}

    .universite .institut {{
        font-family: Arial, Helvetica, sans-serif;
        font-size: 14px;
        margin-top: 4px;
    }}

    .universite .departement {{
        font-family: Arial, Helvetica, sans-serif;
        font-size: 13px;
        margin-top: 3px;
    }}

    .logo {{
        position: absolute;
        right: 0;
        top: -5px;
        width: 110px;
        height: 95px;
        display: flex;
        align-items: center;
        justify-content: center;
    }}
    .logo img {{ max-width: 105px; max-height: 90px; }}

    /* ================= INFORMATIONS ================= */
    .info-header {{
        width: 100%;
        border-collapse: collapse;
        table-layout: fixed;
        margin-bottom: 0;
    }}

    .info-header td {{
        border: 2px solid #222;
        background: #dce2e8;
        text-align: center;
        vertical-align: middle;
        height: 52px;
        font-size: 19px;
        font-weight: bold;
    }}

    .info-header .annee {{ line-height: 1; }}
    .info-header .annee span {{ display: block; font-size: 19px; margin-top: 3px; }}

    /* ================= TITRE ================= */
    .titre {{
        border-left: 2px solid #222;
        border-right: 2px solid #222;
        border-bottom: 2px solid #222;
        text-align: center;
        height: 32px;
        font-size: 14px;
        font-weight: bold;
        padding-top: 6px;
    }}
    .titre span {{ font-weight: normal; }}

    /* ================= STATISTIQUES ================= */
    .stats-zone {{ display: flex; width: 100%; margin-top: 0; }}

    .credits {{ width: 58%; padding-top: 12px; }}
    .evaluations {{ width: 42%; padding-top: 0; }}

    .credits-title {{
        width: 145px;
        height: 20px;
        border: 1px solid #333;
        background: #eef1f3;
        text-align: center;
        color: #d00000;
        font-size: 12px;
        font-weight: bold;
        padding-top: 2px;
    }}

    .credits-table {{ border-collapse: collapse; width: 100%; table-layout: fixed; }}
    .credits-table th,
    .credits-table td {{
        border: 1px solid #555;
        text-align: center;
        height: 20px;
        font-size: 11px;
    }}
    .credits-table th {{ background: #eef1f3; color: #174a8b; font-weight: bold; }}
    .credits-table td {{ color: #174a8b; font-weight: bold; }}

    .evaluations-table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
    .evaluations-table th,
    .evaluations-table td {{
        border: 1px solid #444;
        text-align: center;
        height: 19px;
        font-size: 10px;
    }}
    .evaluations-table .title {{
        color: #174a8b;
        background: #eef1f3;
        font-weight: bold;
        height: 18px;
    }}
    .evaluations-table th {{ background: #eef1f3; color: #174a8b; font-weight: bold; }}
    .evaluations-table td {{ color: #174a8b; }}

    /* ================= TABLEAU PRINCIPAL ================= */
    .notes-table {{
        width: 100%;
        border-collapse: collapse;
        table-layout: fixed;
        margin-top: 2px;
    }}

    .notes-table th,
    .notes-table td {{
        border: 1px solid #222;
        text-align: center;
        vertical-align: middle;
    }}

    .notes-table th {{
        height: 26px;
        color: #15519b;
        font-size: 12px;
        font-weight: bold;
        background: #fff;
    }}

    .notes-table td {{ height: 26px; font-size: 12px; }}

    .notes-table .numero {{ width: 42px; }}
    .notes-table .matricule {{ width: 85px; }}
    .notes-table .nom {{ width: 340px; }}
    .notes-table .note {{ width: 52px; }}
    .notes-table .moy {{ width: 58px; }}
    .notes-table .grd {{ width: 48px; }}
    .notes-table .pts {{ width: 50px; }}

    .nom-cell {{ text-align: left !important; padding-left: 8px; white-space: nowrap; }}

    /* ================= SIGNATURES ================= */
    .signatures {{
        width: 100%;
        display: flex;
        justify-content: space-between;
        margin-top: 26px;
    }}

    .signature {{
        width: 23%;
        height: 30px;
        border: 2px solid #222;
        text-align: center;
        font-size: 13px;
        font-weight: bold;
        padding-top: 6px;
    }}

    /* ================= FILIGRANE ================= */
    .watermark {{
        position: fixed;
        left: 50%;
        top: 55%;
        transform: translate(-50%, -50%) rotate(-28deg);
        font-family: Arial, Helvetica, sans-serif;
        font-size: 52px;
        font-weight: bold;
        color: rgba(130, 130, 130, 0.13);
        white-space: nowrap;
        pointer-events: none;
        z-index: 10;
    }}
    .watermark img {{
        width: 150mm;
        opacity: 0.08;
    }}
</style>
</head>
<body>

<div class="page">

    <div class="watermark">{14}</div>

    <div class="header">
        <div class="universite">
            <div class="nom">{0}</div>
            <div class="institut">{1}</div>
            <div class="departement">{2}</div>
        </div>
        <div class="logo">{3}</div>
    </div>

    <table class="info-header">
        <tr>
            <td>{4}</td>
            <td class="annee">
                Année Académique
                <span>{5}</span>
            </td>
            <td>{6}</td>
        </tr>
    </table>

    <div class="titre">
        <b>{15}</b>
        <span>{7}</span>
    </div>

    <div class="stats-zone">
        <div class="credits">
            <div class="credits-title">Credits:</div>
            <table class="credits-table">
                <tr>
                    <th>Inscrits</th>
                    <th>Admis</th>
                    <th>Echecs</th>
                    <th>Taux de réussite</th>
                </tr>
                <tr>
                    <td>{8}</td>
                    <td>{9}</td>
                    <td>{10}</td>
                    <td>{11}</td>
                </tr>
            </table>
        </div>

        <div class="evaluations">
            <table class="evaluations-table">
                <tr>
                    <td colspan="4" class="title">Evaluations effectuées:</td>
                </tr>
                <tr>
                    <th>Type</th>
                    <th>Code</th>
                    <th>Matière</th>
                    <th>Date</th>
                </tr>
                {12}
            </table>
        </div>
    </div>

    <table class="notes-table">
        <thead>
            <tr>
                <th class="numero">N°</th>
                <th class="matricule">Matricule</th>
                <th class="nom">Nom et Prénoms</th>
                <th class="note">CC</th>
                <th class="note">CCTP</th>
                <th class="note">EXAMTP</th>
                <th class="note">EXAM</th>
                <th class="moy">MOY</th>
                <th class="grd">GRD</th>
                <th class="pts">PTS</th>
            </tr>
        </thead>
        <tbody>
            {13}
        </tbody>
    </table>

    <div class="signatures">
        {16}
    </div>
    {17}

</div>

</body>
</html>
    """.format(
        esc(ecole),
        esc(institut),
        esc(departement),
        logo_html,
        esc(classe),
        esc(annee),
        esc(semestre_label),
        titre_matiere,
        inscrits,
        admis,
        echecs,
        taux,
        eval_rows,
        notes_rows,
        wm_html,
        esc(param.titre or "PROCES VERBAL DE LA MATIERE:"),
        signatures_html,
        mention_html,
    )


@frappe.whitelist()
def generer_pdf(academic_year, filiere, niveau, semestre, teaching_unit, session_examen=None, type_dexamen=None):
    """Génère le procès-verbal de la matière au format PDF à partir des données enregistrées.

    Le PV présente, pour chaque étudiant inscrit : les composantes saisies
    (CC, CCTP, EXAMTP, EXAM), la moyenne (%), le grade et les points, ainsi
    que les statistiques de l'UE (inscrits, admis, échecs, taux de réussite)
    et les évaluations de la session. Toutes les valeurs proviennent du
    moteur central (Session Examen Note) — aucune donnée fictive, aucun
    recalcul local. Si un rattrapage est saisi, la note retenue (= MAX
    examen/rattrapage) et le résultat correspondant sont utilisés.
    """
    _verifier_acces_enseignant(teaching_unit)
    args = {
        "academic_year": academic_year,
        "semestre": _semestre_effectif({"academic_year": academic_year, "semestre": semestre, "teaching_unit": teaching_unit}),
        "filiere": filiere,
        "niveau": niveau,
        "teaching_unit": teaching_unit,
    }
    semestre_effectif = args["semestre"]

    ue_info = _get_ue_info(teaching_unit, filiere, niveau)
    students = _get_etudiants(academic_year, filiere, niveau, teaching_unit)

    sessions = _sessions_avec_choix(args, session_examen, type_dexamen)
    notes = _charger_notes(students, teaching_unit, sessions)

    # Lignes unifiées (CC, CCTP, EXAMTP, EXAM + résultat) — même source que la page.
    lignes = _lignes_unifiees(students, notes)

    # Le rattrapage saisi prime : note retenue et résultat de la session de rattrapage.
    notes_rt = notes.get("Rattrapage", {})
    for ligne in lignes:
        rt = notes_rt.get(ligne.get("student")) or {}
        if rt.get("note_pct") is not None:
            ligne["examen"] = rt.get("note_examen_active")
            ligne["note_finale"] = rt.get("note_finale")
            ligne["note_pct"] = rt.get("note_pct")
            ligne["grade"] = rt.get("grade")
            ligne["point"] = rt.get("point")

    # Statistiques de l'UE : admis/échecs selon le seuil de validation du cycle.
    cycle = _cycle_pour_niveau(niveau)
    seuil = get_seuil_validation(cycle)
    evalues = [l for l in lignes if l.get("note_pct") is not None]
    admis = sum(1 for l in evalues if flt(l["note_pct"]) >= seuil)
    echecs = len(evalues) - admis
    taux = "{0:.2f}%".format(admis * 100.0 / len(evalues)) if evalues else ""

    # Évaluations de la session (type + matière + date de début).
    code_matiere = ue_info.get("code") or ""
    evaluations = []
    for type_label, cle in (("CC", "cc"), ("EXAM", "normale"), ("RAT", "rattrapage")):
        date_debut = frappe.db.get_value("Session Examen", sessions[cle], "date_debut") if sessions.get(cle) else None
        evaluations.append(
            {
                "type": type_label,
                "code": "",
                "matiere": code_matiere,
                "date": frappe.utils.formatdate(date_debut, "dd-MM-yyyy") if date_debut else "",
            }
        )

    setting = frappe.get_single("Udshed Setting")
    ecole = setting.school_name or ""

    logo_html = ""
    if setting.school_logo:
        logo_url = setting.school_logo
        if logo_url.startswith("/"):
            logo_url = frappe.utils.get_url(logo_url)
        logo_html = '<img src="{0}" alt="logo">'.format(frappe.utils.escape_html(logo_url))

    logo_wm = ""
    try:
        from udshed.api.school_setting import get_logo_data_uri

        logo_wm = get_logo_data_uri() or ""
    except Exception:
        logo_wm = ""

    fos_doc = frappe.get_doc("Field of study", filiere)
    faculte = ""
    if fos_doc.faculte:
        faculte = frappe.db.get_value("Faculty", fos_doc.faculte, "faculty_name") or ""

    def ancien():
        return _html_pv_matiere_pdf(
            ecole=ecole,
            institut=faculte,
            departement=fos_doc.name_of_field or "",
            logo_html=logo_html,
            logo_wm=logo_wm,
            classe=_code_classe(fos_doc.field_of_study_code or "", niveau),
            annee=academic_year,
            semestre_label=_code_semestre(semestre_effectif),
            matiere=ue_info.get("intitule") or teaching_unit,
            code_matiere=code_matiere,
            inscrits=len(lignes),
            admis=admis,
            echecs=echecs,
            taux=taux,
            evaluations=evaluations,
            lignes=lignes,
        )

    # Modèle de document « Procès-verbal de matière » (éditeur de modèles).
    from udshed.utils import documents

    classe = documents.libelle_classe(filiere, niveau)
    classe.code = _code_classe(fos_doc.field_of_study_code or "", niveau)
    lignes_doc = []
    for i, l in enumerate(lignes, start=1):
        evalue = l.get("note_pct") is not None
        lignes_doc.append({
            "num": i, "matricule": l.get("matricule") or l.get("student"),
            "nom": "{0} {1}".format((l.get("nom") or "").upper(), l.get("prenom") or "").strip(),
            "cc": _fmt(l.get("cc")), "cctp": _fmt(l.get("cctp")), "examtp": _fmt(l.get("examtp")),
            # MOY en pourcentage, comme sur le PV d'origine.
            "exam": _fmt(l.get("examen")), "moy": "{0:.2f}%".format(flt(l["note_pct"])) if evalue else "",
            "grade": l.get("grade") or "",
            "points": _fmt(l.get("point")),
            "_marques": {"moy": "echec"} if evalue and flt(l["note_pct"]) < seuil else {},
        })
    ctx = {
        "classe": classe, "annee": academic_year, "semestre": _code_semestre(semestre_effectif),
        "matiere": frappe._dict(intitule=ue_info.get("intitule") or teaching_unit, code=code_matiere),
        "stats": frappe._dict(inscrits=len(lignes), admis=admis, echecs=echecs, taux=taux),
        "tableaux": {
            "notes": {"colonnes": documents.TYPES["Procès-verbal de matière"]["tableaux"]["notes"][1], "lignes": lignes_doc},
            "evaluations": {"colonnes": documents.TYPES["Procès-verbal de matière"]["tableaux"]["evaluations"][1],
                            "lignes": evaluations},
            "statistiques": {"colonnes": documents.TYPES["Procès-verbal de matière"]["tableaux"]["statistiques"][1],
                             "lignes": [{"inscrits": len(lignes), "admis": admis, "echecs": echecs, "taux": taux}]},
        },
    }
    documents.imprimer("Procès-verbal de matière", ctx, "PV_{0}_{1}.pdf".format(
        (code_matiere or teaching_unit).replace("/", "-"), (niveau or "").replace(" ", "-")), ancien=ancien)


@frappe.whitelist()
def generer_pdf_cc(academic_year, filiere, niveau, semestre, teaching_unit, session_examen=None, type_dexamen=None):
    """Génère la feuille des notes de contrôle continu (CC uniquement).

    Document de travail présentant, pour chaque étudiant inscrit, uniquement
    la note de CC (moyenne harmonisée, plus le CCTP si la formule l'utilise) :
    le « Télécharger PDF » du mode Contrôle continu ne mélange jamais les
    notes d'examen. Le document réutilise le template de la fiche de report.
    """
    _verifier_acces_enseignant(teaching_unit)
    args = {
        "academic_year": academic_year,
        "semestre": _semestre_effectif(
            {
                "academic_year": academic_year,
                "semestre": semestre,
                "teaching_unit": teaching_unit,
            }
        ),
        "filiere": filiere,
        "niveau": niveau,
        "teaching_unit": teaching_unit,
    }
    students = _get_etudiants(academic_year, filiere, niveau, teaching_unit)
    sessions = _sessions_avec_choix(args, session_examen, type_dexamen)
    notes = _charger_notes(students, teaching_unit, sessions)
    lignes = _lignes_unifiees(students, notes, teaching_unit)
    credit = _credits_ue(teaching_unit, filiere, niveau)

    has_cctp = any(ligne.get("cctp") is not None for ligne in lignes)
    from udshed.utils import colonnes_cc as _cc

    libelles_cc = [c.libelle for c in _cc.colonnes_affichees(
        teaching_unit, [k[3:] for l in lignes for k in (l.get("valeurs") or {}) if k.startswith("cc:")])]
    plusieurs_cc = len(libelles_cc) > 1

    ue_info = _get_ue_info(teaching_unit, filiere, niveau)
    code = ue_info.get("code") or ""
    intitule = ue_info.get("intitule") or teaching_unit
    matiere = "{0} — {1}".format(code, intitule) if code and code != intitule else intitule

    colonnes = [_("N°"), _("Matricule"), _("Nom"), _("Prénom"), _("Crédit")]
    if plusieurs_cc:
        colonnes.extend(libelles_cc)
    if has_cctp:
        colonnes.append("CCTP")
    colonnes.append(_("Note CC"))

    lignes_fiche = []
    for i, ligne in enumerate(lignes, start=1):
        valeurs = {
            "N°": i,
            "Matricule": ligne["matricule"] or ligne["student"],
            "Nom": ligne["nom"],
            "Prénom": ligne["prenom"],
            "Crédit": credit,
        }
        if plusieurs_cc:
            for libelle in libelles_cc:
                v = (ligne.get("valeurs") or {}).get("cc:" + libelle)
                valeurs[libelle] = ABS if v == ABS else _fmt(v)
        if has_cctp:
            valeurs["CCTP"] = _fmt(ligne.get("cctp"))
        valeurs["Note CC"] = _fmt(ligne.get("cc"))
        lignes_fiche.append(valeurs)

    from types import SimpleNamespace

    from udshed.api.examen_anonymat import _html_fiche

    session_doc = SimpleNamespace(
        academic_year=academic_year or "",
        semestre=args["semestre"],
        type_dexamen=_("Contrôle continu"),
        statut=(frappe.db.get_value("Session Examen", sessions["cc"], "statut") if sessions.get("cc") else "") or "",
    )
    html = _html_fiche(
        titre=_("Notes de contrôle continu"),
        mention_confidentiel="",
        session_doc=session_doc,
        matiere=matiere,
        colonnes=colonnes,
        lignes=lignes_fiche,
    )

    frappe.response["filename"] = "Notes_CC_{0}.pdf".format(
        teaching_unit.replace("/", "-")
    )
    frappe.response["filecontent"] = _html_en_pdf(html)
    frappe.response["type"] = "download"
    frappe.response["content_type"] = "application/pdf"


def _feuille_saisie_entetes(entetes):
    """Colonnes de la feuille de saisie : Code d'anonymat + Crédit + notes.

    La feuille s'imprime en mode anonyme : la colonne « Matricule » devient
    « Code d'anonymat » et les colonnes Nom / Prénom sont supprimées. Seules
    restent l'identification par code et les colonnes de notes à remplir
    (le crédit est conservé).
    """
    feuille = []
    for h in entetes:
        if h == _("Matricule"):
            feuille.append(_("Code d'anonymat"))
        elif h in (_("Nom"), _("Prénom")):
            continue
        else:
            feuille.append(h)
    if _("Crédit") not in feuille:
        pos = 1 if feuille[0:1] == [_("Code d'anonymat")] else 0
        feuille.insert(pos, _("Crédit"))
    return feuille


@frappe.whitelist()
def export_modele_pdf(
    type_dexamen,
    cc_columns=None,
    academic_year=None,
    filiere=None,
    niveau=None,
    semestre=None,
    teaching_unit=None,
    anonyme=None,
):
    """Télécharge la feuille de saisie des notes en PDF (étudiants pré-remplis).

    La feuille réutilise le template de la fiche de report (logo, bandeau,
    filigrane, signatures) : chaque étudiant figure ligne par ligne,
    identifié uniquement par son **code d'anonymat** (propre à la matière et
    au type d'examen), suivi du crédit de l'UE et des colonnes de notes à
    remplir (cellules blanches). Les colonnes Matricule / Nom / Prénom sont
    supprimées.
    """
    _verifier_acces_enseignant(teaching_unit)
    cc_columns = _colonnes_cc(cc_columns)
    entetes = _en_tetes(type_dexamen, cc_columns)
    if teaching_unit:
        entetes = _entetes_avec_tp(entetes, type_dexamen, teaching_unit)
    entetes = _feuille_saisie_entetes(entetes)

    students = []
    credit = ""
    if teaching_unit and academic_year and filiere and niveau:
        students = _get_etudiants(academic_year, filiere, niveau, teaching_unit)
        credit = _credits_ue(teaching_unit, filiere, niveau)

    codes = _exiger_codes_anonymes(
        students,
        teaching_unit,
        type_dexamen,
        libelle=_("la feuille de saisie"),
    )
    lignes = []
    for s in students:
        ligne = {}
        for h in entetes:
            if h == _("Code d'anonymat"):
                ligne[h] = codes.get(s["student"], "")
            elif h == _("Crédit"):
                ligne[h] = credit
            else:
                ligne[h] = ""
        lignes.append(ligne)

    if type_dexamen == "Examen":
        session_type = _("Examen de session normal")
    elif type_dexamen == "Rattrapage":
        session_type = _("Examen de rattrapage")
    elif type_dexamen == "CC":
        session_type = _("Contrôle continu")
    elif type_dexamen == "TP":
        session_type = _("Travaux pratiques")
    else:
        session_type = type_dexamen or ""

    titre = _("Modèle de saisie des notes — {0}").format(type_dexamen)
    from types import SimpleNamespace

    from udshed.api.examen_anonymat import _html_fiche, _matiere_label

    session_doc = SimpleNamespace(
        academic_year=academic_year or "",
        semestre=_semestre_effectif(
            {
                "academic_year": academic_year,
                "semestre": semestre,
                "teaching_unit": teaching_unit,
            }
        ),
        type_dexamen=session_type,
        statut=_("À saisir"),
    )
    html = _html_fiche(
        titre=titre,
        mention_confidentiel="",
        session_doc=session_doc,
        matiere=_matiere_label(teaching_unit) if teaching_unit else None,
        colonnes=entetes,
        lignes=lignes,
        notes_footer=None,
        vide="&nbsp;",
    )

    frappe.response["filename"] = "Feuille_saisie_{0}.pdf".format(
        type_dexamen.lower()
    )
    frappe.response["filecontent"] = _html_en_pdf(html)
    frappe.response["type"] = "download"
    frappe.response["content_type"] = "application/pdf"


@frappe.whitelist()
def download_fiche_report_pdf(academic_year, filiere, niveau, semestre, teaching_unit, type_dexamen=None, session_examen=None):
    """Fiche de report vierge (Examen ou Rattrapage) avec les codes d'anonymat.

    Fiche que l'enseignant imprime pour relever les notes au moment de la
    correction : chaque étudiant figure ligne par ligne, identifié par son
    code d'anonymat propre à la matière et au type d'examen (normal ou
    rattrapage), avec une colonne vide « Note /20 » à remplir. Aucune copie
    corrigée n'est nécessaire : la fiche est disponible dès l'inscription des
    étudiants. Le template (fiche d'anonymat avec filigrane) est identique
    pour l'examen et le rattrapage ; seul le type d'examen et le jeu de codes
    changent.
    """
    _verifier_acces_enseignant(teaching_unit)
    if _mode_saisie(type_dexamen) == "rattrapage":
        type_reel = TYPE_RATTRAPAGE
        titre = _("Fiche de report — Rattrapage")
        suffixe = "rattrapage"
    else:
        type_reel = TYPE_NORMALE
        titre = _("Fiche de report — Examen normal")
        suffixe = "examen"
    args = {
        "academic_year": academic_year,
        "filiere": filiere,
        "niveau": niveau,
        "semestre": _semestre_effectif(
            {
                "academic_year": academic_year,
                "semestre": semestre,
                "teaching_unit": teaching_unit,
            }
        ),
        "teaching_unit": teaching_unit,
    }
    students = _get_etudiants(academic_year, filiere, niveau, teaching_unit)
    if not students:
        frappe.throw(_("Aucun étudiant inscrit pour générer la fiche de report."))
    codes = _exiger_codes_anonymes(
        students,
        teaching_unit,
        type_reel,
        libelle=_("la fiche de report"),
    )

    ue_info = _get_ue_info(teaching_unit, filiere, niveau)
    code = ue_info.get("code") or ""
    intitule = ue_info.get("intitule") or teaching_unit
    matiere = "{0} — {1}".format(code, intitule) if code and code != intitule else intitule

    # La session choisie au sélecteur prime sur la résolution automatique.
    session_name = _valider_session_cible(args, session_examen, type_reel) or _chercher_session(
        args, type_reel
    )
    if session_name:
        session_doc = frappe.get_doc("Session Examen", session_name)
    else:
        from types import SimpleNamespace

        session_doc = SimpleNamespace(
            academic_year=academic_year,
            semestre=args["semestre"],
            type_dexamen=type_reel,
            statut="",
        )

    colonnes = [_("N°"), _("Code anonymat"), _("Matricule"), _("Nom"), _("Prénom"), _("Note /20")]
    lignes = []
    for i, s in enumerate(students, start=1):
        lignes.append(
            {
                "N°": i,
                "Code anonymat": codes.get(s["student"], ""),
                "Matricule": s.get("matricule") or s.get("student") or "",
                "Nom": s.get("nom") or "",
                "Prénom": s.get("prenom") or "",
                "Note /20": " ",
            }
        )

    from udshed.api.examen_anonymat import _html_fiche

    html = _html_fiche(
        titre=titre,
        mention_confidentiel="",
        session_doc=session_doc,
        matiere=matiere,
        colonnes=colonnes,
        lignes=lignes,
        notes_footer=None,
    )

    frappe.response["filename"] = "Fiche_report_{0}_{1}.pdf".format(
        suffixe, teaching_unit.replace("/", "-")
    )
    frappe.response["filecontent"] = _html_en_pdf(html)
    frappe.response["type"] = "download"
    frappe.response["content_type"] = "application/pdf"


@frappe.whitelist()
def export_notes(academic_year, filiere, niveau, semestre, teaching_unit, type_dexamen, cc_columns=None, anonyme=None, session_examen=None):
    """Exporte les notes déjà saisies au format Excel.

    ``anonyme`` (0/1) : les identités sont remplacées par les codes anonymes
    de la fiche d'anonymat (AN0001…) ; l'import relit ensuite indifféremment
    matricules ou codes anonymes.
    """
    _verifier_acces_enseignant(teaching_unit)
    cc_columns = _colonnes_cc(cc_columns)
    args = {"academic_year": academic_year, "filiere": filiere, "niveau": niveau, "semestre": _semestre_effectif({"academic_year": academic_year, "semestre": semestre, "teaching_unit": teaching_unit}), "teaching_unit": teaching_unit}
    students = _get_etudiants(academic_year, filiere, niveau, teaching_unit)
    # cint : le paramètre arrive en texte depuis l'URL (« 0 » serait vrai avec bool).
    anonymes = bool(frappe.utils.cint(anonyme))
    if anonymes:
        codes = _exiger_codes_anonymes(
            students, teaching_unit, type_dexamen, libelle=_("l'export anonyme")
        )
    else:
        codes = {}

    sessions = _sessions_avec_choix(args, session_examen, type_dexamen)
    notes = _charger_notes(students, teaching_unit, sessions)
    lignes_unifiees = _lignes_unifiees(students, notes, teaching_unit)
    credit = _credits_ue(teaching_unit, filiere, niveau)

    entetes = _en_tetes(type_dexamen, cc_columns)
    entetes = _entetes_avec_tp(entetes, type_dexamen, teaching_unit)
    lignes = [entetes]
    for s in students:
        nom = s["student"]
        identite = _identite_export(s, anonymes, codes)
        if type_dexamen == "CC":
            # Le contrôle continu (CC) est **toujours nominatif** : il ne fait pas
            # partie de l'anonymat d'examen. On ignore le drapeau 'anonyme'.
            identite_cc = [s["matricule"], s["nom"], s["prenom"]]
            harmonise = next((l for l in lignes_unifiees if l["student"] == nom), {})
            valeur_cc = harmonise.get("cc")
            # Chaque colonne CC reçoit SA note (et non la moyenne recopiée partout).
            valeurs = harmonise.get("valeurs") or {}
            lignes.append(
                identite_cc + [credit]
                + [valeurs.get("cc:" + (c.get("label") or "")) for c in cc_columns]
                + [valeur_cc]
            )
        elif type_dexamen == "Examen":
            ex = notes["Examen"].get(nom, {})
            ligne = identite + [credit]
            if _("Note de TP") in entetes:
                ligne.append(ex.get("note_tp"))
            ligne.append(ex.get("note_examen"))
            lignes.append(ligne)
        elif type_dexamen == "TP":
            tp = notes["TP"].get(nom, {})
            lignes.append(identite + [credit, tp.get("note_tp")])
        elif type_dexamen == "Rattrapage":
            rt = notes["Rattrapage"].get(nom, {})
            lignes.append(
                identite + [rt.get("note_examen"), rt.get("note_examen_rattrapage"), rt.get("note_examen_active")]
            )

    _repondre_xlsx(lignes, "notes_{0}_{1}.xlsx".format(teaching_unit.replace("/", "-"), type_dexamen.lower()))


@frappe.whitelist()
def export_evaluations(academic_year, filiere, niveau, semestre, teaching_unit, anonyme=None, session_examen=None, type_dexamen=None):
    """Exporte la saisie unifiée (CC, CCTP, EXAMTP, EXAM) au format Excel.

    ``anonyme`` (0/1) : les identités sont remplacées par les codes anonymes
    propres à la matière (AN0001…) ; les cellules Nom / Prénom sont vidées.
    **En mode anonyme, seules les colonnes d'examen (EXAM) sont exportées :**
    le CC, CCTP et EXAMTP sont des évaluations nominatives (contrôle continu)
    et ne font pas partie de l'anonymat d'examen.
    L'import relit indifféremment matricules ou codes anonymes.
    """
    _verifier_acces_enseignant(teaching_unit)
    args = {"academic_year": academic_year, "filiere": filiere, "niveau": niveau, "semestre": _semestre_effectif({"academic_year": academic_year, "semestre": semestre, "teaching_unit": teaching_unit}), "teaching_unit": teaching_unit}
    students = _get_etudiants(academic_year, filiere, niveau, teaching_unit)
    sessions = _sessions_avec_choix(args, session_examen, type_dexamen)
    notes = _charger_notes(students, teaching_unit, sessions)
    credit = _credits_ue(teaching_unit, filiere, niveau)

    # cint : le paramètre arrive en texte depuis l'URL (« 0 » serait vrai avec bool).
    anonymes = bool(frappe.utils.cint(anonyme))
    if anonymes:
        # En mode anonyme : on n'exporte que l'examen anonyme (EXAM).
        # CC, CCTP, EXAMTP sont nominatifs (contrôle continu) -> exclus.
        lignes = [["Matricule", "Nom", "Prénoms", "Crédits", "EXAM", "MOY", "GRD", "PTS"]]
        for ligne in _lignes_unifiees(students, notes, teaching_unit):
            lignes.append(
                [
                    ligne["code_anonyme"],
                    "",
                    "",
                    credit,
                    ligne.get("examen"),
                    ligne.get("note_finale"),
                    ligne.get("grade"),
                    ligne.get("point"),
                ]
            )
    else:
        # Mode nominatif : toutes les colonnes.
        lignes = [["Matricule", "Nom", "Prénoms", "Crédits", "CC", "CCTP", "EXAMTP", "EXAM", "MOY", "GRD", "PTS"]]
        for ligne in _lignes_unifiees(students, notes, teaching_unit):
            lignes.append(
                [
                    ligne["matricule"],
                    ligne["nom"],
                    ligne["prenom"],
                    credit,
                    ligne.get("cc"),
                    ligne.get("cctp"),
                    ligne.get("examtp"),
                    ligne.get("examen"),
                    ligne.get("note_finale"),
                    ligne.get("grade"),
                    ligne.get("point"),
                ]
            )

    _repondre_xlsx(lignes, "notes_{0}_evaluations.xlsx".format(teaching_unit.replace("/", "-")))


# ---------------------------------------------------------------------- #
#  Modèle Excel pré-rempli et import des notes
# ---------------------------------------------------------------------- #
def _colonnes_mode(data, mode):
    if mode == "rattrapage":
        return [{"field": "rattrapage", "label": _("Rattrapage")}]
    return (data.get("colonnes") or {}).get("cc" if mode == "cc" else "examen") or []


@frappe.whitelist()
def modele_saisie(academic_year, filiere, niveau, semestre, teaching_unit, type_dexamen=None, session_examen=None):
    """Feuille Excel de saisie de l'évaluation : étudiants de la classe, colonnes de la matière (CC1, CC2…,
    CCTP / EXAM, EXAMTP…) et notes déjà saisies. Une note vaut un nombre sur 20 ou « ABS »."""
    data = charger_data(academic_year, filiere, niveau, semestre, teaching_unit, type_dexamen, session_examen)
    mode = _mode_saisie(type_dexamen)
    colonnes = _colonnes_mode(data, mode)
    entetes = [_("Matricule"), _("Nom"), _("Prénom")]
    if mode != "cc":
        entetes.append(_("Code d'anonymat"))
    entetes += [c["label"] for c in colonnes]
    lignes = [entetes]
    for l in data["lignes"]:
        if mode == "rattrapage" and (l.get("rattrapage") or {}).get("eligible") is False:
            continue
        ligne = [l["matricule"], l["nom"], l["prenom"]]
        if mode != "cc":
            ligne.append(l["code_anonyme_rattrapage"] if mode == "rattrapage" else l["code_anonyme"])
        for c in colonnes:
            v = (l.get("rattrapage") or {}).get("valeur") if mode == "rattrapage" else (l.get("valeurs") or {}).get(c["field"])
            ligne.append(v)
        lignes.append(ligne)
    _repondre_xlsx(lignes, "saisie_{0}_{1}.xlsx".format(teaching_unit.replace("/", "-"), mode))


@frappe.whitelist(methods=["POST"])
def importer_saisie(academic_year, filiere, niveau, semestre, teaching_unit, file_url, type_dexamen=None,
                    session_examen=None):
    """Importe la feuille de saisie (modèle Excel). Les étudiants sont reconnus par leur matricule ; une case
    vide ne modifie rien ; « ABS » marque un absent. Les mêmes contrôles que la saisie à l'écran s'appliquent
    (enseignant de la matière, période, anonymat, admissibilité au rattrapage, notes validées)."""
    from frappe.utils.xlsxutils import read_xlsx_file_from_attached_file

    _verifier_acces_enseignant(teaching_unit, ecriture=True)
    data = charger_data(academic_year, filiere, niveau, semestre, teaching_unit, type_dexamen, session_examen)
    mode = _mode_saisie(type_dexamen)
    colonnes = _colonnes_mode(data, mode)
    tableau = read_xlsx_file_from_attached_file(file_url=file_url) or []
    if not tableau:
        frappe.throw(_("Le fichier est vide."))

    def norme(x):
        return re.sub(r"\s+", " ", str(x or "")).strip().lower()

    entetes = [norme(h) for h in tableau[0]]
    if norme(_("Matricule")) not in entetes and "matricule" not in entetes:
        frappe.throw(_("Colonne « Matricule » introuvable : utilisez le modèle Excel de l'écran de saisie."))
    i_mat = entetes.index("matricule") if "matricule" in entetes else entetes.index(norme(_("Matricule")))
    index = {}
    for c in colonnes:
        for cle in (norme(c["label"]), norme(c["field"]), norme(c["field"].replace("cc:", ""))):
            if cle in entetes:
                index[c["field"]] = entetes.index(cle)
                break
    if not index:
        frappe.throw(_("Aucune colonne de note reconnue. Colonnes attendues : {0}.").format(
            ", ".join(c["label"] for c in colonnes)))

    par_matricule = {norme(l["matricule"]): l for l in data["lignes"]}
    rows, ignores = [], []
    for num, ligne in enumerate(tableau[1:], start=2):
        if not ligne or all(_est_vide(x) if isinstance(x, str) or x is None else False for x in ligne):
            continue
        matricule = norme(ligne[i_mat] if i_mat < len(ligne) else "")
        l = par_matricule.get(matricule)
        if not l:
            ignores.append(_("Ligne {0} : matricule « {1} » inconnu dans cette classe.").format(num, matricule))
            continue
        valeurs = {}
        for field, i in index.items():
            v = ligne[i] if i < len(ligne) else None
            if v is None or (isinstance(v, str) and not v.strip()):
                continue
            valeurs[field] = v
        if not valeurs:
            continue
        if mode == "rattrapage":
            rt = l.get("rattrapage") or {}
            if rt.get("eligible") is False:
                ignores.append(_("Ligne {0} : {1} n'est pas concerné(e) par le rattrapage.").format(num, l["matricule"]))
                continue
            if rt.get("verrouillee"):
                ignores.append(_("Ligne {0} : note validée de {1} (demande de correction).").format(num, l["matricule"]))
                continue
            rows.append({"student": l["student"], "note_examen_rattrapage": valeurs.get("rattrapage"),
                         "code_anonyme": l.get("code_anonyme_rattrapage") or ""})
        else:
            if l.get("verrouillee"):
                ignores.append(_("Ligne {0} : note validée de {1} (demande de correction).").format(num, l["matricule"]))
                continue
            row = {"student": l["student"], "valeurs": valeurs}
            if mode != "cc":
                row["code_anonyme"] = l.get("code_anonyme") or ""
            rows.append(row)
    if not rows:
        return {"saved": 0, "ignores": ignores}
    if mode == "rattrapage":
        r = enregistrer_rattrapage(academic_year, filiere, niveau, semestre, teaching_unit, rows, session_examen)
    else:
        r = enregistrer_evaluations(academic_year, filiere, niveau, semestre, teaching_unit, rows,
                                    "CC" if mode == "cc" else "Examen", session_examen)
    return {"saved": r.get("saved", 0), "ignores": ignores}
