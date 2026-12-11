# Diagramme de déploiement — Admission et inscription

```mermaid
flowchart LR
    NAV["Navigateur"]
    SMTP["Serveur SMTP"]

    subgraph BENCH["Serveur Bench"]
        NGX["Nginx"]
        subgraph GUN["Gunicorn (Frappe)"]
            WWW["Pages publiques<br/>/candidature (Web Form)<br/>/mon-dossier<br/>/inscription-form<br/>/reinscription-etudiant<br/>/babillard, /verifier-acte"]
            DESK["Desk Udshed<br/>pages du personnel<br/>/app/mon-espace-etudiant"]
            API["API udshed<br/>api/inscription.py<br/>api/candidature.py<br/>api/concours*.py<br/>api/reregistration.py"]
            CAMP["Règles communes<br/>utils/campagne.py<br/>utils/matricule.py<br/>utils/securite.py<br/>utils/documents.py"]
            DT["DocTypes<br/>Session Inscription (campagne)<br/>Session Inscription Candidate<br/>Concours, Candidat Concours<br/>Inscription Academique<br/>Student, Academic Reregistration"]
        end
        RQ["Workers RQ + planificateur<br/>e-mails, relances, délais dépassés"]
        REDIS["Redis<br/>cache et files"]
        PDF["PDF<br/>WeasyPrint / wkhtmltopdf"]
        FS["sites/&lt;site&gt;<br/>fichiers publics et privés"]
    end

    MDB[("MariaDB")]

    NAV -->|HTTPS| NGX --> WWW & DESK
    WWW --> API
    DESK --> API
    API --> CAMP --> DT --> MDB
    API --> PDF --> FS
    API --> REDIS --> RQ
    RQ --> DT
    RQ -->|SMTP| SMTP
```

## Points d'attention

- **Planificateur actif** : les relances aux admis et la libération des places dépendent des tâches planifiées
  (`pause_scheduler` doit valoir 0 et le planificateur être activé sur le site).
- **Compte e-mail sortant** : sans lui, ni accusé de réception, ni convocation, ni matricule ne partent.
- **Après une mise à jour** : `bench --site <site> migrate`, puis `bench build --app udshed`.
