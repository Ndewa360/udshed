# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Rapport PDF du module Insight.

Le rapport reprend exactement la vue courante (mêmes filtres, même périmètre et
mêmes chiffres que l'export Excel et le tableau de bord) :

  - en-tête : logo/établissement, titre, périmètre, année, semestre, type, date ;
  - synthèse : volume, heures planifiées/effectuées/pointées, taux, retards,
    séances, annulées, évaluations, et finances en vue financière ;
  - évaluations par type (CC, examen normal, rattrapage) ;
  - détail par cours, avec colonnes CC / Exam. / Ratt. ;
  - répartition (faculté, filière ou classe selon la vue) ;
  - évolution hebdomadaire (planifié/effectué, cumuls et finances) ;
  - alertes.

Rendu : wkhtmltopdf via `frappe.utils.pdf.get_pdf`, avec repli WeasyPrint (déjà
utilisé par les autres documents de l'application). Le filigrane Udshed est
appliqué comme sur tous les PDF.
"""

import frappe
from frappe.utils import flt

_CSS = """
@page { size: A4 landscape; margin: 10mm 9mm 13mm 9mm;
        @bottom-center { content: "Insight — page " counter(page) " / " counter(pages);
                         font-size: 7.5pt; color: #6b7280; } }
* { box-sizing: border-box; }
body { font-family: "DejaVu Sans", Arial, sans-serif; font-size: 8.5pt; color: #111827; margin: 0; }
h2 { font-size: 10.5pt; margin: 12px 0 5px; padding-bottom: 3px; border-bottom: 1.5px solid #1f2937; color: #111827; }
table { border-collapse: collapse; width: 100%; }
th, td { padding: 2.5px 4px; vertical-align: top; }
thead { display: table-header-group; }
tr { page-break-inside: avoid; }
.entete { width: 100%; margin-bottom: 6px; }
.entete td { vertical-align: middle; }
.entete .logo { width: 22mm; }
.entete .logo img { max-height: 18mm; max-width: 22mm; }
.entete .ecole { font-size: 10pt; font-weight: bold; color: #1f2937; }
.entete .titre { font-size: 15pt; font-weight: bold; color: #0f766e; margin-top: 2px; }
.entete .sous { font-size: 8.5pt; color: #4b5563; margin-top: 2px; }
.meta { width: 78mm; }
.meta table td { padding: 1px 3px; font-size: 8pt; }
.meta .cle { color: #6b7280; white-space: nowrap; }
.kpi td { border-bottom: 1px solid #e5e7eb; }
.kpi .cle { color: #4b5563; }
.kpi .val { text-align: right; font-weight: bold; white-space: nowrap; }
.data th { background: #111827; color: #fff; font-size: 7.6pt; text-align: left; }
.data td { border-bottom: 1px solid #e5e7eb; font-size: 7.8pt; }
.data tr:nth-child(even) td { background: #f9fafb; }
.data .r { text-align: right; white-space: nowrap; }
.sub { color: #6b7280; font-size: 7pt; }
.pill { display: inline-block; padding: 1px 5px; border-radius: 8px; color: #fff; font-size: 7pt; white-space: nowrap; }
.alerte { margin: 3px 0; padding: 4px 6px; border-left: 3px solid #9ca3af; background: #f9fafb; font-size: 8pt; }
.alerte.danger { border-color: #dc2626; }
.alerte.warning { border-color: #d97706; }
.alerte.info { border-color: #2563eb; }
.vide { color: #6b7280; font-style: italic; }
.observations { border: 1px solid #d1d5db; border-radius: 3px; padding: 6px; min-height: 24mm;
                font-size: 8.5pt; white-space: pre-wrap; }
.observations .ligne { border-bottom: 1px dotted #9ca3af; height: 7mm; }
.signature { margin-top: 10px; font-size: 8pt; color: #374151; }
.signature td { padding-top: 8px; }
"""


def _fr(valeur, decimales=1):
	texte = f"{flt(valeur):,.{decimales}f}"
	return texte.replace(",", "\u202f").replace(".", ",")


def _heures(valeur):
	return _fr(valeur, 1) + " h"


def _pourcent(valeur):
	return "—" if valeur is None else _fr(valeur, 1) + " %"


def html_rapport(data, observations=""):
	"""HTML du rapport (pur, sans dépendance au contexte HTTP : testable)."""
	from frappe.utils import escape_html, now_datetime

	from udshed.api import school_setting
	from udshed.utils import file_utils

	def esc(valeur):
		return escape_html("" if valeur is None else str(valeur))

	def argent(valeur):
		return _fr(valeur, 0) + (" " + data["devise"] if data["devise"] else "")

	k = data["kpis"]
	fin = data["mode"] == "financier"
	statuts = {"non_planifie": ("Non planifié", "#6b7280"), "en_cours": ("En cours", "#2563eb"),
	           "termine": ("Terminé", "#16a34a"), "depassement": ("Dépassement", "#d97706"),
	           "sans_volume": ("Sans volume", "#9ca3af")}
	ecole, logo = school_setting.get_school_data()
	logo = file_utils.load_school_logo(logo)
	perimetre = " › ".join(f["libelle"] for f in data["fil_ariane"])
	titre = "Rapport Insight financier — vacations" if fin else "Rapport Insight académique — avancement des cours"

	meta = [("Périmètre", perimetre), ("Année académique", data["filtres"].get("academic_year") or ""),
	        ("Semestre", data["filtres"].get("semestre") or "Tous")]
	if data["filtres"].get("type_seance"):
		meta.append(("Type de séance", data["filtres"]["type_seance"]))
	meta.append(("Édité le", now_datetime().strftime("%d/%m/%Y à %H:%M")))

	synthese = [
		("Cours", _fr(k["cours"], 0)), ("Volume prévu", _heures(k["cible"])),
		("Heures planifiées", _heures(k["planifie"])), ("Heures effectuées (échues)", _heures(k["echu"])),
		("Heures pointées « Fait »", _heures(k["pointe"])), ("Taux de réalisation", _pourcent(k["completion"])),
		("Couverture du planning", _pourcent(k["couverture"])), ("Avancement attendu", _pourcent(k["attendu"])),
		("Cours en retard", _fr(k["en_retard"], 0)), ("Séances", _fr(k["seances"], 0)),
		("Séances annulées", _fr(k["annulees"], 0)), ("Évaluations", _fr(k["evaluations"], 0)),
	]
	if fin:
		synthese += [("Budget vacations", argent(k["budget"])), ("Montant engagé", argent(k["engage"])),
		             ("Montant réalisé", argent(k["realise"])), ("Taux réalisé", _pourcent(k["taux_realise"]))]

	lignes_synthese = []
	for i in range(0, len(synthese), 2):
		paire = synthese[i:i + 2]
		cells = "".join(f'<td class="cle">{esc(lib)}</td><td class="val">{esc(val)}</td>' for lib, val in paire)
		if len(paire) == 1:
			cells += '<td class="cle"></td><td class="val"></td>'
		lignes_synthese.append(f"<tr>{cells}</tr>")

	evaluations = [t for t in data["types"] if t["code"] in ("CC", "EXAMEN", "RATTRAPAGE")]
	lignes_eval = "".join(
		f'<tr><td>{esc(t["libelle"])}</td><td class="r">{_fr(t["valeur"], 0)}</td></tr>' for t in evaluations
	) or '<tr><td colspan="2" class="vide">Aucune évaluation planifiée.</td></tr>'

	lignes_cours = []
	for c in data["cours"]:
		types = c.get("types") or {}
		libelle, couleur = statuts.get(c["statut"], (c["statut"], "#6b7280"))
		enseignants = ", ".join(c["enseignants"]) or ("sans enseignant (stage)" if c.get("stage") else "aucun enseignant")
		drapeaux = []
		if c["en_retard"]:
			drapeaux.append('<span class="pill" style="background:#dc2626">en retard</span>')
		if c["tronc_commun"]:
			drapeaux.append('<span class="pill" style="background:#2563eb">tronc commun</span>')
		if c["lie"]:
			drapeaux.append('<span class="pill" style="background:#7c3aed">lié</span>')
		if c["stage"]:
			drapeaux.append('<span class="pill" style="background:#9d174d">stage</span>')
		finance = (f'<td class="r">{argent(c["budget"])}</td><td class="r">{argent(c["engage"])}</td>'
		           f'<td class="r">{argent(c["realise"])}</td>') if fin else ""
		lignes_cours.append(
			f"<tr><td>{esc(c['code'])}</td>"
			f"<td><strong>{esc(c['intitule'])}</strong> <span class='sub'>— {esc(c['semestre'])}</span>"
			f"<div class='sub'>{esc(', '.join(c['classes']))} · {esc(enseignants)}</div></td>"
			f'<td class="r">{_heures(c["cible"])}</td><td class="r">{_heures(c["planifie"])}</td>'
			f'<td class="r">{_heures(c["echu"])}<div class="sub">pointé {_heures(c["pointe"])}</div></td>'
			f'<td class="r">{_pourcent(c["completion"])}</td>'
			f'<td><span class="pill" style="background:{couleur}">{esc(libelle)}</span> {" ".join(drapeaux)}</td>'
			f'<td class="r">{types.get("CC", 0)}</td><td class="r">{types.get("EXAMEN", 0)}</td>'
			f'<td class="r">{types.get("RATTRAPAGE", 0)}</td>{finance}</tr>'
		)
	colspan_cours = 13 if fin else 10
	lignes_cours = "".join(lignes_cours) or f'<tr><td colspan="{colspan_cours}" class="vide">Aucun cours sur ce périmètre.</td></tr>'

	lignes_repartition = []
	for ligne in data["lignes"]:
		finance = (f'<td class="r">{argent(ligne["budget"])}</td><td class="r">{argent(ligne["engage"])}</td>'
		           f'<td class="r">{argent(ligne["realise"])}</td>') if fin else ""
		lignes_repartition.append(
			f'<tr><td>{esc(ligne["libelle"])}</td><td class="r">{ligne["cours"]}</td>'
			f'<td class="r">{_heures(ligne["cible"])}</td><td class="r">{_heures(ligne["planifie"])}</td>'
			f'<td class="r">{_heures(ligne["echu"])}</td><td class="r">{_pourcent(ligne["completion"])}</td>'
			f'<td class="r">{ligne["en_retard"]}</td>{finance}</tr>'
		)
	colspan_repartition = 10 if fin else 7
	lignes_repartition = "".join(lignes_repartition) or f'<tr><td colspan="{colspan_repartition}" class="vide">Aucune répartition.</td></tr>'

	lignes_evolution = []
	for point in data["evolution"]:
		finance = (f'<td class="r">{argent(point["engage_cumule"])}</td>'
		           f'<td class="r">{argent(point["realise_cumule"])}</td>') if fin else ""
		lignes_evolution.append(
			f'<tr><td>{esc(point["semaine"])}</td><td class="r">{_heures(point["planifie"])}</td>'
			f'<td class="r">{_heures(point["echu"])}</td><td class="r">{_heures(point["planifie_cumule"])}</td>'
			f'<td class="r">{_heures(point["echu_cumule"])}</td>{finance}</tr>'
		)
	colspan_evolution = 7 if fin else 5
	lignes_evolution = "".join(lignes_evolution) or f'<tr><td colspan="{colspan_evolution}" class="vide">Aucune séance datée.</td></tr>'

	lignes_alertes = "".join(
		f'<div class="alerte {esc(a["niveau"])}">{esc(a["message"])}</div>' for a in data["alertes"]
	) or '<div class="vide">Aucune alerte.</div>'

	observations = (observations or "").strip()
	if observations:
		bloc_observations = f'<div class="observations">{esc(observations)}</div>'
	else:
		bloc_observations = '<div class="observations">' + '<div class="ligne"></div>' * 4 + "</div>"

	logo_html = f'<img src="{logo}" alt="">' if logo else ""
	entete_finance = ("<th style='text-align:right'>Budget</th><th style='text-align:right'>Engagé</th>"
	                  "<th style='text-align:right'>Réalisé</th>") if fin else ""
	entete_finance_evo = ("<th style='text-align:right'>Engagé cumulé</th>"
	                      "<th style='text-align:right'>Réalisé cumulé</th>") if fin else ""

	return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><style>{_CSS}</style></head>
<body>
<table class="entete"><tr>
  <td class="logo">{logo_html}</td>
  <td><div class="ecole">{esc(ecole) or esc(perimetre)}</div>
      <div class="titre">{esc(titre)}</div>
      <div class="sous">{esc(perimetre)}</div></td>
  <td class="meta"><table>{"".join(f'<tr><td class="cle">{esc(c)}</td><td>{esc(v)}</td></tr>' for c, v in meta)}</table></td>
</tr></table>

<h2>Synthèse</h2>
<table class="kpi">{"".join(lignes_synthese)}</table>

<h2>Évaluations par type</h2>
<table style="max-width:70mm"><thead><tr><th>Type</th><th style="text-align:right">Nombre</th></tr></thead>
<tbody>{lignes_eval}</tbody></table>

<h2>Détail par cours</h2>
<table class="data"><thead><tr>
  <th>Code</th><th>Cours</th><th style="text-align:right">Prévu</th><th style="text-align:right">Planifié</th>
  <th style="text-align:right">Effectué</th><th style="text-align:right">Réal.</th><th>Statut</th>
  <th style="text-align:right">CC</th><th style="text-align:right">Exam.</th><th style="text-align:right">Ratt.</th>
  {entete_finance}
</tr></thead><tbody>{lignes_cours}</tbody></table>

<h2>Répartition</h2>
<table class="data"><thead><tr>
  <th>Périmètre</th><th style="text-align:right">Cours</th><th style="text-align:right">Prévu</th>
  <th style="text-align:right">Planifié</th><th style="text-align:right">Effectué</th>
  <th style="text-align:right">Réal.</th><th style="text-align:right">En retard</th>
  {entete_finance}
</tr></thead><tbody>{lignes_repartition}</tbody></table>

<h2>Évolution hebdomadaire</h2>
<table class="data"><thead><tr>
  <th>Semaine du</th><th style="text-align:right">Planifié</th><th style="text-align:right">Effectué</th>
  <th style="text-align:right">Planifié cumulé</th><th style="text-align:right">Effectué cumulé</th>
  {entete_finance_evo}
</tr></thead><tbody>{lignes_evolution}</tbody></table>

<h2>Alertes</h2>
{lignes_alertes}

<h2>Observations</h2>
{bloc_observations}
<table class="signature"><tr>
  <td>Visa / Signature : ______________________________</td>
  <td style="text-align:right">Date : ____ / ____ / ____________</td>
</tr></table>
</body></html>"""


def pdf_rapport(data, observations=""):
	"""Octets PDF du rapport ; wkhtmltopdf puis WeasyPrint en repli."""
	from frappe.utils.pdf import get_pdf

	from udshed.utils.licence import avec_filigrane

	html = avec_filigrane(html_rapport(data, observations))
	options = {"orientation": "Landscape", "page-size": "A4",
	           "margin-top": "10mm", "margin-bottom": "13mm", "margin-left": "9mm", "margin-right": "9mm"}
	try:
		return get_pdf(html, options)
	except Exception:
		frappe.logger().info("insight: repli WeasyPrint pour le rapport PDF")
		from weasyprint import HTML

		return HTML(string=html, base_url=frappe.utils.get_url()).write_pdf()
