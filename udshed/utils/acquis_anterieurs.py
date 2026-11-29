# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Acquis antérieurs : admission directe à un niveau supérieur (sur titre, transfert LMD, validation des acquis).

Règles validées avec l'établissement :
- La commission d'étude de dossier (scolarité) PROPOSE les niveaux reconnus ; le doyen ou le vice-doyen
  VALIDE (ou rejette). Seule une reconnaissance validée compte.
- Un niveau reconnu en entier compte comme validé : ses crédits sont acquis, sans note. La moyenne du cycle
  porte sur les niveaux suivis dans l'établissement (et c'est écrit sur les documents).
- Reconnaissance partielle (transfert) : seules les UE listées sont acquises ; les autres UE du niveau
  deviennent des dettes, ajoutées à l'inscription de l'année et reprises comme les autres dettes.
- Un BTS délivré par l'établissement (jury de diplomation) vaut titre d'accès en Licence 3 : Licence 1 et 2
  de la même filière sont reconnues d'office (source « BTS de l'établissement »).

Prise en compte : udshed/utils/acquis.py (bilan d'un niveau), règle de passage (reregistration.py),
jury de diplomation (diplomation.py), relevé et attestations (actes.py).
"""

import re

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

ROLES_PROPOSITION = {"System Manager", "Registration Manager", "Agent de scolarité"}
ROLES_DECISION = {"System Manager", "Doyen", "Vice-Doyen"}
PREMIERE_ANNEE = "Entrée en première année"
REPRISE = "Reprise de l'historique"  # niveaux suivis dans l'établissement avant Udshed (import d'adoption)
TYPES = ("Admission sur titre", "Transfert LMD", "Validation des acquis", REPRISE)


def type_admission_de(valeur):
	"""Valeur libre (import) -> type officiel, PREMIERE_ANNEE, "" si vide ou None si inconnue."""
	v = _norm(valeur)
	if not v:
		return ""
	for t in TYPES + (PREMIERE_ANNEE,):
		if v == _norm(t):
			return t
	if "premi" in v or v in ("l1", "nouveau", "normal"):
		return PREMIERE_ANNEE
	if "titre" in v or "bts" in v or "dut" in v:
		return "Admission sur titre"
	if "transfert" in v or "mutation" in v:
		return "Transfert LMD"
	if "vae" in v or "vap" in v or "validation" in v:
		return "Validation des acquis"
	if "reprise" in v or "historique" in v or "ancien" in v:
		return REPRISE
	return None


def type_par_defaut(filiere, niveau, reprise=False):
	"""Type d'admission déduit du niveau : première année, sinon admission directe (ou reprise à l'import)."""
	if not niveaux_a_reconnaitre(filiere, niveau):
		return PREMIERE_ANNEE
	return REPRISE if reprise else "Admission sur titre"
PROPOSE, VALIDE, REJETE = "Proposé", "Validé", "Rejeté"
MARQUE_DETTE = "Acquis antérieurs : UE de {0} non reconnue"
DOCTYPE = "Acquis Anterieur"


def _norm(texte):
	return " ".join((texte or "").split()).lower()


def _roles():
	return set(frappe.get_roles())


def _actif():
	return frappe.db.table_exists(DOCTYPE)


# ---------------------------------------------------------------------- #
#  Niveaux
# ---------------------------------------------------------------------- #
def libelle_niveau(filiere, niveau):
	"""Libellé (« Licence 1 ») d'un niveau donné par son libellé ou par le name de sa ligne."""
	if not niveau:
		return ""
	if filiere and frappe.db.exists("Field of study Level", {"parent": filiere, "name": niveau}):
		return frappe.db.get_value("Field of study Level", {"parent": filiere, "name": niveau}, "level") or niveau
	return niveau


