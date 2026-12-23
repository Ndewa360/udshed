# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Commandes bench de la licence d'Udshed.

Développement (clé secrète de développement dans ~/.config/udshed/cle_developpement.pem,
ou chemin dans la variable UDSHED_CLE_DEV) :

	bench --site udm.localhost udshed-licence-dev
	bench --site udm.localhost udshed-licence-dev --modules admission,planning
	bench --site udm.localhost udshed-licence-etat

Propriétaire d'Udshed (production) :

	bench udshed-licence-generer-cles --type production --dossier ~/udshed-cles
	bench udshed-licence-signer --cle-secrete ~/udshed-cles/udshed_production.pem \\
		--client "Université X" --domaines scolarite.univ-x.cm --modules tous --echeance 2027-12-31
	bench --site scolarite.univ-x.cm udshed-licence-installer "UDSHED1.…"
"""

import datetime
import os

import click

from frappe.commands import get_site, pass_context


def _connecter(context):
	import frappe

	site = get_site(context)
	frappe.init(site=site)
	frappe.connect()
	return site


def _afficher_etat(e):
	click.echo(f"État       : {e.statut}" + (f" ({e.cause})" if e.cause else ""))
	if e.raison:
		click.echo(f"Raison     : {e.raison}")
	if e.client:
		click.echo(f"Client     : {e.client} — {e.type} — n° {e.numero}")
		click.echo(f"Domaines   : {', '.join(e.domaines)}")
	click.echo(f"Échéance   : {e.echeance or 'illimitée'}" + (f" — lecture seule le {e.fin_grace}" if e.fin_grace else ""))
	click.echo(f"Modules    : {', '.join(e.modules) or 'aucun'} (+ socle)")
	if e.message:
		click.echo(f"Message    : {e.message}")


def _modules(valeur):
	from udshed.modules import normaliser, prerequis_manquants

	codes = normaliser(valeur or "tous")
	manquants = prerequis_manquants(codes)
	if manquants:
		detail = "; ".join(f"{m} demande {', '.join(p)}" for m, p in manquants.items())
		click.secho(f"Attention : prérequis absents ({detail}) — ces modules resteront inactifs.", fg="yellow")
	return codes


@click.command("udshed-licence-dev")
@click.option("--modules", default="tous", show_default=True,
			  help="Modules à activer, séparés par des virgules (admission,planning,finances,stages,partenariats,pilotage).")
@click.option("--jours", type=int, default=365, show_default=True, help="Durée de validité (0 = illimitée).")
@click.option("--cle-secrete", default=None, help="Clé secrète de développement (PEM). Par défaut : UDSHED_CLE_DEV "
			  "ou ~/.config/udshed/cle_developpement.pem.")
@pass_context
def licence_dev(context, modules, jours, cle_secrete):
	"""Installe une licence de développement sur un site local (*.localhost)."""
	import frappe

	from udshed import licence
	from udshed.licence import signature
	from udshed.licence.verification import CleInvalide, est_hote_developpement

	codes = _modules(modules)
	site = _connecter(context)
	try:
		if not est_hote_developpement(site):
			raise click.ClickException("Une licence de développement ne vaut que sur un site local (*.localhost).")
		chemin = os.path.expanduser(cle_secrete) if cle_secrete else signature.chemin_cle_dev()
		if not os.path.exists(chemin):
			raise click.ClickException(f"Clé secrète de développement introuvable : {chemin}. Demandez-la à "
									   "l'équipe, ou indiquez-la avec --cle-secrete / UDSHED_CLE_DEV.")
		from frappe.utils import getdate

		echeance = getdate() + datetime.timedelta(days=jours) if jours else None
		cle = signature.signer(signature.charger_secrete(chemin), client=f"Développement ({site})", domaines=[site],
							   modules=codes, type_cle="developpement", echeance=echeance)
		try:
			e = licence.installer(cle)
		except CleInvalide as ex:
			raise click.ClickException(f"Clé refusée : {ex}") from ex
		frappe.db.commit()
		click.secho("Licence de développement installée.", fg="green")
		_afficher_etat(e)
	finally:
		frappe.destroy()


@click.command("udshed-licence-installer")
@click.argument("cle")
@click.option("--centre", default=None,
			  help="Adresse du centre de licences (udshed_admin) où relever chaque nuit la licence courante.")
@pass_context
def licence_installer(context, cle, centre):
	"""Vérifie puis installe une clé de licence sur le site."""
	import frappe

	from udshed import licence
	from udshed.licence.verification import CleInvalide

	_connecter(context)
	try:
		try:
			e = licence.installer(cle)
		except CleInvalide as ex:
			raise click.ClickException(f"Clé refusée : {ex}") from ex
		if centre is not None:
			frappe.db.set_single_value(licence.DOCTYPE, "centre_licences", centre.strip().rstrip("/") or None)
		frappe.db.commit()
		click.secho("Licence installée.", fg="green")
		if centre:
			click.echo(f"Centre de licences : {centre}")
		_afficher_etat(e)
	finally:
		frappe.destroy()


@click.command("udshed-licence-etat")
@pass_context
def licence_etat(context):
	"""Affiche l'état de la licence du site."""
	import frappe

	from udshed import licence

	_connecter(context)
	try:
		licence.invalider()
		_afficher_etat(licence.etat())
	finally:
		frappe.destroy()


@click.command("udshed-licence-generer-cles")
@click.option("--type", "type_cle", type=click.Choice(["production", "developpement"]), required=True)
@click.option("--dossier", required=True, help="Dossier où écrire la clé secrète (hors du dépôt, jamais partagé "
			  "pour la production).")
