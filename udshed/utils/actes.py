"""Documents (actes académiques des étudiants, documents des enseignants) : modèles
dessinés, données, rendu PDF (et Word, voir documents_word.py), vérification.

Un modèle a un SUJET : « Étudiant » (certificat, carte, relevé…) ou « Enseignant »
(fiche de progression, règlement des vacations, convention, attestation d'enseignement).
Pour chaque type de document, un modèle « par défaut » est utilisé par tous.

Un modèle (« Modele Acte ») est une page au format choisi (A4, carte…) sur
laquelle l'éditeur visuel place des ÉLÉMENTS (positions et tailles en mm) :

  texte          texte libre avec variables Jinja : {{ etudiant.nom_complet }}
  image          image téléversée (logo, bandeau, filigrane…)
  logo           logo de l'établissement (Udshed Setting)
  photo          photo de l'étudiant
  qr             QR code de vérification (lien /verifier-acte?code=…)
  signature      image de signature du modèle (signature électronique)
  cachet         image du cachet du modèle (signature électronique)
  cadre          rectangle (bordure, fond)
  tableau_notes  relevé des notes (semestres, UE, crédits, notes, décisions)
  tableau_progression / tableau_vacations / tableau_enseignements  (documents enseignants)

Les variables disponibles sont décrites par `catalogue_variables()`.
"""

import base64
import json
import mimetypes
import os

import frappe
from frappe import _
from frappe.utils import cint, escape_html, flt, format_date, getdate, today

SUJET_ETUDIANT = "Étudiant"
SUJET_ENSEIGNANT = "Enseignant"
TYPES_ENSEIGNANT = ("Fiche de progression des cours", "Fiche de règlement des vacations",
					"Convention de vacation", "Attestation d'enseignement", "Attestation de paiement des vacations")
TABLEAUX = ("tableau_notes", "tableau_progression", "tableau_vacations", "tableau_enseignements", "tableau_donnees")

FORMATS = {
	"A4 portrait": (210, 297),
	"A4 paysage": (297, 210),
	"A3 portrait": (297, 420),
	"A3 paysage": (420, 297),
	"A5 paysage": (210, 148),
	"Carte (85,6 × 54 mm)": (85.6, 54),
}


# ---------------------------------------------------------------------- #
#  Images
# ---------------------------------------------------------------------- #
def chemin_fichier(url):
	"""Chemin disque d'un fichier (asset, /files, /private/files), sinon None."""
	url = (url or "").strip()
	if not url:
		return None
	if url.startswith("/assets/"):
		app, _sep, reste = url[len("/assets/"):].partition("/")
		chemin = frappe.get_app_path(app, "public", *reste.split("/"))
	elif url.startswith("/private/files/"):
		chemin = frappe.utils.get_site_path("private", "files", url.rsplit("/", 1)[-1])
	elif url.startswith("/files/"):
		chemin = frappe.utils.get_site_path("public", "files", url.rsplit("/", 1)[-1])
	else:
		return None
	return chemin if os.path.exists(chemin) else None


def data_uri(url):
	"""Image embarquée (data-URI) : le PDF ne dépend d'aucune URL réseau."""
	chemin = chemin_fichier(url)
	if not chemin:
		return ""
	mime = mimetypes.guess_type(chemin)[0] or "image/png"
	with open(chemin, "rb") as f:
		return f"data:{mime};base64,{base64.b64encode(f.read()).decode()}"


def qr_data_uri(texte):
	import pyqrcode

	return "data:image/png;base64," + pyqrcode.create(texte, error="M").png_as_base64_str(scale=6, quiet_zone=2)


# ---------------------------------------------------------------------- #
#  Formats français
# ---------------------------------------------------------------------- #
MOIS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
		   "novembre", "décembre"]
SYMBOLES = {"XAF": "FCFA", "XOF": "FCFA", "EUR": "€", "USD": "$"}


def date_longue(valeur):
	"""26 novembre 2026 / 1er mars 2027."""
	if not valeur:
		return ""
	d = getdate(valeur)
	return f"{d.day}{'er' if d.day == 1 else ''} {MOIS_FR[d.month - 1]} {d.year}"


def montant(valeur, devise=None):
	"""6 500 FCFA (espaces fines pour les milliers, sans décimales)."""
	chiffres = f"{round(flt(valeur)):,}".replace(",", "\u202f")
	symbole = SYMBOLES.get(devise) or (frappe.db.get_value("Currency", devise, "symbol") if devise else "") or devise or ""
	return f"{chiffres} {symbole}".strip()


def en_lettres(valeur, devise=None):
	"""deux cent cinquante-sept mille neuf cent quatre-vingt-cinq francs CFA."""
	try:
		from num2words import num2words

		texte = num2words(int(round(flt(valeur))), lang="fr")
	except Exception:
		return montant(valeur, devise)
	unite = "francs CFA" if devise in ("XAF", "XOF") else (devise or "")
	return f"{texte} {unite}".strip()


# ---------------------------------------------------------------------- #
#  Données d'un acte
# ---------------------------------------------------------------------- #
def _annee_courante():
	return frappe.db.get_single_value("Udshed Setting", "current_year") or ""


def inscription_de(student, academic_year=None):
	"""Réinscription validée de l'étudiant pour l'année (sinon la plus récente)."""
	filtres = {"student": student, "statut": "Validée"}
	if academic_year:
		filtres["academic_year"] = academic_year
	return frappe.db.get_value("Academic Reregistration", filtres, ["name", "academic_year", "filiere", "niveau"],
							   as_dict=True, order_by="academic_year desc")


def diplome_de(student, cycle=None):
	if not frappe.db.table_exists("Diplome Etudiant"):
		return None
	filtres = {"student": student, "statut": "Délivré"}
	if cycle:
		filtres["cycle"] = cycle
	return frappe.db.get_value("Diplome Etudiant", filtres, "*", as_dict=True, order_by="date_jury desc")


def contexte(student, modele, acte=None):
	"""Variables Jinja disponibles dans les textes du modèle."""
	from udshed.utils.etablissement import etablissement

	s = frappe.get_doc("Student", student)
	insc = inscription_de(student, _annee_courante()) or inscription_de(student) or frappe._dict()
	filiere = insc.get("filiere") or s.filiere
	nom_filiere = frappe.db.get_value("Field of study", filiere, "name_of_field") if filiere else ""
	code = acte.code_verification if acte else "APERCU"
	lien = frappe.utils.get_url(f"/verifier-acte?code={code}")
	dip = diplome_de(student) or frappe._dict()
	return {
		"etablissement": etablissement(),
		"etudiant": frappe._dict({
			"matricule": s.matricule or s.name, "nom": s.nom or "", "prenom": s.prenom or "",
			"nom_complet": " ".join(x for x in [s.nom, s.prenom] if x),
			"sexe": s.sexe or "", "ne_e": "née" if (s.sexe or "").lower().startswith(("f", "fé")) else "né",
			"date_naissance": date_longue(s.birth_date),
			"lieu_naissance": s.birth_place or "", "email": s.email or "", "cycle": s.cycle or "",
			"filiere": nom_filiere or filiere or "", "code_filiere": filiere or "",
			"niveau": insc.get("niveau") or s.niveau_actuel or "",
		}),
		"inscription": frappe._dict({"annee": insc.get("academic_year") or _annee_courante(),
									 "niveau": insc.get("niveau") or s.niveau_actuel or "",
									 "filiere": nom_filiere or filiere or ""}),
		"acte": frappe._dict({"numero": acte.name if acte else "ACTE-APERCU", "code": code, "lien_verification": lien,
							  "date": date_longue(acte.traite_le or acte.creation if acte else today()),
							  "type": modele.type_acte, "lieu": (etablissement().adresse or "").split(",")[-1].strip()}),
		"signataire": frappe._dict({"titre": modele.signataire_titre or "", "nom": modele.signataire_nom or ""}),
		"diplome": frappe._dict({"intitule": dip.get("intitule") or "", "mention": dip.get("mention") or "",
								 "moyenne": dip.get("moyenne") or "", "cycle": dip.get("cycle") or "",
								 "annee": dip.get("academic_year") or "", "numero": dip.get("name") or "",
								 "date_jury": date_longue(dip.get("date_jury"))}),
		"date_du_jour": date_longue(today()),
		# Admission directe : niveaux reconnus (vide sinon). {{ acquis.phrase }} dans les attestations.
		"acquis": frappe._dict({"phrase": _phrase_acquis(student)}),
		"notes": frappe._dict({"lignes": lignes_notes(student)}) if _utilise_notes(modele) else frappe._dict({"lignes": []}),
		"stage": stage_de(student, (acte.get("academic_year") if acte else None) or _annee_courante()),
	}


