# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Événements et planning : l'espace occupé (classes, salles, horaires, plusieurs jours) est bloqué,
affiché partout, et ne remplace des cours déjà programmés qu'après confirmation.

Semaine de référence : lundi 2 novembre 2026. Créneaux : matin 08-12, soir 13-16.
  classe A1 et A2 (même filière, faculté F), classe B1 (autre filière, autre faculté)
"""

import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.udshed.tests.outils_modules import exige_module

from udshed.api import (
	evenements_gestion,
	planning_calendar,
	planning_calendar_email,
	planning_calendar_pdf,
	planning_duplication,
	reference,
)
from udshed.api.building import get_available_rooms
from udshed.udshed._fixture_factory import (
	make_academic_year,
	make_calendar_planing,
	make_course,
	make_faculty,
	make_field_of_study,
	make_level,
	make_teacher,
	make_teaching_unit,
	make_user_with_role,
)
from udshed.udshed.doctype.evenement.evenement import SeancesAConfirmer
from udshed.utils.planning_conflits import conflits

LUNDI, MARDI, MERCREDI = "2026-11-02", "2026-11-03", "2026-11-04"


class TestEvenementsPlanning(IntegrationTestCase):
	def setUp(self):
		patcher = patch("frappe.core.doctype.user.user.throttle_user_creation")
		patcher.start()
		self.addCleanup(patcher.stop)
		self.annee = make_academic_year("2026", "2027")
		self.cal = make_calendar_planing()
		self.matin = self.cal.append("heure_planification", {
			"libelle": "Matin", "heure_de_debut": "08:00:00", "heure_de_fin": "12:00:00"})
		self.soir = self.cal.append("heure_planification", {
			"libelle": "Soir", "heure_de_debut": "13:00:00", "heure_de_fin": "16:00:00"})
		self.cal.save(ignore_permissions=True)
		self.matin, self.soir = self.matin.name, self.soir.name
		self.fac_a, self.fac_b = make_faculty(), make_faculty()
		self.prof = make_teacher()
		self.fil_a = make_field_of_study(self.fac_a, self.cal, make_teacher())
		self.a1, self.a2 = make_level(self.fil_a, "Licence 1", 1), make_level(self.fil_a, "Licence 2", 2)
		self.fil_b = make_field_of_study(self.fac_b, self.cal, make_teacher())
		self.b1 = make_level(self.fil_b)
		self.cours_a1 = self.cours(self.fil_a, self.a1, self.prof)
		self.cours_a2 = self.cours(self.fil_a, self.a2)
		self.cours_b1 = self.cours(self.fil_b, self.b1)
		code = frappe.generate_hash(length=6)
		self.bat = frappe.get_doc({"doctype": "Building", "batiment": f"Bat {code}", "code": code, "salle": [
			{"code": f"{code}-1", "etage": "1er Etage", "type_de_salle": "Amphithéâtre"},
			{"code": f"{code}-2", "etage": "1er Etage", "type_de_salle": "Salle de cours"}]}).insert(ignore_permissions=True)
		self.s1, self.s2 = (r.name for r in self.bat.salle)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()  # un événement « tout l'établissement » ne doit pas bloquer le test suivant

	# ------------------------------------------------------------------ outils
	def cours(self, filiere, niveau, prof=None):
		tu = make_teaching_unit(make_course(), self.annee, filiere, niveau)
		tu.append("table_enseignant", {"enseignant": (prof or make_teacher()).name, "type_de_cours": "Cours Magistral (CM)"})
		tu.save(ignore_permissions=True)
		return tu

	def seance(self, cours, jour=LUNDI, period=None, salle=None, **kw):
		return frappe.get_doc({
			"doctype": "Planning Item", "cours": cours.name, "type": "Cours Magistral (CM)", "date": jour,
			"period": period or self.matin, "academic_year": self.annee.name, "mode": "En présentiel",
			"batiment": self.bat.name if salle else None, "salle": salle, **kw}).insert(ignore_permissions=True)

	def evenement(self, *classes, inserer=True, **kw):
		"""classes : (faculté, filière, niveau) ; aucune = tout l'établissement."""
		doc = frappe.get_doc({
			"doctype": "Evenement", "academic_year": self.annee.name, "type_evenement": "Conférence", "titre": "Conf IA",
			"date_debut": LUNDI, "journee_entiere": 1, "occupe_planning": 1,
			"portee": "Classes choisies" if classes else "Tout l'établissement",
			"publics": [{"faculte": f and f.name, "filiere": fi and fi.name, "niveau": n and n.name} for f, fi, n in classes],
			**kw})
		return doc.insert() if inserer else doc

	def types(self, cours, jour=LUNDI, period=None, **kw):
		return {c["type"] for c in conflits(cours.name, jour, period or self.matin, **kw)}

	# ------------------------------------------------------------------ occupation : classes
	@exige_module("planning")
	def test_bloque_seulement_la_classe_visee(self):
		self.evenement((None, self.fil_a, self.a1))
		self.assertIn("evenement", self.types(self.cours_a1))
		self.assertFalse(self.types(self.cours_a2))
		self.assertFalse(self.types(self.cours_b1))
		with self.assertRaisesRegex(frappe.ValidationError, "Conf IA"):
			self.seance(self.cours_a1)
		self.seance(self.cours_a2)

	@exige_module("planning")
	def test_filiere_faculte_et_etablissement(self):
		ev = self.evenement((None, self.fil_a, None))
		self.assertTrue(self.types(self.cours_a1) and self.types(self.cours_a2))
		self.assertFalse(self.types(self.cours_b1))
		ev.delete()
		ev = self.evenement((self.fac_b, None, None))
		self.assertTrue(self.types(self.cours_b1))
		self.assertFalse(self.types(self.cours_a1))
		ev.delete()
		self.evenement()
		for c in (self.cours_a1, self.cours_a2, self.cours_b1):
			self.assertIn("evenement", self.types(c))

	@exige_module("planning")
	def test_plage_horaire_et_plusieurs_jours(self):
		self.evenement((None, self.fil_a, self.a1), journee_entiere=0, heure_debut="09:00:00", heure_fin="11:00:00",
					   date_fin=MARDI)
		self.assertIn("evenement", self.types(self.cours_a1, LUNDI, self.matin))
		self.assertIn("evenement", self.types(self.cours_a1, MARDI, self.matin))
		self.assertFalse(self.types(self.cours_a1, LUNDI, self.soir))
		self.assertFalse(self.types(self.cours_a1, MERCREDI, self.matin))

	def test_horaires_contigus_ne_bloquent_pas(self):
		self.evenement((None, self.fil_a, self.a1), journee_entiere=0, heure_debut="12:00:00", heure_fin="13:00:00")
		self.assertFalse(self.types(self.cours_a1, LUNDI, self.matin) | self.types(self.cours_a1, LUNDI, self.soir))

	def test_participation_libre_ne_bloque_pas_les_cours(self):
		self.evenement(occupe_planning=0)
		self.assertFalse(self.types(self.cours_a1))

	def test_annuler_libere_l_espace(self):
		ev = self.evenement((None, self.fil_a, self.a1))
		evenements_gestion.basculer_annulation(ev.name)
		self.assertFalse(self.types(self.cours_a1))

	# ------------------------------------------------------------------ occupation : salles
	@exige_module("planning")
	def test_salle_reservee_et_batiment_entier(self):
		ev = self.evenement(portee="Salles seulement", salles=[{"batiment": self.bat.name, "salle": self.s1}])
		self.assertFalse(self.types(self.cours_a1))  # la classe reste libre
		self.assertIn("salle", self.types(self.cours_a1, salle=self.s1))
		self.assertFalse(self.types(self.cours_a1, salle=self.s2))
		dispo = {r["value"]: r for b in get_available_rooms(LUNDI, self.matin, self.bat.name)["buildings"] for r in b["rooms"]}
		self.assertFalse(dispo[self.s1]["available"])
		self.assertEqual(dispo[self.s1]["occupant"], "Conf IA")
		self.assertTrue(dispo[self.s2]["available"])
		ev.set("salles", [{"batiment": self.bat.name}])
		ev.save()
		self.assertIn("salle", self.types(self.cours_a1, salle=self.s2))

	def test_deux_evenements_dans_la_meme_salle(self):
		salles = [{"batiment": self.bat.name, "salle": self.s1}]
		self.evenement(portee="Salles seulement", salles=salles, journee_entiere=0, heure_debut="08:00", heure_fin="10:00")
		with self.assertRaisesRegex(frappe.ValidationError, "déjà réservée"):
			self.evenement(portee="Salles seulement", salles=salles, journee_entiere=0, heure_debut="09:00", heure_fin="11:00")
		self.evenement(portee="Salles seulement", salles=salles, journee_entiere=0, heure_debut="10:00", heure_fin="11:00")

	# ------------------------------------------------------------------ confirmation
	def test_sans_confirmation_rien_n_est_enregistre_ni_supprime(self):
		s = self.seance(self.cours_a1)
		avant = frappe.db.count("Evenement")
		with self.assertRaises(SeancesAConfirmer):
			self.evenement((None, self.fil_a, self.a1))
		self.assertEqual(frappe.db.count("Evenement"), avant)
		self.assertTrue(frappe.db.exists("Planning Item", s.name))

	def test_recapitulatif_puis_suppression_confirmee(self):
		touchee, autre_classe = self.seance(self.cours_a1), self.seance(self.cours_b1)
		autre_creneau = self.seance(self.cours_a1, period=self.soir)
		doc = self.evenement((None, self.fil_a, self.a1), inserer=False, journee_entiere=0, heure_debut="08:00:00",
							 heure_fin="10:00:00")
		r = evenements_gestion.impact(json.dumps(doc.as_dict(), default=str))
		self.assertEqual([x["name"] for x in r["a_supprimer"]], [str(touchee.name)])
		ligne = r["a_supprimer"][0]
		self.assertEqual(ligne["classes"], [f"{self.fil_a.name} Licence 1"])
		self.assertEqual(ligne["horaire"], "08:00 – 12:00")
		self.assertEqual(ligne["jour"], "Lundi 02/11/2026")
		self.assertEqual(r["nb_classes"], 1)

		doc.seances_confirmees = json.dumps([x["name"] for x in r["a_supprimer"]])
		doc.insert()
		self.assertFalse(frappe.db.exists("Planning Item", touchee.name))
		self.assertTrue(frappe.db.exists("Planning Item", autre_classe.name))
		self.assertTrue(frappe.db.exists("Planning Item", autre_creneau.name))
		self.assertFalse(frappe.db.get_value("Evenement", doc.name, "seances_confirmees"))

	def test_chaque_enregistrement_redemande(self):
		ev = self.evenement((None, self.fil_a, self.a1))
		ev.save()  # rien de nouveau : aucune question
		mardi = self.seance(self.cours_a1, MARDI)
		ev.date_fin = MARDI
		with self.assertRaises(SeancesAConfirmer):
			ev.save()
		ev.reload()
		ev.date_fin, ev.seances_confirmees = MARDI, json.dumps([str(mardi.name)])
		ev.save()
		self.assertFalse(frappe.db.exists("Planning Item", mardi.name))

	def test_seance_ajoutee_apres_la_confirmation(self):
		vue = self.seance(self.cours_a1)
		self.seance(self.cours_a2)  # programmée entre l'affichage du récapitulatif et l'enregistrement
		with self.assertRaises(SeancesAConfirmer):
			self.evenement((None, self.fil_a, None), seances_confirmees=json.dumps([str(vue.name)]))
		self.assertTrue(frappe.db.exists("Planning Item", vue.name))

	def test_reactivation_redemande(self):
		ev = self.evenement((None, self.fil_a, self.a1), statut="Annulé")
		s = self.seance(self.cours_a1)
		with self.assertRaises(SeancesAConfirmer):
			evenements_gestion.basculer_annulation(ev.name)
		noms = [x["name"] for x in evenements_gestion.impact(ev.name)["a_supprimer"]]
		evenements_gestion.basculer_annulation(ev.name, json.dumps(noms))
		self.assertFalse(frappe.db.exists("Planning Item", s.name))

	def test_seance_effectuee_conservee_et_annulee_ignoree(self):
		faite = self.seance(self.cours_a1)
		frappe.db.set_value("Planning Item", faite.name, "status", "Fait")
		annulee = self.seance(self.cours_a2)
		frappe.db.set_value("Planning Item", annulee.name, "status", "Annulée")
		doc = self.evenement((None, self.fil_a, None), inserer=False)
		r = evenements_gestion.impact(json.dumps(doc.as_dict(), default=str))
		self.assertEqual((r["a_supprimer"], [x["name"] for x in r["conservees"]]), ([], [str(faite.name)]))
		doc.insert()
		self.assertTrue(frappe.db.exists("Planning Item", faite.name))

	def test_cours_d_une_autre_classe_dans_la_salle_demandee(self):
		s = self.seance(self.cours_b1, salle=self.s1)
		doc = self.evenement((None, self.fil_a, self.a1), inserer=False, salles=[{"batiment": self.bat.name, "salle": self.s1}])
		r = evenements_gestion.impact(json.dumps(doc.as_dict(), default=str))
		self.assertEqual([(x["name"], x["motif"]) for x in r["a_supprimer"]], [(str(s.name), "salle")])

	def test_surveillance_prevue_est_annulee(self):
		examen = self.seance(self.cours_a1, type="Examen de session normal")
		surv = frappe.get_doc({
			"doctype": "Surveillance Examen", "type_epreuve": "Examen", "intitule": "Examen A1", "planning_item": examen.name,
			"date": LUNDI, "heure_debut": "08:00:00", "heure_fin": "12:00:00", "faculte": self.fac_a.name,
			"academic_year": self.annee.name, "statut": "Planifiée"})
		surv.flags.ignore_validate = surv.flags.ignore_mandatory = True
		surv.insert(ignore_permissions=True)
		self.evenement((None, self.fil_a, self.a1), seances_confirmees=json.dumps([str(examen.name)]))
		self.assertFalse(frappe.db.exists("Planning Item", examen.name))
		self.assertEqual(frappe.db.get_value("Surveillance Examen", surv.name, "statut"), "Annulée")

	# ------------------------------------------------------------------ affichage
	def semaine(self, filiere, niveau):
		return planning_calendar.evenements_semaine(self.annee.name, LUNDI, filiere.name, niveau.name)

	def test_evenements_de_la_semaine(self):
		ev = self.evenement((None, self.fil_a, self.a1), date_fin=MARDI, salles=[{"batiment": self.bat.name, "salle": self.s1}])
		[e] = self.semaine(self.fil_a, self.a1)
		self.assertEqual((e["name"], e["jours"], e["bloque"], e["horaire"]), (ev.name, [LUNDI, MARDI], True, "Journée entière"))
		self.assertIn(self.s1, e["lieu"])
		self.assertEqual(self.semaine(self.fil_b, self.b1), [])
		[p] = planning_calendar.evenements_semaine(self.annee.name, LUNDI, teacher=self.prof.name)
		self.assertFalse(p["bloque"])  # l'enseignant reste disponible pour ses autres classes

	def _pdf(self, secours=False):
		filtres = {"academic_year": self.annee.name, "week_start": LUNDI, "filiere": self.fil_a.name,
				   "niveau": self.a1.name, "faculty": self.fac_a.name}
		with patch("udshed.utils.documents.pdf", return_value=None) as modele, \
				patch("udshed.api.planning_calendar_pdf._pdf", side_effect=lambda html: html):
			html = planning_calendar_pdf.generate_planning_pdf(filtres)[0]
		return modele.call_args[0][1], html

	def test_pdf_affiche_l_evenement(self):
		self.evenement((None, self.fil_a, self.a1), journee_entiere=0, heure_debut="08:00:00", heure_fin="10:00:00", lieu="Amphi 500")
		ctx, html = self._pdf()
		matin, soir = ctx["tableaux"]["planning"]["lignes"][:2]
		carte = matin["Lundi"]["cartes"][0]
		self.assertEqual((carte["classe"], carte["etiquette"], carte["titre"]), ("evenement", "Conférence", "Conf IA"))
		self.assertEqual(carte["details"][:2], ["08:00 – 10:00", "Amphi 500"])
		self.assertNotIn("Lundi", soir)
		self.assertEqual(html.count('class="event evenement'), 1)
		self.assertIn("Amphi 500", html)

	def test_pdf_reel_avec_modele(self):
		self.evenement((None, self.fil_a, self.a1))
		pdf = planning_calendar_pdf.generate_planning_pdf({
			"academic_year": self.annee.name, "week_start": LUNDI, "filiere": self.fil_a.name, "niveau": self.a1.name,
			"faculty": self.fac_a.name})[0]
		self.assertTrue(pdf.startswith(b"%PDF"))

	def test_evenement_hors_des_creneaux_mentionne_sur_le_pdf(self):
		self.evenement((None, self.fil_a, self.a1), journee_entiere=0, heure_debut="18:00:00", heure_fin="20:00:00")
		ctx, html = self._pdf()
		self.assertIn("Conf IA", ctx["planning"]["infos"])
		self.assertIn("18:00 – 20:00", html)

	def test_email_mentionne_l_evenement_sans_le_compter(self):
		self.evenement((None, self.fil_a, self.a1))
		self.seance(self.cours_a1, MARDI)
		filtres = {"academic_year": self.annee.name, "week_start": LUNDI, "filiere": self.fil_a.name, "niveau": self.a1.name}
		items = planning_calendar.semaine_planning(self.annee.name, LUNDI, filiere=self.fil_a.name, niveau=self.a1.name)
		ctx = planning_calendar_email.contexte_email(
			{"label": "X", "email": "x@example.com", "filters": filtres}, planning_calendar_email._etablissement(), items,
			frappe.utils.getdate(LUNDI), frappe.utils.getdate("2026-11-07"))
		self.assertEqual(ctx["nb_seances"], 1)
		self.assertEqual([s["cours"] for s in ctx["jours"][0]["seances"]], ["Conf IA"])

	@exige_module("planning")
	def test_duplication_respecte_l_evenement(self):
		self.seance(self.cours_a1, LUNDI)
		self.evenement((None, self.fil_a, self.a1), date_debut="2026-11-09", titre="Forum")
		d = planning_duplication.previsualiser_duplication(
			academic_year=self.annee.name, filiere=self.fil_a.name, niveau=self.a1.name, semaine_source=LUNDI,
			semaine_cible="2026-11-09")
		self.assertEqual(d["seances"][0]["action"], "conflit")
		self.assertIn("Forum", d["seances"][0]["motif"])
		self.assertEqual(d["recapitulatif"][0]["jours"][0], {"etat": "evenement", "texte": "Forum"})

	def test_type_choisi_conserve_sur_le_pdf_et_l_email(self):
		for type_ev in ("Conférence", "Sortie scolaire", "Jour férié", "Autre"):
			ev = self.evenement((None, self.fil_a, self.a1), type_evenement=type_ev)
			ctx, html = self._pdf()
			tableau = ctx["tableaux"]["planning"]
			self.assertEqual(tableau["lignes"][0]["Lundi"]["cartes"][0]["etiquette"], type_ev)
			self.assertEqual(next(l["libelle"] for l in tableau["legende"] if l["classe"] == "evenement"), type_ev)
			self.assertIn(f'<span class="event-kind">{type_ev}</span>', html)
			self.assertNotIn("Événement", html)
			[e] = self.semaine(self.fil_a, self.a1)
			self.assertEqual(planning_calendar_email._lignes_evenements([e])[0]["type"], type_ev)
			ev.delete()

	# ------------------------------------------------------------------ intervenants
	def intervenants(self):
		return [{"enseignant": self.prof.name}, {"nom": "Mme Ewane", "fonction": "Orange"}]

	def test_intervenants_affiches_comme_les_enseignants(self):
		self.evenement((None, self.fil_a, self.a1), lieu="Amphi 500", intervenants=self.intervenants())
		noms = [planning_calendar._format_teacher(self.prof.name, {}), "Mme Ewane (Orange)"]
		[e] = self.semaine(self.fil_a, self.a1)
		self.assertEqual((e["intervenants"], e["titre_intervenants"]), (noms, "Conférenciers"))
		ctx, html = self._pdf()
		carte = ctx["tableaux"]["planning"]["lignes"][0]["Lundi"]["cartes"][0]
		self.assertEqual(carte["details"], ["Journée entière", "Amphi 500", " · ".join(noms)])
		self.assertIn(" · ".join(noms), html)
		self.assertIn(noms[1], planning_calendar_email._lignes_evenements([e])[0]["lieu"])

	@exige_module("planning")
	def test_enseignant_intervenant_est_occupe(self):
		cours_b = self.cours(self.fil_b, self.b1, self.prof)  # autre classe, non concernée par l'événement
		self.evenement((None, self.fil_a, self.a1), intervenants=self.intervenants())
		self.assertEqual(self.types(cours_b), {"enseignant"})
		self.assertFalse(self.types(self.cours_b1))
		self.assertFalse(self.types(cours_b, enseignant=make_teacher().name))  # un remplaçant est possible
		[e] = planning_calendar.evenements_semaine(self.annee.name, LUNDI, teacher=self.prof.name)
		self.assertTrue(e["bloque"])

	def test_evenement_sur_le_planning_de_l_intervenant_sans_classe_concernee(self):
		self.evenement(portee="Salles seulement", salles=[{"batiment": self.bat.name, "salle": self.s1}],
					   intervenants=[{"enseignant": self.prof.name}])
		self.assertEqual(len(planning_calendar.evenements_semaine(self.annee.name, LUNDI, teacher=self.prof.name)), 1)

	def test_cours_de_l_intervenant_demande_confirmation(self):
		s = self.seance(self.cours(self.fil_b, self.b1, self.prof))
		doc = self.evenement((None, self.fil_a, self.a1), inserer=False, intervenants=self.intervenants())
		r = evenements_gestion.impact(json.dumps(doc.as_dict(), default=str))
		self.assertEqual([(x["name"], x["motif"]) for x in r["a_supprimer"]], [(str(s.name), "enseignant")])
		with self.assertRaises(SeancesAConfirmer):
			doc.insert()

	def test_intervenant_pris_par_un_autre_evenement(self):
		qui = [{"enseignant": self.prof.name}]
		self.evenement((None, self.fil_a, self.a1), intervenants=qui)
		with self.assertRaisesRegex(frappe.ValidationError, "Déjà intervenant"):
			self.evenement((None, self.fil_b, self.b1), intervenants=qui)
		self.evenement((None, self.fil_b, self.b1), intervenants=qui, date_debut=MARDI)

	def test_intervenants_invalides_et_jour_ferie(self):
		for lignes in ([{"fonction": "Orange"}], [{"nom": "Mme Ewane"}, {"nom": "mme  ewane"}],
					   [{"enseignant": self.prof.name}, {"enseignant": self.prof.name}]):
			with self.assertRaises(frappe.ValidationError, msg=str(lignes)):
				self.evenement((None, self.fil_a, self.a1), intervenants=lignes)
		ferie = self.evenement((None, self.fil_a, self.a1), type_evenement="Jour férié", intervenants=self.intervenants())
		self.assertFalse(ferie.intervenants)

	def test_recherche_d_un_enseignant_par_les_planificateurs(self):
		from frappe.desk.search import search_link

		for role in ("Doyen", "Vice-Doyen", "Planning Manager", "Registration Manager", "Agent de scolarité"):
			frappe.set_user(make_user_with_role(role).name)
			self.assertTrue(search_link("Teacher", self.prof.name, reference_doctype="Evenement Intervenant"), role)
			frappe.set_user("Administrator")

	# ------------------------------------------------------------------ validations et droits
	def test_saisies_incompletes_refusees(self):
		for kw in (
			{"journee_entiere": 0}, {"journee_entiere": 0, "heure_debut": "10:00", "heure_fin": "09:00"},
			{"portee": "Classes choisies"}, {"portee": "Salles seulement"},
			{"portee": "Salles seulement", "salles": [{"batiment": self.bat.name}], "type_evenement": "Jour férié"},
			{"portee": "Classes choisies", "publics": [{"filiere": self.fil_a.name, "niveau": self.b1.name}]},
		):
			with self.assertRaises(frappe.ValidationError, msg=str(kw)):
				self.evenement(**kw)

	def test_un_doyen_ne_bloque_que_sa_faculte(self):
		doyen = make_user_with_role("Doyen")
		frappe.db.set_value("Faculty", self.fac_a.name, "doyen", doyen.name)
		frappe.set_user(doyen.name)
		self.evenement((self.fac_a, None, None))
		for classes in ((), ((self.fac_b, None, None),), ((None, self.fil_b, self.b1),)):
			with self.assertRaises(frappe.PermissionError):
				self.evenement(*classes, date_debut=MERCREDI)

	def test_un_doyen_ne_supprime_pas_les_cours_d_une_autre_faculte(self):
		self.seance(self.cours_b1, salle=self.s1)
		doyen = make_user_with_role("Doyen")
		frappe.db.set_value("Faculty", self.fac_a.name, "doyen", doyen.name)
		frappe.set_user(doyen.name)
		with self.assertRaises(frappe.PermissionError):
			self.evenement(portee="Salles seulement", salles=[{"batiment": self.bat.name, "salle": self.s1}])

	def test_recherche_des_salles_pour_un_non_administrateur(self):
		frappe.set_user(make_user_with_role("Planning Manager").name)
		rows = reference.salles_query("Room", "", "name", 0, 20, {"parent": self.bat.name})
		self.assertEqual({r[0] for r in rows}, {self.s1, self.s2})
