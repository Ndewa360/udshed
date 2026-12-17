# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Licence d'udshed : marque « Udshed » sur les documents imprimés.

Tous les documents générés à partir d'un modèle portent :
  - le logo d'Udshed en filigrane ;
  - en bas de page, la mention « Document généré par Udshed — contact@ndewa-360.com ».

Ces marques ne se retirent qu'avec une licence valide qui le prévoit (« sans_filigrane », voir
udshed/licence). Elles ne se règlent pas depuis les modèles.
"""

import frappe

MENTION = "Document généré par Udshed — contact@ndewa-360.com"
LOGO_UDSHED = ("udshed", "public", "images", "logo1.png")


def filigrane_retire():
	"""Vrai seulement avec une licence valide qui retire la marque (hors lecture seule)."""
	try:
		from udshed.licence import filigrane_retire as par_licence

		return par_licence()
	except Exception:
		return False


def logo_udshed():
	"""Logo d'Udshed (data-URI), embarqué dans le PDF."""
	import base64

	chemin = frappe.get_app_path(*LOGO_UDSHED)
	try:
		with open(chemin, "rb") as f:
			return "data:image/png;base64," + base64.b64encode(f.read()).decode()
	except OSError:
		return ""


def marques_html():
	"""Filigrane (répété sur chaque page) ; chaîne vide si une licence l'a retiré."""
	if filigrane_retire():
		return ""
	logo = logo_udshed()
	return f"<img class='filigrane-udshed' src='{logo}' alt=''>" if logo else ""


def css(une_page=False):
	"""Style des marques, placé APRÈS le style du modèle : le filigrane est dessiné au-dessus du contenu, en
	transparence, pour qu'aucun fond (cellules colorées, hachures, cadres) ni aucun style ajouté dans un modèle
	ne le cache (!important)."""
	position, largeur = ("absolute", "45%") if une_page else ("fixed", "110mm")
	return f"""
.filigrane-udshed {{ display: block !important; visibility: visible !important; position: {position} !important;
	left: 50% !important; top: 50% !important; width: {largeur} !important; height: auto !important;
	transform: translate(-50%, -50%) !important; opacity: 0.08 !important; z-index: 1000 !important;
	pointer-events: none; }}
.mention-udshed {{ display: block !important; visibility: visible !important; position: absolute; left: 0; right: 0;
	bottom: 2mm; text-align: center; font-size: 6.5pt !important; color: #667085 !important; opacity: 1 !important;
	z-index: 1000 !important; font-family: "DejaVu Sans", Arial, sans-serif; }}
"""


CSS = css()


# ---------------------------------------------------------------------- #
#  Tout autre document (rendus de secours, formats d'impression, fiches…)
# ---------------------------------------------------------------------- #
CSS_INJECTE = """
.filigrane-udshed { display: block !important; visibility: visible !important; position: fixed !important;
	left: 50% !important; top: 50% !important; width: 110mm !important; max-width: 70% !important; height: auto !important;
	-webkit-transform: translate(-50%, -50%) !important; transform: translate(-50%, -50%) !important;
	opacity: 0.08 !important; z-index: 1000 !important; pointer-events: none; }
.mention-udshed-fixe { display: block !important; visibility: visible !important; position: fixed !important; left: 0;
	right: 0; bottom: 1.5mm; text-align: center; font-size: 6.5pt !important; color: #667085 !important;
	z-index: 1000 !important; font-family: "DejaVu Sans", Arial, sans-serif; pointer-events: none; }
@media screen { .mention-udshed-fixe { position: static !important; margin-top: 4mm; } }
"""


def avec_filigrane(html):
	"""Ajoute le filigrane Udshed (et la mention en pied de page) à un document HTML quelconque avant sa conversion
	en PDF ou son impression ; sans effet s'il les porte déjà, ou si une clé d'activation les a retirés."""
	if not html or filigrane_retire() or "filigrane-udshed" in html:
		return html
	logo = logo_udshed()
	if not logo:
		return html
	marques = (f"<style>{CSS_INJECTE}</style><img class='filigrane-udshed' src='{logo}' alt=''>"
			   f"<div class='mention-udshed-fixe'>{frappe.utils.escape_html(MENTION)}</div>")
	bas = html.lower().rfind("</body>")
	return html[:bas] + marques + html[bas:] if bas >= 0 else html + marques


def filigrane_docx(contenu):
	"""Document Word (octets) avec le logo Udshed en filigrane (image derrière le texte, centrée sur la page,
	très transparente) et la mention en pied de page, dans chaque section. Sans effet s'il les porte déjà."""
	import base64
	import io

	if not contenu or filigrane_retire():
		return contenu
	logo = logo_udshed()
	if not logo:
		return contenu
	from docx import Document
	from docx.enum.text import WD_ALIGN_PARAGRAPH
	from docx.oxml import parse_xml
	from docx.oxml.ns import nsdecls, qn
	from docx.shared import Mm, Pt, RGBColor

	doc = Document(io.BytesIO(contenu))
	image = base64.b64decode(logo.split(",", 1)[1])
	for i, section in enumerate(doc.sections):
		if i and section.header.is_linked_to_previous:
			continue
		entete = section.header
		if "filigrane-udshed" in entete._element.xml:
			continue
		paragraphe = entete.paragraphs[0] if entete.paragraphs else entete.add_paragraph()
		run = paragraphe.add_run()
		run.add_picture(io.BytesIO(image), width=Mm(110))
		inline = run._r.find(".//" + qn("wp:inline"))
		docpr = inline.find(qn("wp:docPr"))
		docpr.set("name", "filigrane-udshed")
		ancre = parse_xml(
			f'<wp:anchor {nsdecls("wp")} distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="0" '
			'behindDoc="1" locked="1" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>'
			'<wp:positionH relativeFrom="page"><wp:align>center</wp:align></wp:positionH>'
			'<wp:positionV relativeFrom="page"><wp:align>center</wp:align></wp:positionV></wp:anchor>')
		ancre.append(inline.find(qn("wp:extent")))
		ancre.append(parse_xml(f'<wp:effectExtent {nsdecls("wp")} l="0" t="0" r="0" b="0"/>'))
		ancre.append(parse_xml(f'<wp:wrapNone {nsdecls("wp")}/>'))
		ancre.append(docpr)
		ancre.append(parse_xml(f'<wp:cNvGraphicFramePr {nsdecls("wp")}/>'))
		graphique = inline.find(qn("a:graphic"))
		ancre.append(graphique)
		blip = graphique.find(".//" + qn("a:blip"))
		if blip is not None:
			blip.append(parse_xml(f'<a:alphaModFix {nsdecls("a")} amt="9000"/>'))  # 9 % d'opacité
		inline.getparent().replace(inline, ancre)
		# Mention en pied de page.
		pied = section.footer
		if MENTION not in "".join(p.text for p in pied.paragraphs):
			p = pied.add_paragraph()
			p.alignment = WD_ALIGN_PARAGRAPH.CENTER
			r = p.add_run(MENTION)
			r.font.size, r.font.color.rgb = Pt(6.5), RGBColor(0x66, 0x70, 0x85)
	out = io.BytesIO()
	doc.save(out)
	return out.getvalue()