def stage_de(student, academic_year=None):
	"""Variables du stage de l'étudiant pour l'année (fiches de mise en stage et de notation)."""
	vide = frappe._dict({k: "" for k in ("entreprise", "adresse", "ville", "telephone", "tuteur", "tuteur_telephone",
										 "tuteur_email", "encadrant", "sujet", "type", "debut", "fin", "annee",
										 "convention", "convention_fin", "periode")})
	if not frappe.db.table_exists("Stage Etudiant"):
		return vide
	filtres = {"student": student, "statut": ["!=", "Refusé"]}
	if academic_year:
		filtres["academic_year"] = academic_year
	st = frappe.db.get_value("Stage Etudiant", filtres, "*", as_dict=True, order_by="creation desc")
	if not st:
		return vide
	ent = (frappe.db.get_value("Entreprise Partenaire", st.get("entreprise_partenaire"), "*", as_dict=True)
		   if st.get("entreprise_partenaire") else None) or frappe._dict()
	conv = (frappe.db.get_value("Convention Stage", st.get("convention_stage"), ["name", "date_fin"], as_dict=True)
			if st.get("convention_stage") else None) or frappe._dict()
	encadrant = ""
	if st.get("encadrant_academique"):
		t = frappe.db.get_value("Teacher", st.encadrant_academique, ["grade", "first_name", "last_name"], as_dict=True)
		encadrant = " ".join(x for x in [t.grade, t.first_name, t.last_name] if x) if t else st.encadrant_academique
	return frappe._dict({
		"entreprise": ent.get("nom_entreprise") or st.get("entreprise") or "", "adresse": ent.get("adresse") or "",
		"ville": ent.get("ville") or "", "telephone": ent.get("telephone") or "",
		"tuteur": st.get("encadrant_professionnel") or ent.get("contact_nom") or "",
		"tuteur_telephone": st.get("tuteur_telephone") or ent.get("contact_telephone") or "",
		"tuteur_email": st.get("tuteur_email") or ent.get("contact_email") or "",
		"encadrant": encadrant, "sujet": st.get("sujet") or "", "type": st.get("type_travail") or "",
		"debut": date_longue(st.get("date_debut")), "fin": date_longue(st.get("date_fin")),
		"annee": st.get("academic_year") or "", "convention": conv.get("name") or "",
		"convention_fin": date_longue(conv.get("date_fin")), "periode": st.get("periode_stage") or "",
	})


def _utilise_notes(modele):
	return "tableau_notes" in (modele.get("layout") or "") or bool(modele.get("modele_word"))


def _phrase_acquis(student):
	from udshed.utils.acquis_anterieurs import phrase

	try:
		return phrase(student)
	except Exception:
		frappe.log_error(frappe.get_traceback(), "Acquis antérieurs : mention des actes")
		return ""


def lignes_notes(student):
	from udshed.api.transcript import get_transcript_data
	from udshed.utils.acquis_anterieurs import lignes_releve

	data = get_transcript_data({"name": student, "niveau_actuel": frappe.db.get_value("Student", student, "niveau_actuel")})
	# Niveaux reconnus (acquis antérieurs) en tête du relevé : crédits acquis, sans note.
	lignes = lignes_releve(student)
	for sem in data.get("semesters") or []:
		lignes.append({"code": sem["label"], "intitule": f"{sem['academic_year']} · MPS {sem.get('mps') or 0}",
					   "credits": "", "note": "", "grade": sem.get("decision") or "", "_gras": True})
		for ue in sem.get("ues") or []:
			lignes.append({"code": ue.get("code") or "", "intitule": ue.get("intitule") or "",
						   "credits": ue.get("credits") or "",
						   "note": ue.get("note_finale") if ue.get("note_finale") is not None else "",
						   "grade": " ".join(x for x in [ue.get("grade"), ue.get("statut")] if x)})
	return lignes


# ---------------------------------------------------------------------- #
#  Documents des enseignants
# ---------------------------------------------------------------------- #
def _h(valeur):
	"""Heures lisibles : 12 / 12,5."""
	v = round(flt(valeur), 2)
	return (f"{v:g}").replace(".", ",")


def _argent(valeur, devise):
	return montant(valeur, devise)


def contexte_enseignant(teacher, modele, acte=None, params=None):
	"""Variables des documents enseignants (fiches, convention, attestation)."""
	from udshed.utils import vacations
	from udshed.utils.etablissement import etablissement

	params = frappe._dict(params or {})
	t = frappe.get_doc("Teacher", teacher)
	etat = params.etat or (acte.get("etat_vacation") if acte else None)
	etat = frappe.get_doc("Etat Vacation", etat) if etat else None
	annee = params.academic_year or (etat.academic_year if etat else None) or (
		acte.get("academic_year") if acte else None) or _annee_courante()
	f = vacations.fiche(teacher, annee, params.periode or (acte.get("periode") if acte else None), params.debut,
						params.fin, filiere=params.filiere or (acte.get("filiere") if acte else None))
	devise = f.devise
	code = acte.code_verification if acte else "APERCU"
	lien = frappe.utils.get_url(f"/verifier-acte?code={code}")
	nom_complet = " ".join(x for x in [t.grade, t.first_name, t.last_name] if x) or t.name
	conv_nom = params.convention or (acte.get("convention") if acte else None) or frappe.db.get_value(
		"Convention Vacation", {"teacher": teacher, "academic_year": annee}, "name", order_by="creation desc")
	conv = frappe.get_doc("Convention Vacation", conv_nom) if conv_nom else frappe._dict()
	lignes_vac = [{**lg, "type": lg["type"], "fait": _h(lg["fait"]), "prevu": _h(lg["prevu"]),
				   "planifie": _h(lg["planifie"]), "taux": _argent(lg["taux"] * lg["coef"], devise),
				   "montant": _argent(lg["montant"], devise), "avancement": f"{lg['avancement']:g} %".replace(".", ",")}
				  for lg in f.lignes]
	cours = {}
	for lg in f.lignes:
		c = cours.setdefault(lg["cours"], {"intitule": lg["intitule"], "classes": lg["classes"],
										  "semestre": lg["semestre"] or "", "prevu": 0.0, "fait": 0.0})
		c["prevu"] += lg["prevu"]
		c["fait"] += lg["fait"]
	enseignements = [{**c, "prevu": _h(c["prevu"]), "fait": _h(c["fait"])} for c in cours.values()]
	date_doc = (acte.get("genere_le") or acte.get("creation")) if acte else None
	vac_etat = paiement_etat = None
	if etat:
		from udshed.utils.paiement_vacations import contexte_etat

		vac_etat, paiement_etat = contexte_etat(etat, devise)
	etab = etablissement()
	document = frappe._dict({"numero": acte.name if acte else "DOC-APERCU", "code": code, "lien_verification": lien,
							  "date": date_longue(date_doc or today()), "type": modele.type_acte,
							  "lieu": (etab.adresse or "").split(",")[-1].strip()})
	return {
		"etablissement": etab,
		"enseignant": frappe._dict({
			"nom_complet": nom_complet, "nom": t.last_name or "", "prenom": t.first_name or "",
			"grade": t.grade or "", "titre": t.get("titre") or f.titre or "", "statut": t.status or "",
			"specialite": t.get("specialite") or "", "diplome": t.get("diplome") or "", "email": t.email or "",
			"telephone": t.get("phone") or "", "universite": t.get("universite_rattache") or "",
			"ville": t.get("ville_de_residence") or "",
			"faculte": (frappe.db.get_value("Faculty", t.faculte, "faculty_name") if t.get("faculte") else "") or "",
		}),
		"annee": annee,
		"inscription": frappe._dict({"annee": annee}),
		"periode": frappe._dict({"libelle": f"{etat.semestre} {etat.academic_year}" if etat else f.periode,
								 "debut": date_longue(f.debut), "fin": date_longue(f.fin),
								 "filiere": (frappe.db.get_value("Field of study", f.filiere, "name_of_field") or f.filiere)
								 if f.filiere else ""}),
		"vacations": vac_etat if etat else frappe._dict({
			"heures_prevues": _h(f.heures_prevues), "heures_faites": _h(f.heures_faites),
			"taux": _argent(f.taux, devise), "brut": _argent(f.brut, devise), "retenue": _argent(f.retenue, devise),
			"taux_retenue": f"{flt(f.taux_retenue):g} %".replace(".", ","), "net": _argent(f.net, devise),
			"net_lettres": en_lettres(f.net, devise), "devise": devise, "base": f.base,
			"acompte": _argent(0, devise), "net_a_payer": _argent(f.net, devise), "verse": "", "reste": "",
			"lignes": lignes_vac,
		}),
		"paiement": paiement_etat or frappe._dict(),
		"progression": frappe._dict({
			"heures_prevues": _h(f.heures_prevues), "heures_planifiees": _h(f.heures_planifiees),
			"heures_faites": _h(f.heures_faites),
			"avancement": f"{(round(100 * f.heures_faites / f.heures_prevues, 1) if f.heures_prevues else 0):g} %".replace(".", ","),
			"lignes": lignes_vac,
		}),
		"enseignements": enseignements,
		"convention": frappe._dict({
			"numero": conv.get("name") or "", "volume_horaire": _h(conv.get("volume_horaire") or f.heures_prevues),
			"taux": _argent(conv.get("taux_horaire") or f.taux, devise),
			"montant_previsionnel": _argent(conv.get("montant_previsionnel") or 0, devise),
			"date_debut": date_longue(conv.get("date_debut") or f.debut),
			"date_fin": date_longue(conv.get("date_fin") or f.fin),
			"date_signature": date_longue(conv.get("date_signature")),
		}),
		"acte": document,
		"document": document,
		"signataire": frappe._dict({"titre": modele.signataire_titre or "", "nom": modele.signataire_nom or ""}),
		"date_du_jour": date_longue(today()),
	}


