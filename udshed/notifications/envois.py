# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Diagnostic de la délivrance des e-mails (réservé à l'administrateur).

Un e-mail d'udshed peut ne jamais partir pour quatre raisons, que `diagnostic()`
vérifie une à une :
  1. aucun compte d'envoi par défaut (Email Account « Default Outgoing ») ;
  2. planificateur désactivé : la file d'envoi de Frappe n'est plus vidée ;
  3. file bloquée : e-mails « Not Sent » depuis plus de 15 minutes, ou en « Error » ;
  4. refus du serveur d'envoi : notifications tracées « Échec » dans le journal.
`tester(email)` envoie un message immédiatement et renvoie l'erreur du serveur s'il y en a une.
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_to_date, now_datetime

ROLES = {"System Manager"}


def _exiger_admin():
	if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & ROLES):
		frappe.throw(_("Réservé à l'administrateur."), frappe.PermissionError)


def _planificateur_actif():
	from frappe.utils.scheduler import is_scheduler_disabled, is_scheduler_inactive

	try:
		return not (is_scheduler_disabled(verbose=False) or is_scheduler_inactive(verbose=False))
	except TypeError:
		return not (is_scheduler_disabled() or is_scheduler_inactive())


def etat():
	"""Constats sans contrôle de droits (utilisé aussi par la file « À faire » de l'administrateur)."""
	compte = frappe.db.get_value("Email Account", {"default_outgoing": 1, "enable_outgoing": 1},
								 ["name", "email_id"], as_dict=True)
	limite = add_to_date(now_datetime(), minutes=-15)
	bloques = frappe.db.count("Email Queue", {"status": "Not Sent", "creation": ["<", limite]})
	erreurs = frappe.get_all("Email Queue", filters={"status": "Error", "creation": [">", add_days(now_datetime(), -7)]},
							 fields=["name", "error", "creation"], order_by="creation desc", limit=5)
	nb_erreurs = frappe.db.count("Email Queue", {"status": "Error", "creation": [">", add_days(now_datetime(), -7)]})
	echecs = frappe.db.count("Journal Notification", {"canal": "E-mail", "statut": "Échec",
													   "creation": [">", add_days(now_datetime(), -7)]})
	dernier_echec = frappe.db.get_value("Journal Notification", {"canal": "E-mail", "statut": "Échec"},
										["erreur", "creation"], as_dict=True, order_by="creation desc")
	problemes = []
	if not compte:
		problemes.append(_("Aucun compte d'envoi par défaut : créez un « Email Account » avec « Default Outgoing » "
						   "et « Enable Outgoing » cochés."))
	if not _planificateur_actif():
		problemes.append(_("Le planificateur est désactivé : les e-mails en file d'attente, les relances et les "
						   "rappels ne partent pas. Commande : bench --site {0} enable-scheduler.").format(frappe.local.site))
	if bloques:
		problemes.append(_("{0} e-mail(s) attendent dans la file depuis plus de 15 minutes : vérifiez que les "
						   "workers (bench worker) tournent.").format(bloques))
	if nb_erreurs:
		problemes.append(_("{0} e-mail(s) refusés par le serveur d'envoi ces 7 derniers jours.").format(nb_erreurs))
	if echecs:
		problemes.append(_("{0} notification(s) par e-mail en échec ces 7 derniers jours.").format(echecs))
	return {
		"compte": compte, "planificateur": _planificateur_actif(), "file_bloquee": bloques,
		"erreurs": nb_erreurs, "dernieres_erreurs": erreurs, "echecs_journal": echecs,
		"dernier_echec": dernier_echec, "problemes": problemes, "ok": not problemes,
	}


@frappe.whitelist()
def diagnostic():
	_exiger_admin()
	return etat()


@frappe.whitelist(methods=["POST"])
def tester(email=None):
	"""Envoie tout de suite un e-mail de test ; renvoie l'erreur exacte du serveur d'envoi."""
	_exiger_admin()
	email = (email or frappe.db.get_value("User", frappe.session.user, "email") or "").strip()
	if not email or "@" not in email:
		frappe.throw(_("Indiquez une adresse e-mail."))
	try:
		frappe.sendmail(recipients=[email], subject=_("Test d'envoi udshed"), delayed=False,
						template="udshed_notification",
						args={"sujet": _("Test d'envoi udshed"), "destinataire": "",
							  "message": _("Si vous lisez ce message, les e-mails d'udshed partent correctement."),
							  "lien": frappe.utils.get_url("/desk/accueil-udshed")})
	except Exception as e:
		frappe.clear_last_message()
		return {"ok": False, "email": email, "erreur": str(e) or e.__class__.__name__}
	return {"ok": True, "email": email}


@frappe.whitelist(methods=["POST"])
def relancer_file():
	"""Remet en envoi les e-mails en erreur des 7 derniers jours et vide la file tout de suite."""
	_exiger_admin()
	noms = frappe.get_all("Email Queue", filters={"status": "Error", "creation": [">", add_days(now_datetime(), -7)]},
						  pluck="name")
	for nom in noms:
		frappe.db.set_value("Email Queue", nom, {"status": "Not Sent", "retry": 0}, update_modified=False)
	frappe.db.commit()
	from frappe.email.queue import flush

	flush()
	return {"relances": len(noms)}