@frappe.whitelist()
def niveaux_a_reconnaitre(filiere, niveau_entree):
	"""Niveaux à reconnaître par défaut pour une entrée directe : ceux du même cycle qui précèdent le niveau
	d'entrée ; pour une entrée en Master, toute la Licence de la filière en plus."""
	from udshed.utils.niveaux import cycle_niveau, lignes_filiere

	if not (filiere and niveau_entree and frappe.db.exists("Field of study", filiere)):
		return []
	lignes = lignes_filiere(filiere)
	entree = next((l for l in lignes if _norm(l.level) == _norm(niveau_entree)), None)
	if not entree:
		return []
	cycle = cycle_niveau(entree.level)
	return [l.level for l in lignes if l.level and (
		(cycle_niveau(l.level) == cycle and (l.order or 0) < (entree.order or 0))
		or (cycle == "Master" and cycle_niveau(l.level) == "Licence"))]


def analyser_niveaux(texte, filiere):
	"""« Licence 1, Licence 2 » -> (libellés officiels de la filière, inconnus)."""
	from udshed.utils.niveaux import lignes_filiere

	morceaux = [m.strip() for m in re.split(r"[,;/\n]+", texte or "") if m.strip()]
	if not morceaux:
		return [], []
	connus = {_norm(l.level): l.level for l in lignes_filiere(filiere) if l.level} if filiere else {}
	trouves, inconnus = [], []
	for m in morceaux:
		n = connus.get(_norm(m))
		if not n:
			n = connus.get(_norm(re.sub(r"^l(\d)$", r"licence \1", _norm(m))))
		(trouves if n else inconnus).append(n or m)
	return list(dict.fromkeys(trouves)), inconnus


# ---------------------------------------------------------------------- #
#  Reconnaissances validées
# ---------------------------------------------------------------------- #
def reconnaissances(student):
	"""{(filiere, niveau normalisé): info} des niveaux reconnus (validés) de l'étudiant."""
	res = {}
	if not student:
		return res
	if _actif():
		for d in frappe.get_all(DOCTYPE, filters={"student": student, "statut": VALIDE},
								fields=["name", "filiere", "type_admission", "etablissement_origine", "diplome_origine",
										"niveau_entree"]):
			for n in frappe.get_all("Acquis Anterieur Niveau", filters={"parent": d.name, "parenttype": DOCTYPE},
									fields=["niveau", "reconnaissance", "credits"], order_by="idx"):
				res[(d.filiere, _norm(n.niveau))] = frappe._dict(
					niveau=n.niveau, entiere=n.reconnaissance != "Partielle", credits=flt(n.credits), ues=set(),
					type=d.type_admission, etablissement=d.etablissement_origine or "", diplome=d.diplome_origine or "",
					document=d.name, niveau_entree=d.niveau_entree)
			for u in frappe.get_all("Acquis Anterieur UE", filters={"parent": d.name, "parenttype": DOCTYPE},
									fields=["niveau", "teaching_unit_value"]):
				cle = (d.filiere, _norm(u.niveau))
				if cle in res and u.teaching_unit_value:
					res[cle].ues.add(u.teaching_unit_value)
	for cle, info in _bts_de_l_etablissement(student).items():
		res.setdefault(cle, info)
	return res


def _bts_de_l_etablissement(student):
	"""BTS délivré par l'établissement : Licence 1 et 2 de la même filière reconnues d'office."""
	if not frappe.db.table_exists("Diplome Etudiant"):
		return {}
	dip = frappe.db.get_value("Diplome Etudiant", {"student": student, "cycle": "BTS", "statut": "Délivré"},
							  ["name", "filiere", "intitule"], as_dict=True)
	if not dip or not dip.get("filiere"):
		return {}
	res = {}
	for niveau in ("Licence 1", "Licence 2"):
		if frappe.db.exists("Field of study Level", {"parent": dip.filiere, "level": niveau}):
			res[(dip.filiere, _norm(niveau))] = frappe._dict(
				niveau=niveau, entiere=True, credits=0.0, ues=set(), type="Admission sur titre",
				etablissement=_("l'établissement"), diplome=dip.intitule or "BTS", document=dip.name,
				niveau_entree="Licence 3")
	return res


