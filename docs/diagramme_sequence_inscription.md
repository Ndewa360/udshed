# Diagramme de séquence — Admission et inscription

Parcours d'un candidat, du dépôt de son dossier à son espace étudiant. La **campagne d'admission**
(DocType « Session Inscription ») fixe l'année de rentrée, la période de dépôt, les centres d'examen et la
date limite d'inscription des admis.

Pages publiques : `/candidature/new` (dépôt), `/mon-dossier` (suivi et inscription). Les anciennes adresses
(`/depot-candidature`, `/suivi-candidature`, `/inscription`…) y redirigent (`hooks.website_redirects`).

## 1. Dépôt de la candidature

```mermaid
sequenceDiagram
    autonumber
    actor Candidat
    participant Form as Web Form<br/>(/candidature/new)
    participant Camp as utils/campagne.py
    participant Ctrl as Session Inscription Candidate<br/>(contrôleur)
    participant DB as MariaDB
    participant Mail as Serveur SMTP
    actor Coordonnateur

    Candidat->>Form: Ouvre le formulaire
    Form->>Camp: infos_publiques()
    Camp-->>Form: établissement, campagne, centres, état (ouverte / à venir / close)
    Candidat->>Form: Remplit et envoie son dossier
    Form->>Ctrl: Enregistrement du dossier
    Ctrl->>Camp: exiger_depot_ouvert()
    Ctrl->>DB: INSERT (CAND-AAAA-#####, « En attente »)
    Ctrl->>Mail: Accusé de réception + numéro de dossier
    Mail-->>Candidat: E-mail
    Ctrl->>Mail: Notification
    Mail-->>Coordonnateur: Nouvelle candidature
```

## 2. Examen du dossier et décision

```mermaid
sequenceDiagram
    autonumber
    actor Scolarite as Scolarité
    participant Desk as Page « Consultation<br/>des candidatures »
    participant Ctrl as Session Inscription Candidate
    participant Conc as api/concours*.py
    participant Mail as Serveur SMTP
    actor Candidat

    Scolarite->>Desk: Examine le dossier et ses pièces
    alt Admission sur dossier
        Scolarite->>Ctrl: Accepte, refuse ou place en liste d'attente
    else Admission par concours
        Scolarite->>Ctrl: « Autorisé à concourir »
        Ctrl->>Conc: inscrire_candidat() : numéro de table, code d'anonymat
        Conc->>Mail: Convocation
        Note over Conc: Notes, classement, délibération du jury
        Conc->>Ctrl: Publication des résultats (admis, liste d'attente, non admis)
    end
    Ctrl->>Mail: Décision et délai pour confirmer
    Mail-->>Candidat: E-mail
```

## 3. Confirmation de la place et inscription

« Accepté » est une offre de place : le matricule et le compte ne sont créés qu'à la finalisation.

```mermaid
sequenceDiagram
    autonumber
    actor Candidat
    participant Suivi as /mon-dossier
    participant Form as /inscription-form
    participant API as api/inscription.py
    participant Fin as api/concours_finalisation.py
    participant DB as MariaDB
    participant Mail as Serveur SMTP

    Candidat->>Suivi: Numéro de dossier + nom
    Suivi->>Fin: consulter_admission()
    Fin-->>Suivi: État du dossier + jeton signé
    alt Le candidat renonce
        Suivi->>Fin: renoncer_admission()
        Fin->>DB: « Désisté » (place reproposée à la liste d'attente)
    else Le candidat confirme
        Candidat->>Form: Complète ses informations, vérifie sa grille
        Form->>API: enregistrer_inscription(jeton)
        API->>API: Campagne ouverte aux inscriptions, délai individuel non dépassé
        API->>DB: Matricule (format des Réglages Udshed)
        API->>DB: Inscription Academique, Student, inscription aux UE
        API->>DB: Compte Frappe (identifiant = matricule, rôle Student)
        API->>DB: Candidature « Inscrit »
        API->>Mail: Matricule, fiche d'inscription, lien d'activation
        Mail-->>Candidat: E-mail
        Candidat->>Candidat: Se connecte sur /login → /app/mon-espace-etudiant
    end
```

Sans réponse à l'échéance, la tâche quotidienne relance le candidat, puis passe son dossier à « Désisté ».

## États d'une candidature

```mermaid
stateDiagram-v2
    state "En attente" as Attente
    state "Dossier en cours d'examen" as Examen
    state "Autorisé à concourir" as Autorise
    state "Liste d'attente" as Liste
    state "Accepté" as Accepte
    state "Refusé" as Refuse
    state "Désisté" as Desiste

    [*] --> Attente: Dépôt
    Attente --> Examen
    Examen --> Autorise: Filière à concours
    Examen --> Accepte: Admission sur dossier
    Examen --> Liste: Plus de place
    Examen --> Refuse
    Autorise --> Accepte: Admis
    Autorise --> Liste: Liste d'attente
    Autorise --> Refuse: Non admis
    Liste --> Accepte: Place libérée
    Accepte --> Inscrit: Inscription finalisée
    Accepte --> Desiste: Renoncement ou délai dépassé
    Liste --> Desiste: Renoncement
    Inscrit --> [*]
    Refuse --> [*]
    Desiste --> [*]
```
