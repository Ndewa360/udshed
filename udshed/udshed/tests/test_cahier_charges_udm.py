# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Lot « cahier des charges UdM » : requêtes à destinataire, moratoire (Rectorat), tickets de paiement,
cahier de texte et feuilles de présence, pièces de candidature, dossier de vacation, surveillance des
examens, discipline (pénalités et primes), matériel pédagogique au planning."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.udshed.tests.outils_modules import exige_module
from frappe.utils import add_days, getdate, nowdate

from udshed.udshed._fixture_factory import (
	autoriser_dimanche,
	make_academic_year,
	make_agent_scolarite,
	make_calendar_planing,
	make_course,
	make_faculty,
	make_field_of_study,
	make_level,
	make_planning_item,
	make_student,
	make_teacher,
	make_teaching_unit,
	make_user_with_role,
)


class TestCahierChargesUdm(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		autoriser_dimanche(cls)
		cls._sans_limite = patch("frappe.core.doctype.user.user.throttle_user_creation")
		cls._sans_limite.start()
		from udshed.notifications import synchroniser_catalogue

		synchroniser_catalogue()
		from udshed.patches import udm_cahier_charges

		udm_cahier_charges.execute()
		cls.annee = make_academic_year("2026", "2027")
		frappe.db.set_single_value("Udshed Setting", "current_year", cls.annee.name)
		cls.cal = make_calendar_planing()
		cls.faculte = make_faculty()
		cls.filiere = make_field_of_study(cls.faculte, cls.cal, make_teacher())
		cls.niveau = make_level(cls.filiere)
		cls.student = make_student(cls.filiere, cls.niveau)
		cls.user_etudiant = make_user_with_role("Student")
		frappe.db.set_value("Student", cls.student.name, "utilisateur", cls.user_etudiant.name)
		cls.prof = cls.enseignant(permanent=True)
		cls.tu = make_teaching_unit(make_course(), cls.annee, cls.filiere, cls.niveau)
		cls.tu.append("table_enseignant", {"enseignant": cls.prof.name, "type_de_cours": "Cours Magistral (CM)"})
		cls.tu.save(ignore_permissions=True)
		cls.comptable = make_user_with_role("Comptable")
		cls.recteur = make_user_with_role("Recteur")
		cls.agent = make_agent_scolarite(cls.filiere)

	@classmethod
	def tearDownClass(cls):
		cls._sans_limite.stop()
		super().tearDownClass()

	def setUp(self):
		patcher = patch("frappe.sendmail")
		self.sendmail = patcher.start()
		self.addCleanup(patcher.stop)

	def tearDown(self):
		frappe.set_user("Administrator")

	# ------------------------------------------------------------------ outils
	@classmethod
	def enseignant(cls, permanent=True, surveille=True):
		t = make_teacher()
		user = make_user_with_role("Teacher")
		frappe.db.set_value("Teacher", t.name, {"user": user.name, "status": "Permanent" if permanent else "Vacataire",
												"faculte": cls.faculte.name, "peut_surveiller": 1 if surveille else 0})
		return frappe.get_doc("Teacher", t.name)

	def en_tant_que(self, user, fn, *a, **k):
		frappe.set_user(getattr(user, "name", user))
		try:
			return fn(*a, **k)
		finally:
			frappe.set_user("Administrator")

	def echeance(self, montant=1000, jours=10):
		return frappe.get_doc({"doctype": "Echeance Etudiant", "student": self.student.name,
							   "academic_year": self.annee.name, "libelle": frappe.generate_hash(length=6),
							   "montant": montant, "date_echeance": add_days(nowdate(), jours)}).insert(ignore_permissions=True)

	# ------------------------------------------------------------------ requêtes
	def test_requete_destinataire_prerempli_et_seul_destinataire_traite(self):
		from udshed.api import requetes

		r = self.en_tant_que(self.user_etudiant, requetes.soumettre, "Requête financière", "Échéancier", "Détail")
		self.assertEqual(r["destinataire"], "Comptabilité")
		with self.assertRaises(frappe.PermissionError):
			self.en_tant_que(self.agent, requetes.repondre, r["name"], "Réponse")
		frappe.set_user(self.agent.name)
		try:
			self.assertNotIn(r["name"], frappe.get_list("Requete Etudiant", pluck="name"))
		finally:
			frappe.set_user("Administrator")
		self.en_tant_que(self.comptable, requetes.repondre, r["name"], "Accordé.")
		self.assertEqual(frappe.db.get_value("Requete Etudiant", r["name"], "statut"), "Répondue")
		# L'étudiant peut choisir un autre destinataire ; le destinataire peut transférer.
		r2 = self.en_tant_que(self.user_etudiant, requetes.soumettre, "Autre", "Bourse", "Détail", destinataire="Comptabilité")
		self.en_tant_que(self.comptable, requetes.transferer, r2["name"], "Recteur / Vice-Recteur", "Compétence du Rectorat")
		self.assertEqual(frappe.db.get_value("Requete Etudiant", r2["name"], "destinataire"), "Recteur / Vice-Recteur")

	# ------------------------------------------------------------------ moratoire
	@exige_module("finances")
	def test_moratoire_accorde_par_le_rectorat_leve_le_retard_puis_non_respecte(self):
		from udshed.utils import frais, moratoire

		frappe.db.set_single_value("Udshed Setting", "activer_blocage_frais", 1)
		e = self.echeance(jours=-5)
		self.assertEqual(e.statut, "En retard")
		self.assertTrue(frais.blocages(self.student.name))
		d = self.en_tant_que(self.user_etudiant, moratoire.demander, 1000, add_days(nowdate(), 20), "Bourse en retard",
							 echeance=e.name)
		self.en_tant_que(self.comptable, moratoire.donner_avis, d["name"], "Favorable")
		with self.assertRaises(frappe.PermissionError):
			self.en_tant_que(self.comptable, moratoire.decider, d["name"], "Accordée", add_days(nowdate(), 20))
		self.en_tant_que(self.recteur, moratoire.decider, d["name"], "Accordée", add_days(nowdate(), 20))
		self.assertEqual(frappe.db.get_value("Echeance Etudiant", e.name, "statut"), "À payer")
		self.assertFalse(frais.blocages(self.student.name))
		moratoire.suivre_moratoires(add_days(nowdate(), 25))
		self.assertEqual(frappe.db.get_value("Demande Moratoire", d["name"], "statut"), "Non respectée")
		self.assertEqual(frappe.db.get_value("Echeance Etudiant", e.name, "statut"), "En retard")
		frappe.db.set_single_value("Udshed Setting", "activer_blocage_frais", 0)

	# ------------------------------------------------------------------ tickets
	@exige_module("finances")
	def test_ticket_encaisse_cree_le_paiement_et_expire(self):
		from udshed.utils import tickets

		e = self.echeance(montant=500)
		t = self.en_tant_que(self.user_etudiant, tickets.generer_ticket, e.name, "Orange Money")
		self.assertEqual(len(t["code"]), 8)
		with self.assertRaises(frappe.PermissionError):
			self.en_tant_que(self.user_etudiant, tickets.encaisser, t["name"])
		res = self.en_tant_que(self.comptable, tickets.encaisser, t["name"], nowdate(), "OM-123")
		self.assertEqual(frappe.db.get_value("Paiement Etudiant", res["paiement"], ["ticket", "mode"]), (t["name"], "Orange Money"))
		self.assertEqual(frappe.db.get_value("Echeance Etudiant", e.name, "statut"), "Payée")
		t2 = self.en_tant_que(self.user_etudiant, tickets.generer_ticket, self.echeance(300).name, "Banque")
		tickets.expirer_tickets(add_days(nowdate(), 30))
		self.assertEqual(frappe.db.get_value("Ticket Paiement", t2["name"], "statut"), "Expiré")

	# ------------------------------------------------------------------ cahier de texte, feuilles de présence
	def test_cahier_de_texte_et_feuille_de_presence(self):
		from udshed.utils import cahier_texte

		item = make_planning_item(self.tu, self.annee, self.cal, type_dexamen="Cours Magistral (CM)",
								  date=f"{nowdate()} 08:00:00")
		autre = self.enseignant()
		with self.assertRaises(frappe.PermissionError):
			self.en_tant_que(autre.user, cahier_texte.enregistrer, item.name, "Contenu")
		self.en_tant_que(self.prof.user, cahier_texte.enregistrer, item.name, "Les boucles", "Exercices 1-3", "RAS")
		self.assertEqual(frappe.db.get_value("Planning Item", item.name, "cahier_rempli_par"), self.prof.user)
		with patch("udshed.utils.documents._vers_pdf", side_effect=lambda html: html):
			cahier_texte.telecharger(self.tu.name)
			self.assertIn("Les boucles", frappe.response["filecontent"])
			cahier_texte.feuille_presence(planning_item=item.name)
			self.assertIn("FEUILLE DE PRÉSENCE", frappe.response["filecontent"])
			cahier_texte.feuille_presence(teaching_unit=self.tu.name, type_feuille="CC")
			self.assertIn("CONTRÔLE CONTINU", frappe.response["filecontent"])

	# ------------------------------------------------------------------ pièces de candidature
	def test_pieces_exigees_selon_le_niveau(self):
		from udshed.utils import pieces_candidature as pc

		l1 = [p["piece"] for p in pc.exigees("Licence 1")]
		m2 = [p["piece"] for p in pc.exigees("Master 2")]
		self.assertIn("Bulletins de terminale", l1)
		self.assertNotIn("Bulletins de terminale", m2)
		self.assertIn("Relevés de master", m2)
		doc = frappe.get_doc({"doctype": "Session Inscription Candidate", "niveau": "Licence 1",
							  "birth_certificate": "/files/a.pdf", "id_photo": "/files/b.png"})
		self.assertIn("Bulletins de première", pc.etat(doc)["manquantes"])
		with self.assertRaises(frappe.ValidationError):
			pc.exiger_complet(doc)
		for piece in pc.etat(doc)["manquantes"]:
			doc.append("pieces", {"piece": piece, "fichier": "/files/x.pdf"})
		pc.exiger_complet(doc)

	# ------------------------------------------------------------------ dossier de vacation
	@exige_module("partenariats")
	def test_vacataire_renouvelle_son_dossier_avant_de_recevoir_un_cours(self):
		from udshed.utils import dossier_enseignant as de

		vac = self.enseignant(permanent=False, surveille=False)
		tu = make_teaching_unit(make_course(), self.annee, self.filiere, self.niveau)
		tu.append("table_enseignant", {"enseignant": vac.name, "type_de_cours": "Cours Magistral (CM)"})
		with self.assertRaises(frappe.ValidationError):
			tu.save(ignore_permissions=True)
		with self.assertRaises(frappe.ValidationError):
			self.en_tant_que(vac.user, de.renouveler, self.annee.name)  # dossier incomplet
		for e in de.exigences("Vacataire"):
			if e["obligatoire"]:
				frappe.get_doc({"doctype": "Piece Enseignant", "teacher": vac.name, "type_piece": e["piece"],
								"fichier": "/private/files/p.pdf", "academic_year": self.annee.name}).insert(ignore_permissions=True)
		r = self.en_tant_que(vac.user, de.renouveler, self.annee.name)
		self.assertEqual(r["statut"], "Demandée")
		tu.reload()
		tu.append("table_enseignant", {"enseignant": vac.name, "type_de_cours": "Cours Magistral (CM)"})
		tu.save(ignore_permissions=True)

	@exige_module("partenariats")
	def test_vacataire_affecte_sans_convention_si_le_reglage_l_autorise(self):
		"""Lenteurs administratives : réglage décoché par défaut (blocage) ; coché, l'affectation passe et le
		responsable des partenariats est prévenu."""
		from unittest.mock import patch

		from udshed.utils import dossier_enseignant as de

		champ = frappe.get_meta("Udshed Setting").get_field("autoriser_vacataire_sans_convention")
		self.assertEqual(str(champ.default), "0", "décoché par défaut")
		frappe.db.set_single_value("Udshed Setting", "autoriser_vacataire_sans_convention", 0)
		vac = self.enseignant(permanent=False, surveille=False)
		tu = make_teaching_unit(make_course(), self.annee, self.filiere, self.niveau)
		tu.append("table_enseignant", {"enseignant": vac.name, "type_de_cours": "Cours Magistral (CM)"})
		with self.assertRaises(frappe.ValidationError):
			tu.save(ignore_permissions=True)
		frappe.db.set_single_value("Udshed Setting", "autoriser_vacataire_sans_convention", 1)
		tu.reload()
		tu.append("table_enseignant", {"enseignant": vac.name, "type_de_cours": "Cours Magistral (CM)"})
		try:
			with patch.object(de, "emettre") as emettre:
				tu.save(ignore_permissions=True)
			self.assertIn(vac.name, [r.enseignant for r in frappe.get_doc("Teaching Unit", tu.name).table_enseignant])
			self.assertEqual(emettre.call_args[0][0], "vacation_sans_convention")
		finally:
			frappe.db.set_single_value("Udshed Setting", "autoriser_vacataire_sans_convention", 0)

	# ------------------------------------------------------------------ surveillance
	def test_groupes_rotation_et_tirage_au_sort(self):
		from udshed.utils import surveillance

		vac = self.enseignant(permanent=False)
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Groupe Surveillance", "libelle": "G0", "faculte": self.faculte.name,
							"academic_year": self.annee.name, "membres": [{"teacher": vac.name}]}).insert(ignore_permissions=True)
		profs = [self.enseignant() for _ in range(4)]
		groupes = []
		for i in range(2):
			groupes.append(frappe.get_doc({"doctype": "Groupe Surveillance", "libelle": f"G{i + 1}", "faculte": self.faculte.name,
										   "academic_year": self.annee.name,
										   "membres": [{"teacher": p.name} for p in profs[2 * i:2 * i + 2]]}).insert(ignore_permissions=True))
		lundi = getdate("2027-01-11")
		plan = frappe.get_doc({"doctype": "Plan Surveillance", "libelle": "Examens S1", "faculte": self.faculte.name,
							   "academic_year": self.annee.name, "date_debut": lundi, "date_fin": add_days(lundi, 2),
							   "rythme": "Jour", "groupes": [{"groupe": g.name} for g in groupes]}).insert(ignore_permissions=True)
		self.assertEqual(surveillance.generer_rotation(plan.name), 3)
		plan.reload()
		self.assertEqual([a.groupe for a in plan.affectations], [groupes[0].name, groupes[1].name, groupes[0].name])
		srv = frappe.get_doc({"doctype": "Surveillance Examen", "type_epreuve": "Examen", "teaching_unit": self.tu.name,
							  "date": lundi, "heure_debut": "08:00:00", "heure_fin": "10:00:00", "faculte": self.faculte.name,
							  "academic_year": self.annee.name}).insert(ignore_permissions=True)
		choisis = surveillance.tirer_au_sort(srv.name, 2)
		self.assertEqual(len(choisis), 2)
		self.assertNotIn(self.prof.name, choisis)  # l'enseignant du cours ne surveille pas son examen
		self.assertNotIn(vac.name, choisis)
		srv.reload()
		self.assertEqual(srv.surveillants[0].role, "Chef de salle")
		self.assertEqual(surveillance.depuis_plan(srv.name), groupes[0].name)

	# ------------------------------------------------------------------ discipline
	def test_penalite_prime_et_conseil_de_discipline(self):
		from udshed.utils import discipline

		def mesure(type_mesure, nature, montant):
			return frappe.get_doc({"doctype": "Mesure Disciplinaire", "student": self.student.name,
								   "academic_year": self.annee.name, "nature": nature, "type_mesure": type_mesure,
								   "motif": "Test", "montant": montant}).insert(ignore_permissions=True)

		p = mesure("Pénalité financière", "Sanction", 2000)
		self.assertEqual(frappe.db.get_value("Echeance Etudiant", p.echeance, "montant"), 2000)
		self.echeance(montant=1000)
		prime = mesure("Prime d'excellence", "Récompense", 300)
		self.assertEqual(frappe.db.get_value("Paiement Etudiant", prime.paiement, ["mode", "montant"]), ("Prime / bourse", 300))
		with self.assertRaises(frappe.ValidationError):
			mesure("Blâme", "Récompense", 0)
		conseil = frappe.get_doc({"doctype": "Conseil Discipline", "objet": "Fraude", "date": f"{nowdate()} 10:00:00",
								  "faculte": self.faculte.name, "academic_year": self.annee.name,
								  "cas": [{"student": self.student.name, "faits": "Téléphone", "decision": "Blâme"}]}
								 ).insert(ignore_permissions=True)
		discipline.cloturer(conseil.name)
		self.assertTrue(frappe.db.exists("Mesure Disciplinaire", {"conseil": conseil.name, "type_mesure": "Blâme"}))
		d = discipline.dossier(self.student.name)
		self.assertGreaterEqual(d["sanctions"], 2)
		self.assertGreaterEqual(d["recompenses"], 1)

	# ------------------------------------------------------------------ matériel
	def test_materiel_reserve_une_seule_fois_par_creneau(self):
		m = frappe.get_doc({"doctype": "Materiel Pedagogique", "designation": "Vidéoprojecteur 1",
							"categorie": "Vidéoprojecteur", "quantite": 1}).insert(ignore_permissions=True)
		jour = f"{add_days(nowdate(), 3)} 08:00:00"
		a = make_planning_item(self.tu, self.annee, self.cal, type_dexamen="Cours Magistral (CM)", date=jour)
		a.append("materiels", {"materiel": m.name, "quantite": 1})
		a.save(ignore_permissions=True)
		autre_classe = make_level(frappe.get_doc("Field of study", self.filiere.name), "Licence 2", 2)
		tu2 = make_teaching_unit(make_course(), self.annee, self.filiere, autre_classe)
		b = make_planning_item(tu2, self.annee, self.cal, type_dexamen="Cours Magistral (CM)", date=jour)
		b.append("materiels", {"materiel": m.name, "quantite": 1})
		with self.assertRaises(frappe.ValidationError):
			b.save(ignore_permissions=True)
		from udshed.utils.materiel import disponibles

		self.assertEqual(next(x for x in disponibles(getdate(jour), a.period) if x["value"] == m.name)["restant"], 0)