def est_document_liste(modele):
	"""PV, résultats, fiches, documents de concours… (utils/documents.py) : plusieurs pages possibles."""
	from udshed.utils import documents

	return (modele.get("sujet") or SUJET_ETUDIANT) in documents.SUJETS or documents.est_document(modele.type_acte)


def contexte_pour(modele, sujet, acte=None, params=None):
	"""Contexte selon le sujet du modèle (`sujet` = Student ou Teacher ; données fournies pour un document de liste)."""
	if est_document_liste(modele):
		from udshed.utils import documents

		return documents.contexte(modele, params, acte)
	if (modele.get("sujet") or SUJET_ETUDIANT) == SUJET_ENSEIGNANT:
		return contexte_enseignant(sujet, modele, acte, params)
	return contexte(sujet, modele, acte)


def colonnes_tableau(t):
	"""(en-têtes, clés, liste source pour les modèles Word) d'un tableau."""
	return {
		"tableau_notes": (["Code", "Unité d'enseignement", "Crédits", "Note /20", "Grade · statut"],
						   ["code", "intitule", "credits", "note", "grade"], "notes.lignes"),
		"tableau_progression": (["Cours", "Classes", "Type", "Prévu (h)", "Fait (h)", "Avancement"],
								 ["intitule", "classes", "type", "prevu", "fait", "avancement"], "progression.lignes"),
		"tableau_vacations": (["Cours", "Classes", "Type", "Heures", "Taux horaire", "Montant"],
							   ["intitule", "classes", "type", "fait", "taux", "montant"], "vacations.lignes"),
		"tableau_enseignements": (["Cours", "Classes", "Semestre", "Heures prévues", "Heures assurées"],
								   ["intitule", "classes", "semestre", "prevu", "fait"], "enseignements"),
	}[t]


def lignes_tableau(t, ctx, sujet):
	if t == "tableau_notes":
		return (ctx.get("notes") or {}).get("lignes") or lignes_notes(sujet)
	if t == "tableau_enseignements":
		return ctx.get("enseignements") or []
	bloc = ctx.get("progression" if t == "tableau_progression" else "vacations") or {}
	lignes = list(bloc.get("lignes") or [])
	if t == "tableau_vacations" and lignes:
		lignes.append({"intitule": "Total", "classes": "", "type": "", "fait": bloc.get("heures_faites"),
					   "taux": "", "montant": bloc.get("brut"), "_gras": True})
	if t == "tableau_progression" and lignes:
		lignes.append({"intitule": "Total", "classes": "", "type": "", "prevu": bloc.get("heures_prevues"),
					   "fait": bloc.get("heures_faites"), "avancement": bloc.get("avancement"), "_gras": True})
	return lignes


def _tableau_html(t, ctx, sujet, taille, el=None):
	if t == "tableau_donnees":
		from udshed.utils import documents

		return documents.tableau_html({**(el or {}), "taille": taille}, ctx)
	if t == "tableau_notes":
		return _tableau_notes(sujet, taille)
	entetes, cles, _source = colonnes_tableau(t)
	lignes = lignes_tableau(t, ctx, sujet)
	corps = "".join(
		"<tr" + (" class='sem'" if lg.get("_gras") else "") + ">" + "".join(
			f"<td{' class=n' if i >= 3 else ''}>{escape_html(str(lg.get(c) if lg.get(c) is not None else ''))}</td>"
			for i, c in enumerate(cles)) + "</tr>"
		for lg in lignes) or f"<tr><td colspan='{len(cles)}'>Aucun enseignement pour cette période.</td></tr>"
	return (f"<table class='notes' style='font-size:{flt(taille) or 8}pt'><thead><tr>"
			+ "".join(f"<th>{escape_html(h)}</th>" for h in entetes) + f"</tr></thead><tbody>{corps}</tbody></table>")


def catalogue_variables(sujet=SUJET_ETUDIANT, type_acte=None):
	from udshed.utils import documents

	if sujet in documents.SUJETS or documents.est_document(type_acte):
		return documents.variables(type_acte)
	if sujet == SUJET_ENSEIGNANT:
		return [
			("etablissement.nom", "Nom de l'établissement"), ("etablissement.adresse", "Adresse"),
			("enseignant.nom_complet", "Nom complet"), ("enseignant.grade", "Grade"), ("enseignant.titre", "Titre"),
			("enseignant.statut", "Statut (permanent / vacataire)"), ("enseignant.specialite", "Spécialité"),
			("enseignant.diplome", "Diplôme"), ("enseignant.universite", "Université de rattachement"),
			("enseignant.faculte", "Faculté"), ("enseignant.telephone", "Téléphone"), ("enseignant.email", "E-mail"),
			("annee", "Année académique"), ("periode.libelle", "Période"), ("periode.debut", "Début de période"),
			("periode.fin", "Fin de période"), ("periode.filiere", "Filière (attestation par filière)"),
			("progression.heures_prevues", "Heures prévues"), ("progression.heures_faites", "Heures faites"),
			("progression.avancement", "Avancement (%)"),
			("vacations.taux", "Taux horaire"), ("vacations.brut", "Montant brut"), ("vacations.retenue", "Retenue"),
			("vacations.taux_retenue", "Taux de retenue"), ("vacations.net", "Net à payer"),
			("vacations.net_lettres", "Net à payer en lettres"), ("vacations.acompte", "Acompte déduit"),
			("vacations.net_a_payer", "Net à payer (après acompte)"), ("vacations.verse", "Versé"),
			("vacations.reste", "Reste à payer"),
			("paiement.etat", "N° de l'état de vacation"), ("paiement.periode", "Période de l'état (semestre)"),
			("paiement.faculte", "Faculté de l'état"), ("paiement.verse", "Montant versé"),
			("paiement.verse_lettres", "Montant versé en lettres"), ("paiement.reste", "Reste à payer"),
			("paiement.dernier_versement", "Date du dernier versement"), ("paiement.statut", "Statut du paiement"),
			("convention.numero", "N° de convention"), ("convention.volume_horaire", "Volume horaire convenu"),
			("convention.taux", "Taux de la convention"), ("convention.montant_previsionnel", "Montant prévisionnel"),
			("convention.date_debut", "Début de la convention"), ("convention.date_fin", "Fin de la convention"),
			("document.numero", "Numéro du document"), ("document.date", "Date du document"),
			("document.lieu", "Lieu"), ("signataire.titre", "Titre du signataire"), ("signataire.nom", "Nom du signataire"),
			("date_du_jour", "Date du jour"),
		]
	"""Variables proposées par l'éditeur (insertion en un clic)."""
	return [
		("etablissement.nom", "Nom de l'établissement"), ("etablissement.institut", "Institut / école"),
		("etablissement.adresse", "Adresse"), ("etablissement.telephone", "Téléphone"),
		("etudiant.nom_complet", "Nom complet"), ("etudiant.nom", "Nom"), ("etudiant.prenom", "Prénom"),
		("etudiant.matricule", "Matricule"), ("etudiant.ne_e", "né / née"),
		("etudiant.date_naissance", "Date de naissance"), ("etudiant.lieu_naissance", "Lieu de naissance"),
		("etudiant.filiere", "Filière"), ("etudiant.niveau", "Niveau"), ("etudiant.cycle", "Cycle"),
		("inscription.annee", "Année académique"), ("acte.numero", "Numéro de l'acte"),
		("acte.date", "Date de délivrance"), ("acte.lieu", "Lieu de délivrance"),
		("signataire.titre", "Titre du signataire"), ("signataire.nom", "Nom du signataire"),
		("diplome.intitule", "Intitulé du diplôme"), ("diplome.mention", "Mention"),
		("diplome.moyenne", "Moyenne du cycle"), ("diplome.date_jury", "Date du jury"),
		("diplome.annee", "Année d'obtention"), ("date_du_jour", "Date du jour"),
		("stage.entreprise", "Stage : entreprise"), ("stage.adresse", "Stage : adresse de l'entreprise"),
		("stage.ville", "Stage : ville"), ("stage.tuteur", "Stage : tuteur en entreprise"),
		("stage.tuteur_telephone", "Stage : téléphone du tuteur"), ("stage.encadrant", "Stage : encadrant académique"),
		("stage.sujet", "Stage : sujet"), ("stage.type", "Stage : type (stage, mémoire…)"),
		("stage.debut", "Stage : début"), ("stage.fin", "Stage : fin"), ("stage.annee", "Stage : année académique"),
		("stage.convention", "Stage : n° de convention"), ("stage.convention_fin", "Stage : fin de la convention"),
	]


