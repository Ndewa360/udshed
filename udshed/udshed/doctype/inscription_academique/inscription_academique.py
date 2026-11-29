# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, nowdate

# Une fois le dossier étudiant créé (matricule attribué), ces champs ne changent plus ici : un changement
# de filière ou de niveau passe par la réinscription, qui garde l'historique et les UE cohérents.
CHAMPS_FIGES = ("filiere", "classe", "annee_academique")


class InscriptionAcademique(Document):
    def validate(self):
        if not self.dossier_origine:
            self._valider_hors_candidature()
        self._type_admission()
        self._update_candidate_status()

    def _type_admission(self):
        """Entrée directe à un niveau supérieur : type d'admission déduit s'il est vide, niveaux reconnus
        contrôlés (proposés au doyen à la création du dossier étudiant)."""
        from udshed.utils import acquis_anterieurs as acquis

        if not (self.filiere and self.classe):
            return
        if not self.type_admission:
            self.type_admission = acquis.type_par_defaut(self.filiere, self.classe, reprise=bool(self.flags.import_annuel))
        if self.type_admission == acquis.PREMIERE_ANNEE:
            self.niveaux_reconnus = ""
            return
        _trouves, inconnus = acquis.analyser_niveaux(self.niveaux_reconnus, self.filiere)
        if inconnus:
            frappe.throw(_("Niveaux reconnus inconnus pour la filière {0} : {1}.").format(self.filiere, ", ".join(inconnus)))

    def _valider_hors_candidature(self):
        """Inscription saisie par un responsable (arrivée en cours d'année,
        import) : les données nécessaires au dossier étudiant sont exigées."""
        manquants = [
            self.meta.get_label(champ)
            for champ in ("email", "date_naissance", "lieu_naissance", "telephone")
            if not self.get(champ)
        ]
        if manquants:
            frappe.throw(_("Champs obligatoires manquants : {0}").format(", ".join(manquants)))

        if len((self.nom_prenom or "").split()) < 2:
            frappe.throw(_("Renseignez le nom ET le prénom de l'étudiant (« NOM Prénom »)."))

        if getdate(self.date_naissance) >= getdate(nowdate()):
            frappe.throw(_("La date de naissance doit être dans le passé."))

        self.email = (self.email or "").strip().lower()

        from udshed.api.inscription import _resolve_niveau_grid

        if not _resolve_niveau_grid(self.filiere, self.classe):
            niveaux = frappe.get_all(
                "Field of study Level", filters={"parent": self.filiere}, pluck="level"
            )
            frappe.throw(
                _("Niveau « {0} » inconnu pour la filière {1}. Niveaux possibles : {2}").format(
                    self.classe, self.filiere, ", ".join(n for n in niveaux if n) or "—"
                )
            )
        self._refuser_doublon()
        self._refuser_etudiant_connu()
        self._figer_apres_matricule()

    def _refuser_etudiant_connu(self):
        """L'inscription est l'entrée d'un NOUVEL étudiant. Un étudiant déjà inscrit une année précédente
        se réinscrit (Liste des inscriptions › Réinscrire) : refusé dès l'enregistrement."""
        if not self.is_new() or self.matricule:
            return
        from udshed.api.inscription_import_export import _matricule_de, _trouver_student

        from urllib.parse import quote

        mots = (self.nom_prenom or "").split()
        student = _trouver_student(self.email, mots[0], " ".join(mots[1:]), self.date_naissance)
        if not student:
            return
        matricule = _matricule_de(student)
        deja_inscrit = frappe.db.exists("Academic Reregistration", {"student": student}) or frappe.db.exists(
            "Inscription Academique", {"matricule": matricule})
        if deja_inscrit:
            lien = "/app/liste-des-inscriptions?student={0}".format(quote(student))
            frappe.throw(_("{0} est déjà étudiant (matricule {1}). Pour {2}, il se réinscrit : "
                           "<a href='{3}'>le réinscrire depuis la Liste des inscriptions</a>.").format(
                frappe.utils.escape_html(self.nom_prenom), matricule, self.annee_academique, lien),
                title=_("Étudiant déjà enregistré"))

    def _refuser_doublon(self):
        """Un même étudiant (e-mail, ou nom + prénoms + date de naissance) n'a qu'une inscription par année."""
        from udshed.api.inscription_import_export import _cle_identite, _inscription_meme_annee

        identite = _cle_identite(self.nom_prenom, self.date_naissance)
        doublon = _inscription_meme_annee(self.email, identite, self.annee_academique)
        if doublon and doublon.name != self.name:
            frappe.throw(_("Cet étudiant a déjà une inscription pour {0} : {1}{2}.").format(
                self.annee_academique, doublon.name, f" (matricule {doublon.matricule})" if doublon.matricule else ""),
                title=_("Inscription en double"))

    def _figer_apres_matricule(self):
        if self.is_new() or not self.matricule or not frappe.db.exists("Student", {"matricule": self.matricule}):
            return
        avant = self.get_doc_before_save()
        changes = [self.meta.get_label(c) for c in CHAMPS_FIGES if avant and avant.get(c) != self.get(c)]
        if changes:
            frappe.throw(_("Le dossier étudiant est créé (matricule {0}) : {1} ne se modifie plus ici. "
                           "Un changement de filière ou de niveau passe par la réinscription.").format(
                self.matricule, ", ".join(changes)))

    def _update_candidate_status(self):
        if self.dossier_origine:
            frappe.db.set_value(
                "Session Inscription Candidate",
                self.dossier_origine,
                "candidature_status",
                "Inscrit",
                update_modified=False,
            )
