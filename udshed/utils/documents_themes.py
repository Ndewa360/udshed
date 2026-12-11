# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Styles par défaut des documents de liste (champ « Style du document (CSS) » des modèles), repris
du design des gabarits HTML d'origine (public/print_templates, www/planning_pdf.html).

Classes disponibles : table.donnees (th, td), td.nom (texte aligné à gauche), td.echec, tr.section,
tr.gras, tr.admis / tr.attente / tr.non (concours), .badge.valide / .echec / .attente, .legend .box,
et pour le planning : td.time, td.cell, .empty, .event.cm / .td / .tp / .cc / .exam / .tpe, .event-kind,
.event-title, .event-meta, .event-progress, .progress-fill.done / .over.
"""

BASE = """
table.donnees td.nom { text-align: left; }
"""

PV = BASE + """
table.donnees th, table.donnees td { border: 1px solid #999; text-align: center; padding: 3px 2px; }
table.donnees thead th { background: #dbe9f5; color: #1a3fa0; font-weight: bold; }
table.donnees td.nom { text-align: left; padding-left: 5px; }
table.donnees td.echec { background: #fdecea; color: #b3261e; font-weight: bold; }
table.donnees tr.section td { background: #dbe9f5; color: #1a3fa0; }
"""

# Styles d'origine des trois PV (public/print_templates, api/saisie_notes : PV de matière). Chaque tableau a sa
# classe (réglable dans l'éditeur) : pv-stats (statistiques), pv-eval (évaluations / matières), pv-notes, pv-ue,
# pv-recap. td.echec = UE ou matière non validée.
PV_CENTRE = """
table.pv-stats td.n, table.pv-eval td.n, table.pv-notes td.n, table.pv-ue td.n, table.pv-recap td.n { text-align: center; }
"""

PV_MATIERE = BASE + PV_CENTRE + """
.bloc, .flux { font-family: "Times New Roman", Times, serif; }
table.pv-stats th, table.pv-stats td { border: 1px solid #555; text-align: center; height: 5.5mm; font-size: 8.5pt; padding: 0; }
table.pv-stats th { background: #eef1f3; color: #174a8b; font-weight: bold; }
table.pv-stats td { color: #174a8b; font-weight: bold; }
table.pv-eval th, table.pv-eval td { border: 1px solid #444; text-align: center; height: 5mm; font-size: 7.5pt; padding: 0 1px; }
table.pv-eval th { background: #eef1f3; color: #174a8b; font-weight: bold; }
table.pv-eval td { color: #174a8b; }
table.pv-notes th, table.pv-notes td { border: 1px solid #222; text-align: center; vertical-align: middle; padding: 0.5mm 1mm; }
table.pv-notes th { height: 7mm; color: #15519b; font-weight: bold; background: #fff; }
table.pv-notes td { height: 7mm; }
table.pv-notes td.nom { text-align: left; padding-left: 2mm; white-space: nowrap; overflow: hidden; }
table.pv-notes td.echec { color: #b3261e; font-weight: bold; }
"""

PV_UE = BASE + PV_CENTRE + """
table.pv-stats th, table.pv-stats td { border: 1px solid #999; text-align: center; padding: 1mm 0.5mm; font-size: 9pt; }
table.pv-stats th { background: #dbe9f5; color: #1a3fa0; font-weight: bold; }
table.pv-eval th, table.pv-eval td { border: 1px solid #999; text-align: center; padding: 0.6mm 0.5mm; font-size: 8pt; }
table.pv-eval th { background: #dbe9f5; color: #1a3fa0; font-weight: bold; }
table.pv-eval td.nom { text-align: left; padding-left: 1.5mm; }
table.pv-ue th, table.pv-ue td { border: 1px solid #999; text-align: center; padding: 1mm 0.5mm; font-size: 9pt; }
table.pv-ue thead th { background: #dbe9f5; color: #1a3fa0; font-weight: bold; font-size: 8.5pt; }
table.pv-ue thead th.ue-note, table.pv-ue tr.entete-2 th { background: #cfe0f2; }
table.pv-ue td { height: 6mm; }
table.pv-ue td.nom { text-align: left; padding-left: 1.5mm; }
table.pv-ue td.echec { background: #fdecea; color: #b3261e; font-weight: bold; }
table.pv-ue td.rattrapage { color: #7b1fa2; }
"""

PV_RECAP = BASE + PV_CENTRE + """
table.pv-recap { font-family: Arial, Helvetica, sans-serif; }
table.pv-recap th, table.pv-recap td { border: 0.3mm solid #777; padding: 0; text-align: center; vertical-align: middle; }
table.pv-recap thead th { background: #3d9db7; color: #fff; font-weight: bold; }
table.pv-recap tr.entete-1 th { height: 28mm; font-size: 9pt; }
table.pv-recap tr.entete-2 th { height: 7.5mm; font-size: 8pt; }
table.pv-recap .vt-box { height: 26mm; }
table.pv-recap th.groupe .vt { font-family: "Times New Roman", serif; font-size: 8pt; }
table.pv-recap tbody td { font-size: 9pt; height: 6.5mm; background: #fff; }
table.pv-recap tbody tr:nth-child(even) td { background: #f4f4f4; }
table.pv-recap td.nom { text-align: left; padding-left: 2mm; white-space: nowrap; overflow: hidden; }
table.pv-recap td.gras { font-weight: bold; }
table.pv-recap td.pct { font-size: 8pt; }
table.pv-recap td.echec { background: #d62852 !important; color: #fff !important; font-weight: bold; }
"""

RESULTATS = BASE + """
table.donnees thead th { background: #1a5276; color: #fff; text-transform: uppercase; font-size: 0.9em;
	border: 1px solid #1a5276; }
table.donnees td { border: 1px solid #d5dbdb; vertical-align: middle; }
table.donnees td.nom { font-weight: 600; }
.badge { display: inline-block; border-radius: 8px; padding: 1px 6px; font-size: 0.85em; font-weight: 700;
	text-transform: uppercase; }
.badge.valide { background: #e8f8f0; color: #1e8449; border: 1px solid #a9dfbf; }
.badge.echec { background: #fdedec; color: #c0392b; border: 1px solid #f5b7b1; }
.badge.attente { background: #f4f6f7; color: #7f8c8d; border: 1px solid #d5dbdb; }
"""

CONCOURS = BASE + """
table.donnees th, table.donnees td { border: 1px solid #b8c4d0; padding: 3px 4px; }
table.donnees thead th { background: #e8eef5; text-transform: uppercase; font-size: 0.9em; }
table.donnees tr.section td { background: #003B6F; color: #fff; }
table.donnees tr.admis td { background: #eaf7ee; }
table.donnees tr.attente td { background: #fff8e6; }
table.donnees tr.non td { color: #7a7a7a; }
table.donnees td.sans-objet { background: repeating-linear-gradient(45deg, #fff, #fff 3px, #ddd 3px, #ddd 5px); }
"""

FICHES = BASE + """
table.donnees th, table.donnees td { border: 1px solid #9aa5b1; padding: 3px 5px; }
table.donnees thead th { background: #eef2f8; color: #1f3c88; }
table.donnees tbody tr:nth-child(even) td { background: #f8fafc; }
"""

SCOLARITE = BASE + """
table.donnees td { border: 1px solid #d0d5dd; }
table.donnees thead th { background: #eef2f8; color: #1f3c88; }
table.donnees tr.section td { background: #1f3c88; color: #fff; }
"""

# Planning hebdomadaire : design d'origine (www/planning_pdf.html), couleurs par type de cours.
PLANNING = """
table.donnees { table-layout: fixed; }
table.donnees th, table.donnees td { border: 1px solid #94a3b8; padding: 3px; vertical-align: top; white-space: normal; }
table.donnees th { background: rgba(232, 238, 248, 0.94); color: #142650; font-weight: 700; text-align: center; }
table.donnees th.time, table.donnees td.time { width: 24mm; }
table.donnees td.time { background: rgba(248, 250, 252, 0.94); text-align: center; font-weight: 700; color: #0f172a; }
table.donnees td.time div:first-child { margin: 4px 0; }
table.donnees td.time div + div { font-weight: 400; font-size: 0.9em; }
table.donnees td.cell { background: rgba(255, 255, 255, 0.9); }
table.donnees td.empty-cell { background-color: #f8fafc;
	background-image: repeating-linear-gradient(135deg, #e2e8f0 0, #e2e8f0 1.5px, transparent 1.5px, transparent 7px); }
table.donnees td.tpe-cell { background-color: #f0fdfa;
	background-image: repeating-linear-gradient(135deg, #99f6e4 0, #99f6e4 1.5px, transparent 1.5px, transparent 7px); }
.empty { display: table; margin: 8px auto 0; padding: 1px 6px; color: #475569; font-size: 0.9em; text-align: center;
	background: rgba(255, 255, 255, 0.92); border-radius: 3px; }
.apres { text-align: right; padding-right: 12mm; padding-bottom: 18mm; font-weight: 700; }
.event { border: 1px solid #cbd5e1; border-left: 5px solid #334155; background: rgba(255, 255, 255, 0.92);
	color: #111827; padding: 4px 6px; margin-bottom: 3px; border-radius: 3px; page-break-inside: avoid; }
.event.cm { border-left-color: #1d4ed8; }
.event.td { border-left-color: #6d28d9; }
.event.tp { border-left-color: #15803d; }
.event.cc { border-left-color: #c2410c; }
.event.exam { border-left-color: #b91c1c; }
.event.tpe { border-left-color: #0f766e; border-left-style: dashed; }
.event.stage { border-left-color: #be185d; }
.event.evenement { border-left-color: #a16207; background: #fefce8; }
.event-head { margin-bottom: 2px; }
.event-kind { display: inline-block; background: #334155; color: #fff; font-size: 0.85em; font-weight: 700;
	padding: 1px 5px; border-radius: 3px; }
.event.cm .event-kind { background: #1d4ed8; }
.event.td .event-kind { background: #6d28d9; }
.event.tp .event-kind { background: #15803d; }
.event.cc .event-kind { background: #c2410c; }
.event.exam .event-kind { background: #b91c1c; }
.event.tpe .event-kind { background: #0f766e; }
.event.stage .event-kind { background: #be185d; }
.event.evenement .event-kind { background: #a16207; }
.event-mode { margin-left: 5px; color: #334155; font-size: 0.85em; font-weight: 700; }
.event-title { margin: 2px 0 1px; color: #0f172a; font-weight: 700; }
.event-meta { color: #1f2937; font-size: 0.9em; }
.type_cours { font-weight: 400; }
.event-progress { margin-top: 3px; padding-top: 3px; border-top: 1px solid #cbd5e1; }
.progress-track { height: 4px; background: #e2e8f0; border: 1px solid #cbd5e1; border-radius: 3px; }
.progress-fill { height: 4px; background: #334155; border-radius: 3px; }
.progress-fill.done { background: #15803d; }
.progress-fill.over { background: #b91c1c; }
.progress-label { margin-top: 2px; color: #111827; font-size: 0.85em; font-weight: 700; }
.progress-label.over { color: #b91c1c; }
.progress-badge { float: right; padding: 0 5px; border: 1px solid #94a3b8; border-radius: 3px; background: #fff; }
.progress-badge.done { border-color: #15803d; color: #166534; }
.progress-badge.over { border-color: #b91c1c; color: #b91c1c; }
.legend { display: flex; width: 100%; margin: 0 0 5px; }
.legend .box { flex: 1 1 0; height: 17px; line-height: 15px; padding: 0 7px; margin: 0 3px; border: 1px solid #94a3b8;
	border-left-width: 5px; background: rgba(255, 255, 255, 0.94); color: #111827; font-size: 9pt; font-weight: 700;
	text-align: center; box-sizing: border-box; }
.legend .box.cm { border-left-color: #1d4ed8; }
.legend .box.tp { border-left-color: #15803d; }
.legend .box.td { border-left-color: #6d28d9; }
.legend .box.cc { border-left-color: #c2410c; }
.legend .box.exam { border-left-color: #b91c1c; }
.legend .box.tpe { border-left-color: #0f766e; }
.legend .box.stage { border-left-color: #be185d; }
.legend .box.evenement { border-left-color: #a16207; }
"""

PAR_TYPE = {
	"Procès-verbal de matière": PV_MATIERE, "Procès-verbal d'UE": PV_UE, "Procès-verbal récapitulatif": PV_RECAP,
	"Résultats académiques": RESULTATS, "Résultat individuel": RESULTATS,
	"Fiche de report": FICHES, "Feuille de saisie des notes": FICHES, "Notes de contrôle continu": FICHES,
	"Fiche d'anonymat": FICHES,
	"PV de classement du concours": CONCOURS, "PV de délibération du concours": CONCOURS,
	"Liste d'émargement du concours": CONCOURS,
	"Fiche de candidature": SCOLARITE, "Fiche de réinscription": SCOLARITE, "Fiche d'inscription": SCOLARITE,
	"Reçu de paiement": BASE, "Planning hebdomadaire": PLANNING,
	"Cahier de texte": FICHES, "Feuille de présence (cours)": FICHES, "Feuille de présence (CC)": FICHES,
	"Répartition des groupes de surveillance": PV, "État des surveillances": PV, "Ticket de paiement": BASE,
	"Décision de moratoire": SCOLARITE, "PV du conseil de discipline": SCOLARITE, "Dossier disciplinaire": SCOLARITE,
}


def css(type_acte):
	return PAR_TYPE.get(type_acte, BASE).strip() + "\n"