# ---------------------------------------------------------------------- #
#  Conditions d'obtention
# ---------------------------------------------------------------------- #
def verifier_condition(modele, student):
	"""(possible, message) selon la condition du modèle."""
	condition = modele.condition or "Aucune"
	if condition == "Inscrit pour l'année en cours":
		annee = _annee_courante()
		if not inscription_de(student, annee):
			return False, _("Vous n'êtes pas inscrit(e) pour l'année {0}.").format(annee)
	elif condition == "Résultats publiés":
		if not frappe.db.exists("Resultat Academique", {"student": student}):
			return False, _("Aucun résultat publié pour le moment.")
	elif condition == "Diplômé du cycle":
		if not diplome_de(student):
			return False, _("Document réservé aux diplômé(e)s : votre diplomation n'a pas encore été prononcée.")
	elif condition == "Stage enregistré pour l'année":
		annee = _annee_courante()
		if not stage_de(student, annee).entreprise:
			return False, _("Aucun stage (avec son entreprise) n'est enregistré pour vous en {0}. Contactez le "
							"responsable des stages de votre classe.").format(annee)
	return True, ""


# ---------------------------------------------------------------------- #
#  Rendu
# ---------------------------------------------------------------------- #
def _style(el):
	css = [f"left:{flt(el.get('x'))}mm", f"top:{flt(el.get('y'))}mm",
		   f"width:{flt(el.get('w'))}mm", f"height:{flt(el.get('h'))}mm"]
	if el.get("taille"):
		css.append(f"font-size:{flt(el['taille'])}pt")
	if el.get("gras"):
		css.append("font-weight:700")
	if el.get("italique"):
		css.append("font-style:italic")
	if el.get("couleur"):
		css.append(f"color:{escape_html(el['couleur'])}")
	if el.get("align"):
		css.append(f"text-align:{escape_html(el['align'])}")
	if el.get("police"):
		css.append(f"font-family:{escape_html(el['police'])}")
	return ";".join(css)


def _tableau_notes(student, taille):
	from udshed.api.transcript import get_transcript_data

	data = get_transcript_data({"name": student, "niveau_actuel": frappe.db.get_value("Student", student, "niveau_actuel")})
	lignes = []
	for sem in data.get("semesters") or []:
		lignes.append(f"<tr class='sem'><td colspan='5'>{escape_html(sem['label'])} — {escape_html(sem['academic_year'])}"
					  f" · MPS {sem.get('mps') or 0} · {escape_html(sem.get('decision') or '')}</td></tr>")
		for ue in sem.get("ues") or []:
			lignes.append(
				f"<tr><td>{escape_html(ue.get('code') or '')}</td><td>{escape_html(ue.get('intitule') or '')}</td>"
				f"<td class='n'>{ue.get('credits') or ''}</td><td class='n'>{ue.get('note_finale') if ue.get('note_finale') is not None else ''}</td>"
				f"<td>{escape_html(ue.get('grade') or '')} {escape_html(ue.get('statut') or '')}</td></tr>")
	pied = (f"<tr class='sem'><td colspan='5'>Crédits validés : {data.get('total_credits_obtenus') or 0}/"
			f"{data.get('total_credits') or 0} · Décision : {escape_html(data.get('overall_decision') or '')}</td></tr>")
	return (f"<table class='notes' style='font-size:{flt(taille) or 8}pt'><thead><tr><th>Code</th><th>Unité d'enseignement</th>"
			f"<th>Crédits</th><th>Note /20</th><th>Grade · statut</th></tr></thead><tbody>{''.join(lignes)}{pied}</tbody></table>")


def _element_html(el, ctx, modele, student, signer, enseignant, style):
	"""HTML d'un élément dessiné (positionné par `style`)."""
	t = el.get("type")
	if t == "texte":
		try:
			texte = frappe.render_template(el.get("contenu") or "", ctx)
		except Exception:
			texte = el.get("contenu") or ""
		texte = escape_html(texte).replace("\n", "<br>")
		return f"<div class='el' style='{style}'>{texte}</div>"
	if t == "image" and el.get("src"):
		return f"<img class='el' style='{style};object-fit:contain' src='{data_uri(el['src'])}'>"
	if t == "logo":
		from udshed.api.school_setting import get_logo_data_uri

		return f"<img class='el' style='{style};object-fit:contain' src='{get_logo_data_uri()}'>"
	if t == "photo":
		if student and not enseignant:
			src = data_uri(frappe.db.get_value("Student", student, "photo"))
		else:
			src = data_uri(ctx.get("photo")) if ctx.get("photo") else ""  # document de liste (fiche d'inscription…)
		return (f"<img class='el' style='{style};object-fit:cover' src='{src}'>" if src
				else f"<div class='el photo-vide' style='{style}'>Photo</div>")
	if t == "qr":
		return f"<img class='el' style='{style}' src='{qr_data_uri(ctx['acte'].lien_verification)}'>"
	if t in ("signature", "cachet"):
		image = modele.image_signature if t == "signature" else modele.image_cachet
		return f"<img class='el' style='{style};object-fit:contain' src='{data_uri(image)}'>" if (signer and image) else ""
	if t == "cadre":
		bordure = flt(el.get("bordure") if el.get("bordure") is not None else 0.5)
		fond = escape_html(el.get("fond") or "transparent")
		couleur = escape_html(el.get("couleur") or "#1f3c88")
		return (f"<div class='el' style='{style};border:{bordure}mm solid {couleur};background:{fond};"
				f"border-radius:{flt(el.get('arrondi'))}mm'></div>")
	if t in TABLEAUX:
		apres = ""
		if el.get("texte_apres"):
			try:
				texte_apres = frappe.render_template(el["texte_apres"], ctx)
			except Exception:
				texte_apres = el["texte_apres"]
			apres = (f"<div class='apres' style='font-size:{flt(el.get('taille_apres')) or 10}pt'>"
					 f"{escape_html(texte_apres).replace(chr(10), '<br>')}</div>")
		return (f"<div class='el' style='{style};overflow:hidden'>"
				f"{_tableau_html(t, ctx, student, el.get('taille'), el)}{apres}</div>")
	return ""


CSS_COMMUN = """
.fond {{ position: absolute; left: 0; top: 0; width: {largeur}mm; height: {hauteur}mm; object-fit: cover; }}
.el {{ position: absolute; box-sizing: border-box; line-height: 1.35; }}
.photo-vide {{ border: 0.3mm dashed #98a2b3; color: #98a2b3; display: flex; align-items: center; justify-content: center; }}
table.notes, table.donnees {{ width: 100%; border-collapse: collapse; }}
table.notes th, table.notes td, table.donnees th, table.donnees td {{ border: 0.2mm solid #c9ced8; padding: 0.6mm 1mm; text-align: left; }}
table.notes th, table.donnees th {{ background: #eef2f8; text-align: center; }}
table.notes td.n, table.donnees td.n {{ text-align: right; }}
table.donnees td.c {{ text-align: center; }}
table.donnees td {{ white-space: pre-line; }}
table.donnees td.echec {{ color: #b42318; font-weight: 700; }}
table.donnees tr.section td {{ background: #e8eef5; font-weight: 700; }}
table.donnees tr.gras td {{ font-weight: 700; background: #f6f8fb; }}
table.notes tr.sem td {{ background: #f6f8fb; font-weight: 700; }}
table.donnees thead {{ display: table-header-group; }}
table.donnees tr {{ page-break-inside: avoid; }}
.apres {{ margin-top: 3mm; line-height: 1.45; text-align: left; }}
table.donnees.largeurs {{ table-layout: fixed; }}
table.donnees tr.titre-tableau th {{ text-align: center; }}
.vt-box {{ position: relative; height: 22mm; }}
.vt {{ position: absolute; left: 50%; bottom: 1mm; margin-left: 0.55em; transform-origin: left bottom;
	transform: rotate(-90deg); white-space: nowrap; line-height: 1.1; }}
.seance-avancement {{ margin-top: 3px; font-size: 0.85em; line-height: 1.35; overflow: hidden; }}
.seance-avancement .av-heures {{ display: inline-block; padding: 0 6px; border: 1px solid #cbd5e1; border-radius: 8px;
	background: #f1f5f9; color: #475569; white-space: nowrap; }}
.seance-avancement .av-heures b {{ color: #0f172a; font-weight: 700; }}
.seance-avancement .av-sep {{ margin: 0 2px; color: #94a3b8; }}
.seance-avancement .av-unite {{ margin-left: 2px; color: #64748b; }}
.seance-avancement .av-badge {{ float: right; padding: 0 6px; border-radius: 8px; background: #15803d; color: #fff;
	font-weight: 700; white-space: nowrap; }}
.seance-avancement.done .av-heures {{ background: #f0fdf4; border-color: #86efac; color: #166534; }}
.seance-avancement.done .av-heures b {{ color: #166534; }}
.seance-avancement.over .av-heures {{ background: #fef2f2; border-color: #fca5a5; color: #b91c1c; }}
.seance-avancement.over .av-heures b {{ color: #b91c1c; }}
.seance-avancement.over .av-badge {{ background: #b91c1c; }}
"""