def reconnaissance_niveau(student, filiere, niveau):
	"""Reconnaissance validée d'un niveau (libellé ou name de ligne), ou None."""
	return reconnaissances(student).get((filiere, _norm(libelle_niveau(filiere, niveau))))


def ue_reconnue(rec, ue):
	"""Vrai si l'UE (Teaching Unit Value) est couverte par la reconnaissance : niveau entier, ou UE listée
	(ou équivalente : même code, remplacement déclaré)."""
	if not rec:
		return False
	if rec.entiere:
		return True
	if not ue:
		return False
	if ue in rec.ues:
		return True
	from udshed.utils.acquis import ues_equivalentes

	return bool(ues_equivalentes(ue) & rec.ues)


def credits_reconnus(student, filiere, niveau, grille_total=0.0):
	rec = reconnaissance_niveau(student, filiere, niveau)
	if not rec:
		return 0.0
	return rec.credits or flt(grille_total) or 60.0


# ---------------------------------------------------------------------- #
#  Contrôles du document
# ---------------------------------------------------------------------- #
def _total_grille(filiere, niveau):
	from udshed.utils.acquis import unites_du_niveau
	from udshed.utils.session_academique import annee_courante_reglages

	annee = annee_courante_reglages()
	total = sum(u["credits"] for u in unites_du_niveau(filiere, niveau, annee) if not u.get("optionnelle")) if annee else 0
	return flt(total) or 60.0


def _credits_ue(ue):
	"""Crédits d'une UE : somme des crédits de ses matières (grille, sinon fiche de la matière)."""
	total = 0.0
	for tu in frappe.get_all("Teaching Unit", filters={"unite_de_valeur": ue}, fields=["name", "credits"]):
		poids = frappe.db.get_value("Course Field of study level item", {"parent": tu.name, "parenttype": "Teaching Unit"},
									"course_poid")
		total += flt(poids) or flt(tu.credits)
	return total


def valider_document(doc):
	"""validate() du DocType Acquis Anterieur."""
	from udshed.utils.niveaux import lignes_filiere

	avant = None if doc.is_new() else doc.get_doc_before_save()
	if not doc.flags.decision:
		# Le statut ne change que par une décision (valider / rejeter / revoir).
		doc.statut = avant.statut if avant else PROPOSE
		if avant and avant.statut != PROPOSE:
			frappe.throw(_("Décision rendue ({0}) : demandez au doyen de « Revoir la décision » avant de modifier "
						   "ces acquis.").format(avant.statut))
	if doc.is_new():
		doc.propose_par = doc.propose_par or frappe.session.user
		doc.propose_le = doc.propose_le or now_datetime()
		if not doc.flags.ignore_permissions:
			from udshed.utils import perimetre

			perimetre.exiger_filiere(doc.filiere)
	s = frappe.db.get_value("Student", doc.student, ["nom", "prenom"], as_dict=True) or {}
	doc.nom_etudiant = " ".join(x for x in [s.get("nom"), s.get("prenom")] if x) or doc.student

	niveaux = {_norm(l.level): l.level for l in lignes_filiere(doc.filiere) if l.level}
	if _norm(doc.niveau_entree) not in niveaux:
		frappe.throw(_("Le niveau d'entrée {0} n'existe pas dans la filière {1}.").format(doc.niveau_entree, doc.filiere))
	vus, partiels = set(), set()
	if not doc.niveaux:
		frappe.throw(_("Indiquez au moins un niveau reconnu."))
	for n in doc.niveaux:
		cle = _norm(n.niveau)
		if cle not in niveaux:
			frappe.throw(_("Ligne {0} : le niveau {1} n'existe pas dans la filière {2}.").format(n.idx, n.niveau, doc.filiere))
		if cle == _norm(doc.niveau_entree):
			frappe.throw(_("Ligne {0} : le niveau d'entrée ({1}) est suivi dans l'établissement, il ne peut pas être "
						   "reconnu.").format(n.idx, n.niveau))
		if cle in vus:
			frappe.throw(_("Le niveau {0} est listé deux fois.").format(n.niveau))
		vus.add(cle)
		if n.reconnaissance == "Partielle":
			partiels.add(cle)
	for u in doc.ues or []:
		if _norm(u.niveau) not in partiels:
			frappe.throw(_("UE ligne {0} : le niveau {1} n'est pas en reconnaissance partielle (une reconnaissance "
						   "entière couvre déjà toutes ses UE).").format(u.idx, u.niveau))
		if not flt(u.credits):
			u.credits = _credits_ue(u.teaching_unit_value)
	for n in doc.niveaux:
		if n.reconnaissance == "Partielle":
			n.credits = sum(flt(u.credits) for u in doc.ues or [] if _norm(u.niveau) == _norm(n.niveau))
			if not any(_norm(u.niveau) == _norm(n.niveau) for u in doc.ues or []):
				frappe.throw(_("Reconnaissance partielle de {0} : listez les UE reconnues.").format(n.niveau))
		elif not flt(n.credits):
			n.credits = _total_grille(doc.filiere, n.niveau)