def licence_generer_cles(type_cle, dossier):
	"""Génère une paire de clés Ed25519 et affiche la clé publique à placer dans
	udshed/licence/verification.py (CLES_PUBLIQUES)."""
	from udshed.licence import signature

	dossier = os.path.abspath(os.path.expanduser(dossier))
	os.makedirs(dossier, mode=0o700, exist_ok=True)
	chemin = os.path.join(dossier, f"udshed_{type_cle}.pem")
	if os.path.exists(chemin):
		raise click.ClickException(f"{chemin} existe déjà : il ne sera pas écrasé.")
	pem, publique = signature.generer_paire()
	fd = os.open(chemin, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
	with os.fdopen(fd, "wb") as f:
		f.write(pem)
	click.secho(f"Clé secrète écrite : {chemin} (droits 600).", fg="green")
	if type_cle == "production":
		click.echo("Gardez-la hors de tout dépôt et de tout serveur client ; faites-en une copie de secours hors ligne.")
	click.echo("Clé publique, à placer dans udshed/licence/verification.py :")
	click.echo(f'\t"{type_cle}": "{publique}",')


@click.command("udshed-licence-signer")
@click.option("--cle-secrete", required=True, help="Fichier PEM de la clé secrète.")
@click.option("--client", required=True)
@click.option("--domaines", required=True, help="Domaines séparés par des virgules ; « *.univ-x.cm » accepté.")
@click.option("--modules", default="tous", show_default=True)
@click.option("--echeance", default=None, help="AAAA-MM-JJ ; sans échéance, la licence est illimitée.")
@click.option("--type", "type_cle", type=click.Choice(["production", "developpement"]), default="production",
			  show_default=True)
@click.option("--numero", default=None, help="Numéro de suivi (généré sinon).")
@click.option("--sans-filigrane", is_flag=True, default=False, help="Retire la marque Udshed des documents.")
def licence_signer(cle_secrete, client, domaines, modules, echeance, type_cle, numero, sans_filigrane):
	"""Signe une licence et affiche la clé à transmettre au client."""
	from udshed.licence import signature
	from udshed.licence.verification import lire

	if echeance:
		try:
			datetime.date.fromisoformat(echeance)
		except ValueError as ex:
			raise click.ClickException("Échéance attendue au format AAAA-MM-JJ.") from ex
	secrete = signature.charger_secrete(cle_secrete)
	cle = signature.signer(secrete, client=client, domaines=domaines, modules=_modules(modules), type_cle=type_cle,
						   echeance=echeance, numero=numero, sans_filigrane=sans_filigrane)
	publique = {type_cle: signature.publique_de(secrete)}
	contenu = lire(cle, cles_publiques=publique)
	from udshed.licence.verification import CLES_PUBLIQUES

	if CLES_PUBLIQUES.get(type_cle) != publique[type_cle]:
		click.secho(f"Attention : cette clé secrète ne correspond pas à la clé publique de {type_cle} de cette "
					"version d'Udshed ; les sites clients refuseront la licence.", fg="yellow", err=True)
	click.echo(cle)
	click.echo(f"\nNuméro {contenu['numero']} — {contenu['client']} — modules : {', '.join(contenu['modules'])} — "
			   f"échéance : {contenu['echeance'] or 'illimitée'}", err=True)


@click.command("udshed-indicateurs")
@click.option("--cle-secrete", required=True, help="Fichier PEM de la clé secrète du propriétaire.")
@click.option("--url", required=True, help="Adresse du site client, par exemple https://scolarite.univ-x.cm")
@click.option("--site", default=None, help="Nom du site Frappe s'il diffère de l'hôte de l'adresse.")
def indicateurs(cle_secrete, url, site):
	"""Interroge un site client et affiche ses indicateurs agrégés (côté propriétaire)."""
	import json
	from urllib.parse import urlparse

	import requests

	from udshed.licence import signature
	from udshed.licence.indicateurs import signer_demande

	hote = site or urlparse(url).hostname
	params = signer_demande(signature.charger_secrete(cle_secrete), hote)
	# --site : le site est désigné par l'en-tête Host (adresse IP, tunnel, réseau interne…).
	entetes = {"Host": site} if site else {}
	r = requests.get(url.rstrip("/") + "/api/method/udshed.licence.indicateurs.lire", params=params,
					 headers=entetes, timeout=30)
	if not r.ok:
		raise click.ClickException(f"Réponse {r.status_code} : {r.text[:300]}")
	click.echo(json.dumps(r.json().get("message"), ensure_ascii=False, indent=2))


@click.command("udshed-planning-hors-planning")
@pass_context
def planning_hors_planning(context):
	"""Séances hors du planning horaire de leur classe (après un changement de planning d'un niveau), par
	classe. Lecture seule : le réalignement se fait dans Gestion des niveaux (bouton « Réaligner »)."""
	import frappe

	_connecter(context)
	try:
		from udshed.utils import realignement

		lignes = realignement.diagnostic()
		if not lignes:
			click.secho("Aucune séance hors planning.", fg="green")
			return
		for ligne in lignes:
			click.echo(f"{ligne['classe']} (planning « {ligne['calendrier']} ») : {ligne['a_venir']} à venir, "
					   f"{ligne['passees']} passée(s)")
		total = sum(ligne["a_venir"] for ligne in lignes)
		click.secho(f"{total} séance(s) à venir à réaligner (Gestion des niveaux > Réaligner).",
					fg="yellow" if total else "green")
	finally:
		frappe.destroy()


commands = [licence_dev, licence_installer, licence_etat, licence_generer_cles, licence_signer, indicateurs,
			planning_hors_planning]