def _html_flux(modele, ctx, layout, largeur, hauteur, signer):
	"""Document de liste sur plusieurs pages : ce qui est au-dessus du premier tableau de données
	occupe le haut de la première page ; chaque tableau s'écoule de page en page (en-tête répété) ;
	ce qui est dessiné sous un tableau le suit (signatures après la fin réelle du tableau)."""
	elements = sorted(layout.get("elements") or [], key=lambda e: flt(e.get("y")))
	# Un tableau « fixe » (statistiques, évaluations…) reste à sa place comme un cadre, à côté d'un autre ;
	# les autres tableaux s'écoulent de page en page.
	coulants = lambda e: e.get("type") == "tableau_donnees" and not cint(e.get("position_fixe"))  # noqa: E731
	tableaux = [e for e in elements if coulants(e)]
	morceaux = []
	if modele.image_fond:
		morceaux.append(f"<img class='fond-page' src='{data_uri(modele.image_fond)}'>")
	debut = 0.0
	restants = [e for e in elements if not coulants(e)]
	for tab in tableaux + [None]:
		limite = flt(tab.get("y")) if tab else None
		bloc = [e for e in restants if limite is None or flt(e.get("y")) < limite]
		restants = [e for e in restants if e not in bloc]
		bas = max([flt(e.get("y")) + flt(e.get("h")) for e in bloc] + [limite if limite is not None else debut])
		if bloc or (limite is not None and limite > debut):
			contenu = "".join(_element_html(e, ctx, modele, None, signer, False,
											_style({**e, "y": flt(e.get("y")) - debut})) for e in bloc)
			morceaux.append(f"<div class='bloc' style='height:{max(bas - debut, 0)}mm'>{contenu}</div>")
		if not tab:
			break
		apres = ""
		if tab.get("texte_apres"):
			try:
				apres = frappe.render_template(tab["texte_apres"], ctx)
			except Exception:
				apres = tab["texte_apres"]
			apres = (f"<div class='apres' style='font-size:{flt(tab.get('taille_apres')) or 10}pt'>"
					 f"{escape_html(apres).replace(chr(10), '<br>')}</div>")
		morceaux.append(f"<div class='flux' style='margin-left:{flt(tab.get('x'))}mm;width:{flt(tab.get('w'))}mm'>"
						f"{_tableau_html('tableau_donnees', ctx, None, tab.get('taille'), tab)}{apres}</div>")
		debut = flt(tab.get("y")) + flt(tab.get("h"))
	# Texte d'une règle CSS (pas du HTML) : seuls guillemets et barres obliques inverses sont neutralisés.
	pied = (ctx.get("pied_de_page") or "{0} — {1}".format(
		(ctx.get("etablissement") or {}).get("nom") or "", modele.type_acte or ""))
	from udshed.utils import licence

	if not licence.filigrane_retire():
		pied = "{0} · {1}".format(pied, licence.MENTION)
	# Pied : en bas des pages pleines ; sur la dernière, juste sous le contenu (au plus ~10 px), au lieu d'un grand
	# blanc jusqu'au bas de la feuille (voir pdf_depuis_html, qui masque le pied de marge de la dernière page).
	pied_html = (f"{MARQUE_PIED_FLUX}<div class='pied-flux'>{escape_html(str(pied))} — page "
				 f"{JETON_PAGES} / {JETON_PAGES}</div>")
	morceaux.append(pied_html)
	pied = str(pied).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
	morceaux.insert(0, licence.marques_html())
	return f"""<!DOCTYPE html>{MARQUE_MOTEUR}<html><head><meta charset="utf-8"><style>
@page {{ size: {largeur}mm {hauteur}mm; margin: 10mm 0 10mm 0;
	@bottom-center {{ content: "{pied} — page " counter(page) " / " counter(pages); font-size: 6.5pt; color: #667085; }} }}
@page :first {{ margin-top: 0; }}
.pied-flux {{ margin-top: 2mm; text-align: center; font-size: 6.5pt; color: #667085; page-break-inside: avoid;
	position: relative; z-index: 1; }}
html, body {{ margin: 0; padding: 0; }}
body {{ width: {largeur}mm; font-family: "DejaVu Sans", Arial, sans-serif; font-size: 11pt; color: #1b1f2a; }}
.fond-page {{ position: fixed; left: 0; top: 0; width: {largeur}mm; height: {hauteur}mm; object-fit: cover; z-index: -1; }}
.bloc {{ position: relative; width: {largeur}mm; }}
.flux {{ position: relative; z-index: 1; }}
.bloc {{ z-index: 1; }}
{CSS_COMMUN.format(largeur=largeur, hauteur=hauteur)}
{modele.get("css") or ""}
{licence.css()}
</style></head><body>{''.join(morceaux)}</body></html>"""


def html(modele, student, acte=None, signer=None, params=None):
	"""HTML complet du document (positions absolues en mm, images embarquées).

	`student` est le sujet du document : un Student, ou un Teacher pour un modèle « Enseignant » ;
	None pour un document de liste (PV, résultats…), dont les données viennent de `params["contexte"]`."""
	largeur, hauteur = FORMATS.get(modele.format, FORMATS["A4 portrait"])
	ctx = contexte_pour(modele, student, acte, params)
	enseignant = (modele.get("sujet") or SUJET_ETUDIANT) == SUJET_ENSEIGNANT
	if signer is None:
		signer = bool(acte and acte.signe_electroniquement)
	layout = json.loads(modele.layout or "{}") if isinstance(modele.layout, str) else (modele.layout or {})
	if any(e.get("type") == "tableau_donnees" for e in layout.get("elements") or []):
		return _html_flux(modele, ctx, layout, largeur, hauteur, signer)
	morceaux = []
	if modele.image_fond:
		morceaux.append(f"<img class='fond' src='{data_uri(modele.image_fond)}'>")
	for el in layout.get("elements") or []:
		morceaux.append(_element_html(el, ctx, modele, student, signer, enseignant, _style(el)))
	from udshed.utils import licence

	if not licence.filigrane_retire():
		morceaux.insert(1 if modele.image_fond else 0, licence.marques_html())
		morceaux.append(f"<div class='mention-udshed'>{escape_html(licence.MENTION)}</div>")
	return f"""<!DOCTYPE html>{MARQUE_MOTEUR}<html><head><meta charset="utf-8"><style>
@page {{ size: {largeur}mm {hauteur}mm; margin: 0; }}
html, body {{ margin: 0; padding: 0; }}
body {{ width: {largeur}mm; height: {hauteur}mm; position: relative; overflow: hidden;
	font-family: "DejaVu Sans", Arial, sans-serif; font-size: 11pt; color: #1b1f2a; }}
{CSS_COMMUN.format(largeur=largeur, hauteur=hauteur)}
{modele.get("css") or ""}
{licence.css(une_page=True)}
</style></head><body>{''.join(morceaux)}</body></html>"""


MARQUE_PIED_FLUX = "<!--udshed-pied-flux-->"
# Tout document produit par le moteur des modèles porte cette marque : sa conversion en PDF doit passer par
# pdf_depuis_html (WeasyPrint, pied de page, nombre de pages), jamais par wkhtmltopdf.
MARQUE_MOTEUR = "<!--udshed-moteur-->"
# Nombre de pages, de la largeur d'un nombre courant : remplacé après le premier rendu sans changer la mise en page.
JETON_PAGES = "<span class='nb-pages'>99</span>"


def pdf_depuis_html(document):
	"""HTML du moteur → PDF. Document de liste (pied « en flux ») : un premier rendu compte les pages ; le pied de
	marge de la dernière est alors masqué, et le pied placé juste sous le contenu porte « page n / n »."""
	from weasyprint import HTML

	base = frappe.utils.get_url()
	if MARQUE_PIED_FLUX not in document:
		return HTML(string=document, base_url=base).write_pdf()
	rendu = HTML(string=document, base_url=base).render()
	n = len(rendu.pages)
	if _pied_seul_sur_la_page(rendu.pages[-1]):
		# Le contenu remplit la dernière page : le pied « en flux » ne créerait qu'une page vide de plus ; il est
		# retiré et le pied de marge reste sur toutes les pages.
		debut = document.index(MARQUE_PIED_FLUX)
		fin = document.index("</div>", debut) + len("</div>")
		return HTML(string=document[:debut] + document[fin:], base_url=base).write_pdf()
	document = document.replace(JETON_PAGES, f"<span class='nb-pages'>{n}</span>")
	regle = f"@page :nth({n}) {{ @bottom-center {{ content: none; }} }}"
	return HTML(string=document.replace("</style>", regle + "\n</style>", 1), base_url=base).write_pdf()