# ---------------------------------------------------------------------- #
#  Proposition (candidature, inscription, import) et décision
# ---------------------------------------------------------------------- #
def proposer(student, filiere, niveau_entree, type_admission=None, niveaux=None, etablissement=None, diplome=None,
			 candidature=None, observations=None):
	"""Crée la proposition de reconnaissance (statut « Proposé ») et prévient les décideurs. Ne fait rien pour
	une entrée en première année, ou si une proposition (non rejetée) existe déjà. Retourne son nom ou None."""
	if not _actif() or not (student and filiere and niveau_entree):
		return None
	type_admission = type_admission if type_admission in TYPES else None
	if niveaux is None or not list(niveaux):
		niveaux = niveaux_a_reconnaitre(filiere, niveau_entree) if type_admission else []
	niveaux = [n for n in niveaux if _norm(n) != _norm(niveau_entree)]
	if not niveaux:
		return None
	existant = frappe.db.get_value(DOCTYPE, {"student": student, "filiere": filiere, "statut": ["!=", REJETE]}, "name")
	if existant:
		return existant
	doc = frappe.get_doc({
		"doctype": DOCTYPE, "student": student, "filiere": filiere, "niveau_entree": niveau_entree,
		"type_admission": type_admission or "Admission sur titre", "etablissement_origine": etablissement,
		"diplome_origine": diplome, "candidature": candidature, "observations": observations,
		"niveaux": [{"niveau": n, "reconnaissance": "Entière"} for n in niveaux],
	})
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	_prevenir_decideurs(doc)
	return doc.name


def proposer_depuis_candidature(dossier, student):
	niveaux, _inconnus = analyser_niveaux(dossier.get("niveaux_reconnus"), dossier.get("filiere"))
	return proposer(student, dossier.get("filiere"), dossier.get("niveau"), dossier.get("type_admission"),
					niveaux or None, dossier.get("last_establishment"), dossier.get("entry_diploma"),
					candidature=dossier.get("name"), observations=dossier.get("status_comment"))


def proposer_depuis_inscription(ia, student):
	niveaux, _inconnus = analyser_niveaux(ia.get("niveaux_reconnus"), ia.get("filiere"))
	return proposer(student, ia.get("filiere"), ia.get("classe"), ia.get("type_admission"), niveaux or None,
					ia.get("dernier_etablissement"), ia.get("diplome_entree"))


def _prevenir_decideurs(doc):
	try:
		from udshed.notifications import emettre
		from udshed.utils import perimetre

		destinataires = set()
		for role in ("Doyen", "Vice-Doyen"):
			for user in frappe.get_all("Has Role", filters={"role": role, "parenttype": "User"}, pluck="parent"):
				if perimetre.autorisee(doc.filiere, user=user):
					destinataires.add(user)
		if destinataires:
			emettre("acquis_anterieurs", sorted(destinataires),
					_("Acquis antérieurs à valider : {0}").format(doc.nom_etudiant),
					_("{0} entre en {1} ({2}). Niveaux proposés : {3}.").format(
						doc.nom_etudiant, doc.niveau_entree, doc.type_admission,
						", ".join(n.niveau for n in doc.niveaux)),
					reference=(DOCTYPE, doc.name), cle=f"acquis:{doc.name}")
	except Exception:
		frappe.log_error(frappe.get_traceback(), "Acquis antérieurs : notification")


