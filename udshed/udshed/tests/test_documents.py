# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Documents de liste (PV, résultats, fiches, concours, scolarité, reçus, planning) dessinés avec
l'éditeur de modèles, et validation des notes (saisie incomplète)."""

import io
import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.api.saisie_notes import TYPE_NORMALE, apercu_validation, valider_notes
from udshed.udshed._fixture_factory import (
	make_academic_year,
	make_calendar_planing,
	make_course,
	make_faculty,
	make_field_of_study,
	make_level,
	make_session_examen,
	make_session_examen_note,
	make_student,
	make_teacher,
	make_teaching_unit,
)
from udshed.utils import actes as moteur
from udshed.utils import documents


def pages(contenu):
	from pypdf import PdfReader

	return len(PdfReader(io.BytesIO(contenu)).pages)


class TestDocumentsListe(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		moteur.creer_modeles_defaut()

	def tearDown(self):
		frappe.db.rollback()

	def test_un_modele_par_defaut_par_type(self):
		for type_acte, d in documents.TYPES.items():
			nom = moteur.modele_par_defaut(type_acte)
			self.assertTrue(nom, type_acte)
			self.assertEqual(frappe.db.get_value("Modele Acte", nom, "sujet"), d["sujet"], type_acte)

	def test_chaque_type_se_rend_sur_les_donnees_d_exemple(self):
		for type_acte in documents.TYPES:
			with self.subTest(type_acte=type_acte):
				contenu = documents.pdf(type_acte, documents.exemple(type_acte))
				self.assertTrue(contenu and contenu.startswith(b"%PDF"))

	def test_pv_long_sur_plusieurs_pages_avec_signatures_apres_le_tableau(self):
		ctx = documents.exemple("Procès-verbal récapitulatif")
		ues = [{"code": f"UE{i}", "credits": 6, "name": f"u{i}"} for i in range(8)]
		etudiants = [frappe._dict(matricule=f"M{i:04d}", nom=f"Nom {i}", prenom="P", resultats={}, total_credits=30,
								  credits_obtenus=24, cycle_tci=30, cycle_tcc=24, cycle_pct=80, mps=2.5, mpc=None,
								  mention_short="AB") for i in range(150)]
		ctx["tableaux"]["etudiants"] = documents.pv_recap_tableau(ues, etudiants)
		modele = documents.modele_actif("Procès-verbal récapitulatif")
		html = moteur.html(modele, None, None, signer=True, params={"contexte": ctx})
		self.assertLess(html.index("M0149"), html.index("Le Chef d"))  # signatures après la dernière ligne
		self.assertGreater(pages(documents.pdf("Procès-verbal récapitulatif", ctx)), 1)

	def test_colonnes_reglees_dans_l_editeur(self):
		table = {"colonnes": [{"cle": "num", "titre": "N°"}, {"cle": "nom", "titre": "Nom"}, {"cle": "m:1", "titre": "MAT1"},
							  {"cle": "note", "titre": "Note"}, {"cle": "grade", "titre": "Grade"}]}
		el = {"colonnes": [{"cle": "nom", "titre": "Étudiant"}, {"cle": "num", "titre": "N°"},
						   {"cle": "note", "titre": "Note", "masquer": 1}, {"cle": "grade", "titre": "Grade"}]}
		cols = documents.colonnes_effectives(table, el)
		self.assertEqual([c["cle"] for c in cols], ["nom", "m:1", "num", "grade"])  # colonne calculée gardée après « Nom »
		self.assertEqual(cols[0]["titre"], "Étudiant")

	def test_modele_modifie_dans_l_editeur_est_utilise(self):
		modele = documents.modele_actif("Reçu de paiement")
		layout = json.loads(modele.layout)
		layout["elements"].append({"type": "texte", "x": 10, "y": 120, "w": 100, "h": 8, "contenu": "Merci {{ etudiant.nom_complet }}"})
		frappe.db.set_value("Modele Acte", modele.name, "layout", json.dumps(layout))
		html = moteur.html(frappe.get_doc("Modele Acte", modele.name), None, None, params={"contexte": documents.exemple("Reçu de paiement")})
		self.assertIn("Merci MBARGA Claire", html)

	def test_documents_de_liste_absents_de_l_espace_etudiant(self):
		visibles = frappe.get_all("Modele Acte", filters={"actif": 1, "sujet": ["in", [moteur.SUJET_ETUDIANT, ""]]}, pluck="type_acte")
		self.assertFalse(set(visibles) & set(documents.TYPES))

	def test_type_impose_la_famille(self):
		doc = frappe.get_doc({"doctype": "Modele Acte", "titre": "PV test famille", "type_acte": "Procès-verbal d'UE",
							  "sujet": "Étudiant", "format": "A4 paysage", "mode_signature": "Manuscrite", "libre_service": 1})
		doc.insert(ignore_permissions=True)
		self.assertEqual((doc.sujet, doc.libre_service), ("Examens et résultats", 0))

	def test_filigrane_et_mention_udshed_sur_tous_les_modeles(self):
		from udshed.utils import licence

		for type_acte in ("Planning hebdomadaire", "Reçu de paiement"):  # plusieurs pages / une page
			html = moteur.html(documents.modele_actif(type_acte), None, None, params={"contexte": documents.exemple(type_acte)})
			self.assertIn("filigrane-udshed", html, type_acte)
			self.assertIn("contact@ndewa-360.com", html, type_acte)
		# Un style de modèle ne peut pas cacher le filigrane : celui d'Udshed vient après, au-dessus du contenu.
		modele = documents.modele_actif("Planning hebdomadaire")
		modele.css = (modele.css or "") + "\n.filigrane-udshed { display: none; } td { background: #000; }"
		html = moteur.html(modele, None, None, params={"contexte": documents.exemple("Planning hebdomadaire")})
		self.assertGreater(html.rindex("display: block !important"), html.index(".filigrane-udshed { display: none; }"))
		self.assertIn("z-index: 1000 !important", html)
		with patch.object(licence, "filigrane_retire", return_value=True):
			html = moteur.html(documents.modele_actif("Reçu de paiement"), None, None, params={"contexte": documents.exemple("Reçu de paiement")})
			self.assertNotIn("<img class='filigrane-udshed'", html)

	def test_filigrane_sur_les_documents_hors_modele_et_word(self):
		"""Rendus d'origine, formats d'impression Frappe, fiches générées en HTML et documents Word : logo Udshed."""
		from docx import Document

		from udshed.api.transcript import pdf_body_html
		from udshed.utils import documents_word, licence

		html = "<html><body><table><tr><td>x</td></tr></table></body></html>"
		marque = licence.avec_filigrane(html)
		self.assertIn("<img class='filigrane-udshed'", marque)
		self.assertIn("contact@ndewa-360.com", marque)
		self.assertEqual(licence.avec_filigrane(marque), marque)  # jamais deux fois

		class Gabarit:
			def render(self, *a, **k):
				return "<html><body>Fiche</body></html>"

		self.assertIn("filigrane-udshed", pdf_body_html(Gabarit(), {}, print_format=None))

		modele = documents.modele_actif("Reçu de paiement")
		contenu = documents_word.docx(modele, None, params={"contexte": documents.exemple("Reçu de paiement")})
		doc = Document(io.BytesIO(contenu))
		self.assertIn("filigrane-udshed", doc.sections[0].header._element.xml)
		self.assertIn("Udshed", "".join(p.text for p in doc.sections[0].footer.paragraphs))
		relu = Document(io.BytesIO(licence.filigrane_docx(contenu)))  # déjà marqué : pas de second filigrane
		self.assertEqual(relu.sections[0].header._element.xml.count('name="filigrane-udshed"'), 1)
		with patch.object(licence, "filigrane_retire", return_value=True):
			self.assertEqual(licence.avec_filigrane(html), html)

	def test_planning_cartes_par_type_et_cases_vides(self):
		html = moteur.html(documents.modele_actif("Planning hebdomadaire"), None, None,
						   params={"contexte": documents.exemple("Planning hebdomadaire")})
		self.assertIn("Pas de cours", html)
		for classe in ("cm", "tp", "td", "tpe"):
			self.assertIn(f"event {classe}", html, classe)
		self.assertIn(".event.tpe", html)  # style d'origine appliqué
		self.assertIn("empty-cell", html)  # cases sans cours hachurées
		self.assertIn("tpe-cell", html)  # cases TPE hachurées de leur couleur

	def test_pied_de_page_juste_sous_le_contenu_sur_la_derniere_page(self):
		"""Planning d'une page : plus de grand blanc entre le tableau et la mention de bas de page (au plus ~10 px)."""
		from pypdf import PdfReader
		from weasyprint import HTML

		ctx = documents.exemple("Planning hebdomadaire")
		html = moteur.html(documents.modele_actif("Planning hebdomadaire"), None, None, params={"contexte": ctx})
		self.assertIn(moteur.MARQUE_PIED_FLUX, html)
		rendu = HTML(string=html.replace(moteur.JETON_PAGES, "1")).render()
		px = 96 / 25.4

		def boites(b):
			yield b
			for c in getattr(b, "children", None) or []:
				yield from boites(c)

		par_classe = {}
		for b in boites(rendu.pages[-1]._page_box):
			el = getattr(b, "element", None)
			cls = el.get("class") if el is not None else None
			if cls in ("flux", "pied-flux") and cls not in par_classe:
				par_classe[cls] = b
		ecart = par_classe["pied-flux"].position_y - (par_classe["flux"].position_y + par_classe["flux"].margin_height())
		self.assertLessEqual(ecart, 10.5)
		self.assertLess(par_classe["pied-flux"].position_y / px, 180)  # pas collé au bas de la feuille (210 mm)

		texte = PdfReader(io.BytesIO(documents.pdf("Planning hebdomadaire", ctx))).pages[-1].extract_text()
		self.assertIn("page 1 / 1", texte)
		self.assertEqual(texte.count("— page "), 1)  # pied de marge masqué sur la dernière page : pas de doublon

	def test_ligne_du_coordonnateur_reste_sous_le_tableau_s_il_reste_de_la_place(self):
		"""Tableau fini vers 174 mm (A4 paysage) : la ligne « Coordonnateur du niveau » et le pied tiennent sur la même
		page ; plus de seconde page avec cette seule ligne (ancienne marge basse de 18 mm)."""
		import copy

		from pypdf import PdfReader

		from udshed.patches.planning_texte_apres_compact import ANCIENNE, NOUVELLE

		modele = documents.modele_actif("Planning hebdomadaire")
		modele.css = (modele.css or "").replace(ANCIENNE, NOUVELLE)
		self.assertNotIn("padding-bottom: 18mm", modele.css)
		ctx = documents.exemple("Planning hebdomadaire")
		ctx["planning"]["coordonnateur"] = "Dr Exemple"
		lignes = ctx["tableaux"]["planning"]["lignes"]
		modeles_lignes = list(lignes)
		while len(lignes) < 5:
			lignes.append(copy.deepcopy(modeles_lignes[len(lignes) % len(modeles_lignes)]))
		pdf = PdfReader(io.BytesIO(moteur.pdf_depuis_html(moteur.html(modele, None, None, params={"contexte": ctx}))))
		self.assertEqual(len(pdf.pages), 1)
		self.assertIn("Coordonnateur du niveau : Dr Exemple", pdf.pages[0].extract_text())

	def test_avancement_sans_barre_avec_depassement_et_seance_de_fin(self):
		depasse = documents.cellule_html({"cartes": [documents.carte_seance({
			"type": "TP", "css": "tp", "subject": "Réseaux", "progress_label": "26/24 h", "progress_pct": 100,
			"progress_state": "depassement", "progress_extra_label": "2"})]})
		self.assertNotIn("progress-track", depasse)
		self.assertIn("seance-avancement over", depasse)
		self.assertIn("<b>26</b><span class='av-sep'>/</span>24<span class='av-unite'>h</span>", depasse)
		self.assertIn("Dépassement +2h", depasse)
		fin = documents.cellule_html({"cartes": [documents.carte_seance({
			"type": "CM", "css": "cm", "subject": "Algo", "progress_label": "24/24 h", "progress_is_last": 1})]})
		self.assertIn("seance-avancement done", fin)
		self.assertIn("Séance de fin", fin)
		sans_total = documents.avancement_html({"libelle": "6 h/—"})
		self.assertIn("<b>6</b>", sans_total)

	def test_carte_bati_et_salle_sur_leur_ligne_seulement_si_renseignes(self):
		carte = documents.carte_seance({"type": "CM", "css": "cm", "subject": "Algo", "batiment": "Bloc A", "salle": "",
										"teachers": ["Dr X"]})
		self.assertEqual(carte["details"], ["Bâtiment : Bloc A", "Dr X"])
		html = documents.cellule_html({"cartes": [carte]})
		self.assertNotIn("Salle", html)
		self.assertIn("<div class='event-meta'>Bâtiment : Bloc A</div>", html)
		self.assertEqual(documents.carte_seance({"css": "tpe", "subject": "Projet"})["details"], [])


class TestValidationNotes(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls._sans_limite = patch("frappe.core.doctype.user.user.throttle_user_creation")
		cls._sans_limite.start()

	@classmethod
	def tearDownClass(cls):
		cls._sans_limite.stop()
		super().tearDownClass()

	def tearDown(self):
		frappe.db.rollback()

	def test_saisie_incomplete_bloque_la_validation_sauf_confirmation(self):
		annee = make_academic_year("2026", "2027")
		cal = make_calendar_planing()
		fos = make_field_of_study(make_faculty(), cal, make_teacher())
		niveau = make_level(fos)
		tu = make_teaching_unit(make_course(), annee, fos, niveau)
		session = make_session_examen(annee, cal, filiere=fos, niveau=niveau, type_dexamen=TYPE_NORMALE)
		# Note complète (CC + examen) : seule la note sans examen est « manquante ».
		present = make_session_examen_note(session, make_student(fos, niveau), tu, note_cc=10, note_examen=12,
										   statut="Saisi")
		frappe.db.set_value("Session Examen Note", present.name, "examen_saisi", 1)
		absent = make_session_examen_note(session, make_student(fos, niveau), tu, statut="Saisi")
		frappe.db.set_value("Session Examen Note", absent.name, "examen_saisi", 0)
		with patch("udshed.api.saisie_notes._verifier_droit_session"), \
				patch("udshed.api.saisie_notes._verifier_programmation_sessions"):
			apercu = apercu_validation(session.name)
			self.assertEqual((apercu["a_valider"], apercu["manquantes"][0]["manquantes"]), (2, 1))
			with self.assertRaises(frappe.ValidationError):
				valider_notes(session.name)
			self.assertEqual(valider_notes(session.name, forcer=1)["validated"], 2)

	def test_emails_de_publication_mis_en_file_sans_worker(self):
		from udshed.api import note_notification

		with patch.object(note_notification, "_traiter_etudiant") as traiter, \
				patch("frappe.get_doc", return_value=frappe._dict(name="S")), \
				patch("frappe.get_all", return_value=[frappe._dict(student="E1", teaching_unit="T1")]):
			note_notification.notifier_publication_matiere("S", differe=True)
		self.assertTrue(traiter.call_args.kwargs.get("differe"))