def _pied_seul_sur_la_page(page):
	"""Vrai si la page ne porte, dans le flux, que le pied de page (contenu fini juste en bas de la précédente)."""
	pile, classes = [page._page_box], set()
	while pile:
		boite = pile.pop()
		el = getattr(boite, "element", None)
		if el is not None and el.get("class"):
			classes.update(el.get("class").split())
		pile.extend(getattr(boite, "children", None) or [])
	return "pied-flux" in classes and not classes & {"bloc", "flux", "apres", "el"}


def pdf(modele, student, acte=None, signer=None, params=None):
	return pdf_depuis_html(html(modele, student, acte, signer, params))


def modele_par_defaut(type_acte):
	"""Modèle utilisé pour un type de document : celui marqué « par défaut », sinon le premier actif."""
	return (frappe.db.get_value("Modele Acte", {"type_acte": type_acte, "actif": 1, "par_defaut": 1}, "name")
			or frappe.db.get_value("Modele Acte", {"type_acte": type_acte, "actif": 1}, "name", order_by="creation asc"))


# ---------------------------------------------------------------------- #
#  Modèles par défaut (installation)
# ---------------------------------------------------------------------- #
def _t(x, y, w, h, contenu, taille=11, **k):
	return {"type": "texte", "x": x, "y": y, "w": w, "h": h, "contenu": contenu, "taille": taille, **k}


ENTETE_A4 = [
	{"type": "logo", "x": 15, "y": 12, "w": 28, "h": 28},
	_t(48, 14, 150, 9, "{{ etablissement.nom }}", 15, gras=True, couleur="#1f3c88"),
	_t(48, 23, 150, 7, "{{ etablissement.institut }}", 10, couleur="#475467"),
	_t(48, 30, 150, 7, "{{ etablissement.adresse }} {{ etablissement.telephone }}", 9, couleur="#475467"),
	{"type": "cadre", "x": 15, "y": 43, "w": 180, "h": 0.6, "bordure": 0.3, "couleur": "#1f3c88"},
]
PIED_SIGNE_A4 = [
	_t(110, 222, 85, 7, "Fait à {{ acte.lieu }}, le {{ acte.date }}", 10, align="center"),
	_t(110, 230, 85, 7, "{{ signataire.titre }}", 10, gras=True, align="center"),
	{"type": "cachet", "x": 112, "y": 238, "w": 32, "h": 32},
	{"type": "signature", "x": 140, "y": 240, "w": 45, "h": 22},
	_t(110, 265, 85, 7, "{{ signataire.nom }}", 10, align="center"),
	{"type": "qr", "x": 15, "y": 240, "w": 30, "h": 30},
	_t(15, 271, 90, 10, "N° {{ acte.numero }} — authenticité vérifiable par le QR code", 7, couleur="#667085"),
]

MODELES_DEFAUT = [
	{"titre": "Certificat de scolarité", "type_acte": "Certificat de scolarité", "format": "A4 portrait",
	 "libre_service": 1, "condition": "Inscrit pour l'année en cours", "mode_signature": "Électronique",
	 "elements": ENTETE_A4 + [
		 _t(15, 62, 180, 12, "CERTIFICAT DE SCOLARITÉ", 20, gras=True, align="center", couleur="#1f3c88"),
		 _t(15, 76, 180, 7, "Année académique {{ inscription.annee }}", 11, align="center"),
		 _t(25, 100, 160, 80,
			"Je soussigné(e), {{ signataire.titre }} de {{ etablissement.nom }}, certifie que "
			"{{ etudiant.nom_complet }}, {{ etudiant.ne_e }} le {{ etudiant.date_naissance }} à "
			"{{ etudiant.lieu_naissance }}, matricule {{ etudiant.matricule }}, est régulièrement inscrit(e) en "
			"{{ etudiant.niveau }} {{ etudiant.filiere }} au titre de l'année académique {{ inscription.annee }}.\n\n"
			"En foi de quoi le présent certificat lui est délivré pour servir et valoir ce que de droit.", 12),
	 ] + PIED_SIGNE_A4},
	{"titre": "Attestation d'inscription", "type_acte": "Attestation d'inscription", "format": "A4 portrait",
	 "libre_service": 0, "condition": "Inscrit pour l'année en cours", "mode_signature": "Électronique",
	 "elements": ENTETE_A4 + [
		 _t(15, 62, 180, 12, "ATTESTATION D'INSCRIPTION", 20, gras=True, align="center", couleur="#1f3c88"),
		 _t(25, 95, 160, 80,
			"{{ signataire.titre }} de {{ etablissement.nom }} atteste que {{ etudiant.nom_complet }}, matricule "
			"{{ etudiant.matricule }}, est inscrit(e) en {{ etudiant.niveau }} {{ etudiant.filiere }} pour l'année "
			"académique {{ inscription.annee }}.", 12),
	 ] + PIED_SIGNE_A4},
	{"titre": "Carte d'étudiant", "type_acte": "Carte d'étudiant", "format": "Carte (85,6 × 54 mm)",
	 "libre_service": 1, "condition": "Inscrit pour l'année en cours", "mode_signature": "Électronique",
	 "elements": [
		 {"type": "cadre", "x": 0, "y": 0, "w": 85.6, "h": 11, "bordure": 0, "fond": "#1f3c88", "couleur": "#1f3c88"},
		 {"type": "logo", "x": 2, "y": 1.5, "w": 8, "h": 8},
		 _t(11, 1.5, 72, 5, "{{ etablissement.nom }}", 7, gras=True, couleur="#ffffff"),
		 _t(11, 6, 72, 4, "CARTE D'ÉTUDIANT {{ inscription.annee }}", 5.5, couleur="#ffffff"),
		 {"type": "photo", "x": 3, "y": 14, "w": 20, "h": 25},
		 _t(26, 14, 57, 5, "{{ etudiant.nom_complet }}", 7, gras=True),
		 _t(26, 20, 57, 4, "Matricule : {{ etudiant.matricule }}", 6),
		 _t(26, 24.5, 57, 4, "{{ etudiant.niveau }} — {{ etudiant.filiere }}", 6),
		 _t(26, 29, 57, 4, "Né(e) le {{ etudiant.date_naissance }}", 6),
		 {"type": "qr", "x": 66, "y": 34, "w": 17, "h": 17},
		 {"type": "signature", "x": 30, "y": 38, "w": 22, "h": 10},
		 _t(3, 47, 60, 4, "Valable pour l'année {{ inscription.annee }}", 5, couleur="#667085"),
	 ]},
	{"titre": "Relevé de notes", "type_acte": "Relevé de notes", "format": "A4 portrait",
	 "libre_service": 1, "condition": "Résultats publiés", "mode_signature": "Électronique",
	 "elements": ENTETE_A4 + [
		 _t(15, 48, 180, 10, "RELEVÉ DE NOTES", 17, gras=True, align="center", couleur="#1f3c88"),
		 _t(15, 60, 180, 14, "{{ etudiant.nom_complet }} — matricule {{ etudiant.matricule }}\n"
							 "{{ etudiant.filiere }} · {{ etudiant.niveau }}", 10, align="center"),
		 {"type": "tableau_notes", "x": 15, "y": 78, "w": 180, "h": 140, "taille": 7.5},
	 ] + PIED_SIGNE_A4},
	{"titre": "Attestation de réussite", "type_acte": "Attestation de réussite", "format": "A4 portrait",
	 "libre_service": 0, "condition": "Diplômé du cycle", "mode_signature": "Électronique",
	 "elements": ENTETE_A4 + [
		 _t(15, 62, 180, 12, "ATTESTATION DE RÉUSSITE", 20, gras=True, align="center", couleur="#1f3c88"),
		 _t(25, 95, 160, 90,
			"{{ signataire.titre }} de {{ etablissement.nom }} atteste que {{ etudiant.nom_complet }}, "
			"{{ etudiant.ne_e }} le {{ etudiant.date_naissance }} à {{ etudiant.lieu_naissance }}, matricule "
			"{{ etudiant.matricule }}, a obtenu le diplôme de {{ diplome.intitule }}, session {{ diplome.annee }}, "
			"avec la mention {{ diplome.mention }}, par décision du jury du {{ diplome.date_jury }}.\n\n"
			"{% if acquis.phrase %}{{ acquis.phrase }}\n\n{% endif %}"
			"La présente attestation lui est délivrée en attendant la remise du diplôme original.", 12),
	 ] + PIED_SIGNE_A4},
	{"titre": "Diplôme", "type_acte": "Diplôme", "format": "A4 paysage", "libre_service": 0,
	 "condition": "Diplômé du cycle", "mode_signature": "Manuscrite",
	 "elements": [
		 {"type": "cadre", "x": 8, "y": 8, "w": 281, "h": 194, "bordure": 1.2, "couleur": "#1f3c88"},
		 {"type": "logo", "x": 134, "y": 14, "w": 28, "h": 28},
		 _t(20, 44, 257, 10, "{{ etablissement.nom }}", 18, gras=True, align="center", couleur="#1f3c88"),
		 _t(20, 62, 257, 16, "DIPLÔME", 30, gras=True, align="center", couleur="#1f3c88", police="serif"),
		 _t(30, 84, 237, 60,
			"Vu les résultats du jury du {{ diplome.date_jury }}, le diplôme de\n{{ diplome.intitule }}\n"
			"est décerné à {{ etudiant.nom_complet }}, {{ etudiant.ne_e }} le {{ etudiant.date_naissance }} "
			"à {{ etudiant.lieu_naissance }},\navec la mention {{ diplome.mention }}.", 14, align="center", police="serif"),
		 _t(170, 158, 110, 7, "Fait à {{ acte.lieu }}, le {{ acte.date }}", 10, align="center"),
		 _t(170, 166, 110, 7, "{{ signataire.titre }}", 10, gras=True, align="center"),
		 {"type": "qr", "x": 20, "y": 165, "w": 28, "h": 28},
		 _t(52, 186, 110, 6, "N° {{ acte.numero }}", 8, couleur="#667085"),
	 ]},
]