def _decider(name, statut, motif=None):
	if frappe.session.user != "Administrator" and not (_roles() & ROLES_DECISION):
		frappe.throw(_("La reconnaissance des acquis est décidée par le doyen ou le vice-doyen."), frappe.PermissionError)
	doc = frappe.get_doc(DOCTYPE, name)
	from udshed.utils import perimetre

	perimetre.exiger_filiere(doc.filiere)
	doc.flags.decision = True
	doc.statut, doc.decide_par, doc.decide_le, doc.motif_decision = statut, frappe.session.user, now_datetime(), motif
	doc.save(ignore_permissions=True)
	return doc


@frappe.whitelist(methods=["POST"])
def valider(name, motif=None):
	doc = _decider(name, VALIDE, motif)
	ajoutees = ajouter_dettes(doc)
	doc.add_comment("Comment", _("Acquis antérieurs validés par {0}{1}").format(
		frappe.utils.get_fullname(), f" : {motif}" if motif else ""))
	return {"statut": doc.statut, "dettes": ajoutees}


@frappe.whitelist(methods=["POST"])
def valider_selection(names, motif=None):
	"""Validation groupée (liste) : utile après l'import d'adoption (reprise de l'historique)."""
	names = frappe.parse_json(names) if isinstance(names, str) else names
	bilan = {"valides": 0, "erreurs": []}
	for name in names or []:
		frappe.db.savepoint("acquis_selection")
		try:
			if frappe.db.get_value(DOCTYPE, name, "statut") != PROPOSE:
				continue
			valider(name, motif)
			bilan["valides"] += 1
		except frappe.PermissionError:
			raise
		except Exception as e:
			frappe.db.rollback(save_point="acquis_selection")
			frappe.clear_messages()
			bilan["erreurs"].append(f"{name} : {frappe.utils.strip_html(str(e))}")
	return bilan


@frappe.whitelist(methods=["POST"])
def rejeter(name, motif):
	if not (motif or "").strip():
		frappe.throw(_("Le motif du rejet est obligatoire."))
	doc = _decider(name, REJETE, motif)
	retirer_dettes(doc)
	return {"statut": doc.statut}


@frappe.whitelist(methods=["POST"])
def revoir(name, motif):
	"""Repasse en proposition (pour corriger) ; les dettes ajoutées sans résultat sont retirées."""
	if not (motif or "").strip():
		frappe.throw(_("Le motif est obligatoire."))
	doc = _decider(name, PROPOSE, motif)
	retirer_dettes(doc)
	return {"statut": doc.statut}


# ---------------------------------------------------------------------- #
#  Dettes d'une reconnaissance partielle
# ---------------------------------------------------------------------- #
def _inscription_courante(student):
	r = frappe.db.sql("""select name from `tabAcademic Reregistration` where student = %s
		order by academic_year desc, creation desc limit 1""", student)
	return r[0][0] if r else None


def dettes_de_reconnaissance(student, filiere, annee):
	"""Matières (grille de `annee`) des niveaux reconnus partiellement dont l'UE n'est pas reconnue et pas
	encore validée : [{teaching_unit, intitule, semestre, credits, niveau}]."""
	from udshed.utils.acquis import matieres_acquises, statut_unite, unites_du_niveau

	acquises = None
	res = []
	for (fil, _cle), rec in reconnaissances(student).items():
		if fil != filiere or rec.entiere:
			continue
		for u in unites_du_niveau(filiere, rec.niveau, annee):
			if u.get("optionnelle") or (u["unite"] and ue_reconnue(rec, u["unite"])):
				continue
			if acquises is None:
				acquises = matieres_acquises(student)
			if statut_unite(student, u, annee, filiere, rec.niveau, acquises)[0]:
				continue
			res += [{**m, "niveau": rec.niveau} for m in u["matieres"]]
	return res


def ajouter_dettes(doc):
	"""Ajoute à l'inscription de l'année les matières des UE non reconnues (niveaux partiels)."""
	if not any(n.reconnaissance == "Partielle" for n in doc.niveaux):
		return []
	nom = _inscription_courante(doc.student)
	if not nom:
		return []
	ar = frappe.get_doc("Academic Reregistration", nom)
	deja = {c.teaching_unit for c in ar.cours_inscrits}
	ajoutees = []
	for m in dettes_de_reconnaissance(doc.student, doc.filiere, ar.academic_year):
		if m["teaching_unit"] in deja:
			continue
		deja.add(m["teaching_unit"])
		ar.append("cours_inscrits", {
			"teaching_unit": m["teaching_unit"], "intitule": m.get("intitule"),
			"semestre": m.get("semestre") if m.get("semestre") in ("Semestre 1", "Semestre 2") else None,
			"credits": cint(m.get("credits")), "inscrire": 1, "est_obligatoire": 1, "statut": "Inscrit",
			"source": "dette", "verrouille": 1, "motif": MARQUE_DETTE.format(m["niveau"]),
		})
		ajoutees.append(f"{m['niveau']} : {m.get('intitule') or m['teaching_unit']}")
	if ajoutees:
		ar.flags.ignore_validate = True
		ar.flags.ignore_mandatory = True
		ar.save(ignore_permissions=True)
	doc.db_set("dettes_ajoutees", "\n".join(ajoutees))
	return ajoutees


def retirer_dettes(doc):
	"""Retire les dettes ajoutées par la reconnaissance qui n'ont pas encore de résultat."""
	nom = _inscription_courante(doc.student)
	if not nom:
		return
	ar = frappe.get_doc("Academic Reregistration", nom)
	garder = [c for c in ar.cours_inscrits if not ((c.motif or "").startswith(MARQUE_DETTE.split("{")[0]) and not
				frappe.db.exists("Resultat Academique", {"student": doc.student, "teaching_unit": c.teaching_unit}))]
	if len(garder) != len(ar.cours_inscrits):
		ar.set("cours_inscrits", [c.as_dict() for c in garder])
		ar.flags.ignore_validate = True
		ar.flags.ignore_mandatory = True
		ar.save(ignore_permissions=True)
	doc.db_set("dettes_ajoutees", "")


# ---------------------------------------------------------------------- #
#  Documents (relevé, attestation)
# ---------------------------------------------------------------------- #
def lignes_releve(student):
	"""Lignes du relevé de notes pour les niveaux reconnus (avant les semestres suivis)."""
	lignes = []
	for rec in sorted(reconnaissances(student).values(), key=lambda r: r.niveau):
		origine = " — ".join(x for x in [rec.diplome, rec.etablissement] if x)
		libelle = (_("Niveau suivi dans l'établissement avant la mise en service de l'application") if rec.type == REPRISE
				   else _("Acquis antérieurs ({0}){1}").format(rec.type, f" : {origine}" if origine else ""))
		lignes.append({"code": rec.niveau,
					   "intitule": libelle + ("" if rec.entiere else _(" — reconnaissance partielle")),
					   "credits": f"{rec.credits:g}" if rec.credits else "", "note": "",
					   "grade": _("Reconnu"), "_gras": True})
	return lignes


def phrase(student):
	"""Mention pour les attestations et diplômes, vide sans acquis antérieurs."""
	recs = sorted((r for r in reconnaissances(student).values() if r.type != REPRISE), key=lambda r: r.niveau)
	if not recs:
		return ""
	r0 = recs[0]
	origine = " — ".join(x for x in [r0.diplome, r0.etablissement] if x)
	return _("Admis(e) en {0} ({1}{2}) : {3} reconnu(s) au titre des acquis antérieurs. La moyenne porte sur les "
			 "niveaux suivis dans l'établissement.").format(
		r0.niveau_entree, r0.type.lower(), f", {origine}" if origine else "", ", ".join(r.niveau for r in recs))