def _grille_notation(y):
	"""Grille d'évaluation du stagiaire (remplie à la main par le tuteur)."""
	criteres = ["Assiduité et ponctualité", "Intégration dans l'équipe", "Initiative et autonomie",
				"Qualité du travail réalisé", "Maîtrise technique", "Communication et comportement"]
	els = [{"type": "cadre", "x": 15, "y": y, "w": 180, "h": 8, "bordure": 0.3, "couleur": "#1f3c88", "fond": "#eef2fb"},
		   _t(17, y + 1.5, 110, 6, "Critère", 9.5, gras=True), _t(130, y + 1.5, 30, 6, "Note / 20", 9.5, gras=True,
																   align="center"),
		   _t(162, y + 1.5, 32, 6, "Observations", 9.5, gras=True, align="center")]
	for i, c in enumerate(criteres):
		yy = y + 8 + i * 9
		els += [{"type": "cadre", "x": 15, "y": yy, "w": 180, "h": 9, "bordure": 0.2, "couleur": "#98a2b3"},
				_t(17, yy + 2, 110, 6, c, 9.5)]
	yy = y + 8 + len(criteres) * 9
	els += [{"type": "cadre", "x": 15, "y": yy, "w": 180, "h": 9, "bordure": 0.3, "couleur": "#1f3c88"},
			_t(17, yy + 2, 110, 6, "NOTE GLOBALE", 10, gras=True)]
	return els


MODELES_DEFAUT += [
	{"titre": "Fiche de mise en stage", "type_acte": "Fiche de mise en stage", "format": "A4 portrait",
	 "libre_service": 1, "condition": "Stage enregistré pour l'année", "mode_signature": "Manuscrite",
	 "elements": ENTETE_A4 + [
		 _t(15, 52, 180, 12, "FICHE DE MISE EN STAGE", 19, gras=True, align="center", couleur="#1f3c88"),
		 _t(15, 65, 180, 7, "Année académique {{ stage.annee or inscription.annee }}", 11, align="center"),
		 _t(20, 80, 170, 34,
			"Étudiant(e) : {{ etudiant.nom_complet }} — matricule {{ etudiant.matricule }}\n"
			"Filière : {{ etudiant.filiere }} · niveau : {{ etudiant.niveau }}\n"
			"Né(e) le {{ etudiant.date_naissance }} à {{ etudiant.lieu_naissance }}", 11),
		 _t(20, 118, 170, 40,
			"Entreprise d'accueil : {{ stage.entreprise }}\nAdresse : {{ stage.adresse }} {{ stage.ville }}\n"
			"Tuteur en entreprise : {{ stage.tuteur }} {{ stage.tuteur_telephone }}\n"
			"Encadrant académique : {{ stage.encadrant }}\nConvention de stage : {{ stage.convention }}", 11),
		 _t(20, 162, 170, 30,
			"Sujet : {{ stage.sujet }}\nPériode : du {{ stage.debut }} au {{ stage.fin }}\n\n"
			"{{ etablissement.nom }} sollicite l'accueil de l'étudiant(e) ci-dessus pour la période indiquée, "
			"dans le cadre de sa formation.", 11),
		 _t(15, 205, 85, 7, "Cachet et signature de l'entreprise", 10, gras=True, align="center"),
		 _t(110, 205, 85, 7, "Fait à {{ acte.lieu }}, le {{ acte.date }}", 10, align="center"),
		 _t(110, 213, 85, 7, "{{ signataire.titre }}", 10, gras=True, align="center"),
		 _t(110, 255, 85, 7, "{{ signataire.nom }}", 10, align="center"),
		 {"type": "qr", "x": 15, "y": 250, "w": 26, "h": 26},
		 _t(44, 268, 90, 8, "N° {{ acte.numero }} — authenticité vérifiable par le QR code", 7, couleur="#667085"),
	 ]},
	{"titre": "Fiche de notation de stage", "type_acte": "Fiche de notation de stage", "format": "A4 portrait",
	 "libre_service": 0, "condition": "Stage enregistré pour l'année", "mode_signature": "Manuscrite",
	 "elements": ENTETE_A4 + [
		 _t(15, 50, 180, 12, "FICHE DE NOTATION DU STAGIAIRE", 18, gras=True, align="center", couleur="#1f3c88"),
		 _t(15, 62, 180, 7, "Année académique {{ stage.annee or inscription.annee }}", 10.5, align="center"),
		 _t(20, 74, 170, 26,
			"Stagiaire : {{ etudiant.nom_complet }} — matricule {{ etudiant.matricule }} — "
			"{{ etudiant.filiere }} {{ etudiant.niveau }}\nEntreprise : {{ stage.entreprise }} — tuteur : {{ stage.tuteur }}\n"
			"Période : du {{ stage.debut }} au {{ stage.fin }} — sujet : {{ stage.sujet }}", 10),
	 ] + _grille_notation(104) + [
		 _t(15, 178, 180, 24, "Appréciation générale du tuteur :", 10, gras=True),
		 {"type": "cadre", "x": 15, "y": 184, "w": 180, "h": 26, "bordure": 0.2, "couleur": "#98a2b3"},
		 _t(15, 218, 85, 7, "Le tuteur en entreprise (cachet et signature)", 9.5, gras=True, align="center"),
		 _t(110, 218, 85, 7, "{{ signataire.titre }}", 9.5, gras=True, align="center"),
		 _t(110, 258, 85, 7, "{{ signataire.nom }}", 10, align="center"),
		 {"type": "qr", "x": 15, "y": 250, "w": 26, "h": 26},
		 _t(44, 268, 90, 8, "N° {{ acte.numero }} — à retourner sous pli fermé au responsable des stages", 7,
			couleur="#667085"),
	 ]},
]


ENTETE_ENS = [
	{"type": "logo", "x": 15, "y": 12, "w": 24, "h": 24},
	_t(44, 13, 125, 8, "{{ etablissement.nom }}", 14, gras=True, couleur="#1f3c88"),
	_t(44, 21, 125, 6, "{{ etablissement.institut }}", 9.5, couleur="#475467"),
	_t(44, 27, 125, 6, "{{ etablissement.adresse }} {{ etablissement.telephone }}", 8.5, couleur="#475467"),
	{"type": "qr", "x": 171, "y": 12, "w": 24, "h": 24},
	{"type": "cadre", "x": 15, "y": 39, "w": 180, "h": 0.6, "bordure": 0.3, "couleur": "#1f3c88"},
]
IDENTITE_ENS = [
	_t(15, 64, 180, 14,
	   "Enseignant : {{ enseignant.nom_complet }}   ·   Statut : {{ enseignant.statut }}\n"
	   "Titre : {{ enseignant.titre }}   ·   Spécialité : {{ enseignant.specialite }}", 10),
]
DEUX_SIGNATURES = [
	_t(15, 228, 180, 7, "Fait à {{ document.lieu }}, le {{ document.date }}", 9.5),
	_t(15, 238, 85, 7, "L'enseignant", 10, gras=True, align="center"),
	_t(110, 238, 85, 7, "{{ signataire.titre }}", 10, gras=True, align="center"),
	{"type": "signature", "x": 130, "y": 246, "w": 45, "h": 20},
	_t(110, 268, 85, 7, "{{ signataire.nom }}", 10, align="center"),
	_t(15, 282, 180, 6, "Document N° {{ document.numero }} — authenticité vérifiable par le QR code", 7, couleur="#667085"),
]


def _tableau(type_, y, h, apres, taille_apres=10):
	return {"type": type_, "x": 15, "y": y, "w": 180, "h": h, "taille": 8, "texte_apres": apres,
			"taille_apres": taille_apres}


MODELES_ENSEIGNANT = [
	{"titre": "Fiche de progression des cours", "type_acte": "Fiche de progression des cours", "sujet": SUJET_ENSEIGNANT,
	 "format": "A4 portrait", "libre_service": 1, "condition": "Aucune", "mode_signature": "Manuscrite",
	 "elements": ENTETE_ENS + [
		 _t(15, 46, 180, 10, "FICHE DE PROGRESSION DES COURS", 16, gras=True, align="center", couleur="#1f3c88"),
		 _t(15, 56, 180, 6, "Année académique {{ annee }} — période {{ periode.libelle }}", 9.5, align="center"),
	 ] + IDENTITE_ENS + [
		 _tableau("tableau_progression", 82, 140,
				  "Heures prévues : {{ progression.heures_prevues }} h   ·   heures faites : {{ progression.heures_faites }} h"
				  "   ·   avancement : {{ progression.avancement }}"),
	 ] + DEUX_SIGNATURES},
	{"titre": "Fiche de règlement des vacations", "type_acte": "Fiche de règlement des vacations",
	 "sujet": SUJET_ENSEIGNANT, "format": "A4 portrait", "libre_service": 1, "condition": "Aucune",
	 "mode_signature": "Manuscrite",
	 "elements": ENTETE_ENS + [
		 _t(15, 46, 180, 10, "FICHE DE RÈGLEMENT DES VACATIONS", 16, gras=True, align="center", couleur="#1f3c88"),
		 _t(15, 56, 180, 6, "Année académique {{ annee }} — période {{ periode.libelle }}", 9.5, align="center"),
	 ] + IDENTITE_ENS + [
		 _tableau("tableau_vacations", 82, 140,
				  "Montant brut : {{ vacations.brut }}   ·   retenue ({{ vacations.taux_retenue }}) : {{ vacations.retenue }}\n"
				  "{% if paiement.etat %}Acompte déduit : {{ vacations.acompte }}\nNET À PAYER : {{ vacations.net_a_payer }} "
				  "(état N° {{ paiement.etat }})\n{% else %}NET À PAYER : {{ vacations.net }}\n{% endif %}"
				  "Arrêté la présente fiche à la somme de {{ vacations.net_lettres }}."),
	 ] + DEUX_SIGNATURES},
	{"titre": "Convention de vacation", "type_acte": "Convention de vacation", "sujet": SUJET_ENSEIGNANT,
	 "format": "A4 portrait", "libre_service": 0, "condition": "Aucune", "mode_signature": "Manuscrite",
	 "elements": ENTETE_ENS + [
		 _t(15, 46, 180, 10, "CONVENTION DE VACATION", 16, gras=True, align="center", couleur="#1f3c88"),
		 _t(15, 56, 180, 6, "N° {{ convention.numero }} — Année académique {{ annee }}", 9.5, align="center"),
		 _t(15, 66, 180, 26,
			"Entre {{ etablissement.nom }}, représenté par {{ signataire.titre }}, d'une part,\n"
			"et {{ enseignant.nom_complet }}, {{ enseignant.titre }}, spécialité {{ enseignant.specialite }}, "
			"ci-après « l'enseignant vacataire », d'autre part,\nil a été convenu ce qui suit.", 10),
		 _t(15, 94, 180, 12,
			"Article 1 — Objet. L'enseignant vacataire assure, au titre de l'année académique {{ annee }}, "
			"les enseignements suivants :", 10),
		 _tableau("tableau_enseignements", 107, 117,
				  "Article 2 — Volume horaire. Le volume convenu est de {{ convention.volume_horaire }} heures.\n"
				  "Article 3 — Rémunération. Chaque heure effectivement assurée est rémunérée au taux de "
				  "{{ convention.taux }}, sur la base de la fiche de règlement des vacations.\n"
				  "Article 4 — Durée. La présente convention court du {{ convention.date_debut }} au {{ convention.date_fin }}.\n"
				  "Article 5 — Obligations. L'enseignant vacataire s'engage à respecter le planning, à assurer les "
				  "évaluations et à remettre les notes dans les délais fixés.", 9.5),
	 ] + DEUX_SIGNATURES},
	{"titre": "Attestation d'enseignement", "type_acte": "Attestation d'enseignement", "sujet": SUJET_ENSEIGNANT,
	 "format": "A4 portrait", "libre_service": 0, "condition": "Aucune", "mode_signature": "Électronique",
	 "elements": [e for e in ENTETE_ENS if e.get("type") != "qr"] + [
		 _t(15, 50, 180, 12, "ATTESTATION D'ENSEIGNEMENT", 18, gras=True, align="center", couleur="#1f3c88"),
		 _t(20, 70, 170, 24,
			"Je soussigné(e), {{ signataire.titre }} de {{ etablissement.nom }}, atteste que "
			"{{ enseignant.nom_complet }} ({{ enseignant.statut }}) a assuré, au titre de l'année académique "
			"{{ annee }} ({{ periode.libelle }}{% if periode.filiere %}, filière {{ periode.filiere }}{% endif %}), "
			"les enseignements suivants :", 11),
		 {**_tableau("tableau_enseignements", 96, 122,
					 "soit un volume total de {{ progression.heures_faites }} heures.\n\n"
					 "En foi de quoi la présente attestation lui est délivrée pour servir et valoir ce que de droit.", 11),
		  "x": 20, "w": 170, "taille": 8.5},
		 _t(110, 222, 85, 7, "Fait à {{ document.lieu }}, le {{ document.date }}", 10, align="center"),
		 _t(110, 230, 85, 7, "{{ signataire.titre }}", 10, gras=True, align="center"),
		 {"type": "cachet", "x": 112, "y": 238, "w": 32, "h": 32},
		 {"type": "signature", "x": 140, "y": 240, "w": 45, "h": 22},
		 _t(110, 265, 85, 7, "{{ signataire.nom }}", 10, align="center"),
		 {"type": "qr", "x": 15, "y": 240, "w": 30, "h": 30},
		 _t(15, 271, 90, 10, "N° {{ document.numero }} — authenticité vérifiable par le QR code", 7, couleur="#667085"),
	 ]},
]


MODELES_ENSEIGNANT.append(
	{"titre": "Attestation de paiement des vacations", "type_acte": "Attestation de paiement des vacations",
	 "sujet": SUJET_ENSEIGNANT, "format": "A4 portrait", "libre_service": 1, "condition": "Aucune",
	 "mode_signature": "Manuscrite",
	 "elements": ENTETE_ENS + [
		 _t(15, 50, 180, 12, "ATTESTATION DE PAIEMENT DES VACATIONS", 17, gras=True, align="center", couleur="#1f3c88"),
		 _t(20, 70, 170, 40,
			"Je soussigné(e), {{ signataire.titre }} de {{ etablissement.nom }}, atteste que "
			"{{ enseignant.nom_complet }} ({{ enseignant.titre }}) a perçu la somme de {{ paiement.verse }} "
			"({{ paiement.verse_lettres }}) au titre des vacations assurées en {{ paiement.periode }} à la "
			"{{ paiement.faculte }} (état de vacation N° {{ paiement.etat }}).", 11),
		 _t(20, 112, 170, 30,
			"Montant brut : {{ vacations.brut }} · retenue à la source : {{ vacations.retenue }} · "
			"acompte déduit : {{ vacations.acompte }}\nNet à payer : {{ vacations.net_a_payer }} · "
			"versé : {{ paiement.verse }} · reste à payer : {{ paiement.reste }}\n"
			"Dernier versement le {{ paiement.dernier_versement }}.\n\n"
			"En foi de quoi la présente attestation lui est délivrée pour servir et valoir ce que de droit.", 10),
	 ] + [e for e in DEUX_SIGNATURES if "L'enseignant" not in str(e.get("contenu", ""))]})


def creer_modeles_defaut():
	"""Crée les modèles absents (installation, migration). Ne modifie jamais un modèle existant."""
	from udshed.utils.documents_defauts import modeles as modeles_documents

	for m in MODELES_DEFAUT + MODELES_ENSEIGNANT + modeles_documents():
		if frappe.db.exists("Modele Acte", m["titre"]):
			continue
		# Premier modèle de son type : il devient le modèle par défaut.
		par_defaut = 0 if frappe.db.exists("Modele Acte", {"type_acte": m["type_acte"], "par_defaut": 1}) else 1
		doc = frappe.get_doc({"doctype": "Modele Acte", "actif": 1, "par_defaut": par_defaut,
							  "signataire_titre": "Le Directeur des affaires académiques", "sujet": SUJET_ETUDIANT,
							  **{k: v for k, v in m.items() if k != "elements"},
							  "layout": json.dumps({"elements": m["elements"]}, ensure_ascii=False)})
		doc.insert(ignore_permissions=True)
