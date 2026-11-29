// Éditeur visuel des modèles de documents (actes des étudiants, documents des enseignants, et
// documents de liste : PV, résultats, fiches d'examen, concours, fiches de scolarité, reçus, planning).
// La page dessine le document à l'échelle (positions en mm) ; chaque élément
// se déplace, se redimensionne et se règle dans le panneau de propriétés.
// Le rendu final (PDF) est fait côté serveur : udshed/utils/actes.py.
frappe.pages["editeur-modele-acte"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Éditeur de modèles de documents"), single_column: true });
	new EditeurActe(page);
};

const FORMATS = {
	"A4 portrait": [210, 297], "A4 paysage": [297, 210], "A5 paysage": [210, 148], "Carte (85,6 × 54 mm)": [85.6, 54],
	"A3 portrait": [297, 420], "A3 paysage": [420, 297],
};
// Documents de liste (PV, résultats, fiches, concours, scolarité, reçus, planning) : utils/documents.py.
const SUJETS_LISTE = ["Examens et résultats", "Concours", "Scolarité", "Finances", "Planning"];
const TABLEAU_DONNEES = ["tableau_donnees", __("Tableau de données"), { w: 180, h: 80, taille: 8 }];
const OUTILS_COMMUNS = [
	["texte", __("Texte"), { w: 120, h: 10, contenu: __("Nouveau texte"), taille: 11 }],
	["logo", __("Logo"), { w: 25, h: 25 }],
	["image", __("Image"), { w: 40, h: 30 }],
	["qr", __("QR code"), { w: 28, h: 28 }],
	["signature", __("Signature"), { w: 45, h: 22 }],
	["cachet", __("Cachet"), { w: 32, h: 32 }],
	["cadre", __("Cadre / ligne"), { w: 120, h: 30, bordure: 0.5, couleur: "#1f3c88" }],
];
// Éléments propres au sujet du modèle (documents d'étudiant ou d'enseignant).
const OUTILS_SUJET = {
	"Étudiant": [
		["photo", __("Photo étudiant"), { w: 25, h: 32 }],
		["tableau_notes", __("Tableau des notes"), { w: 180, h: 120, taille: 8 }],
	],
	"Enseignant": [
		["tableau_progression", __("Tableau de progression"), { w: 180, h: 120, taille: 8 }],
		["tableau_vacations", __("Tableau des vacations"), { w: 180, h: 110, taille: 8 }],
		["tableau_enseignements", __("Tableau des enseignements"), { w: 180, h: 60, taille: 8 }],
	],
	"Examens et résultats": [TABLEAU_DONNEES],
	"Concours": [TABLEAU_DONNEES],
	"Scolarité": [["photo", __("Photo"), { w: 25, h: 32 }], TABLEAU_DONNEES],
	"Finances": [TABLEAU_DONNEES],
	"Planning": [TABLEAU_DONNEES],
};
const NOMS_ELEMENTS = {
	photo: __("Photo"), qr: "QR", image: __("Image"), logo: __("Logo"), signature: __("Signature"), cachet: __("Cachet"),
	tableau_notes: __("Tableau des notes"), tableau_progression: __("Tableau de progression"),
	tableau_vacations: __("Tableau des vacations"), tableau_enseignements: __("Tableau des enseignements"),
	tableau_donnees: __("Tableau de données"),
};

class EditeurActe {
	constructor(page) {
		this.page = page;
		this.echelle = 3; // pixels par mm à l'écran
		this.elements = [];
		this.selection = null;
		this.modele = (frappe.route_options && frappe.route_options.modele) || new URLSearchParams(location.search).get("modele");
		frappe.route_options = null;
		this.construire();
		if (this.modele) this.charger(this.modele);
		else this.choisirModele();
	}

	construire() {
		const p = this.page;
		p.set_primary_action(__("Enregistrer"), () => this.enregistrer());
		p.add_button(__("Aperçu PDF"), () => this.apercu());
		p.add_button(__("Ouvrir un autre modèle"), () => this.choisirModele());
		// Couleurs et mise en forme (CSS) : design d'origine par défaut (cartes par type de cours, pastilles…).
		p.add_button(__("Style (couleurs)"), () => this.editerStyle());
		// Point de départ Word (variables {{ … }}) à retoucher puis déposer sur le modèle.
		p.add_button(__("Modèle Word"), () => {
			if (this.modele) open_url_post("/api/method/udshed.api.documents_enseignant.modele_vierge", { modele: this.modele }, true);
		});
		$(`<style>
			.ea { display: grid; grid-template-columns: 190px 1fr 280px; gap: 12px; align-items: start; }
			.ea-outils button { display: block; width: 100%; margin-bottom: 6px; text-align: left; }
			.ea-zone { overflow: auto; background: var(--control-bg); border-radius: 8px; padding: 18px; min-height: 70vh; }
			.ea-page { position: relative; background: #fff; margin: 0 auto; box-shadow: 0 4px 18px rgba(0,0,0,.12);
				background-size: cover; user-select: none; }
			.ea-el { position: absolute; box-sizing: border-box; cursor: move; overflow: hidden; color: #1b1f2a;
				outline: 1px dashed rgba(31,60,136,.35); line-height: 1.3; white-space: pre-wrap; }
			.ea-el.sel { outline: 2px solid #1f6feb; z-index: 999; }
			.ea-el .ea-poignee { position: absolute; right: 0; bottom: 0; width: 10px; height: 10px; background: #1f6feb; cursor: nwse-resize; }
			.ea-ph { display: flex; align-items: center; justify-content: center; color: #667085; font-size: 11px;
				background: repeating-linear-gradient(45deg,#f2f4f7,#f2f4f7 6px,#e4e7ec 6px,#e4e7ec 12px); width: 100%; height: 100%; }
			.ea-el img { width: 100%; height: 100%; object-fit: contain; pointer-events: none; }
			.ea-props .form-group { margin-bottom: 8px; }
			.ea-vars { max-height: 220px; overflow: auto; font-size: 12px; }
			.ea-vars a { display: block; padding: 2px 0; }
			@media (max-width: 1100px) { .ea { grid-template-columns: 1fr; } }
		</style>`).appendTo(p.main);
		this.$racine = $(`<div class="ea">
			<div class="ea-outils"><div class="text-muted small mb-2">${__("Ajouter")}</div></div>
			<div class="ea-zone"><div class="ea-page"></div></div>
			<div class="ea-props"><div class="text-muted">${__("Sélectionnez un élément pour le régler.")}</div></div>
		</div>`).appendTo(p.main);
		this.$boutons = $(`<div class="ea-boutons"></div>`).appendTo(this.$racine.find(".ea-outils"));
		this.afficherOutils("Étudiant");
		$(`<div class="text-muted small mt-3">${__("Astuce : flèches du clavier pour déplacer (Maj = 5 mm), Suppr pour effacer.")}</div>`)
			.appendTo(this.$racine.find(".ea-outils"));
		this.$page = this.$racine.find(".ea-page");
		$(document).on("keydown.editeur_acte", (e) => this.clavier(e));
	}

	afficherOutils(sujet) {
		this.$boutons.empty();
		OUTILS_COMMUNS.concat(OUTILS_SUJET[sujet] || OUTILS_SUJET["Étudiant"]).forEach(([type, libelle, defaut]) => {
			$(`<button class="btn btn-default btn-sm">${libelle}</button>`)
				.on("click", () => this.ajouter(type, defaut))
				.appendTo(this.$boutons);
		});
	}

	choisirModele() {
		const d = new frappe.ui.Dialog({
			title: __("Modèle à dessiner"),
			fields: [{ fieldtype: "Link", options: "Modele Acte", fieldname: "modele", label: __("Modèle"), reqd: 1 }],
			primary_action: (v) => { d.hide(); this.charger(v.modele); },
		});
		d.show();
	}

	charger(nom) {
		frappe.db.get_doc("Modele Acte", nom).then((doc) => {
			this.doc = doc;
			this.modele = nom;
			this.page.set_title(__("Modèle : {0}", [nom]));
			this.afficherOutils(doc.sujet || "Étudiant");
			frappe.call("udshed.api.actes.variables_modele", { modele: nom }).then((r) => {
				this.variables = r.message || [];
				this.proprietes();
			});
			this.sources = {};
			if (SUJETS_LISTE.includes(doc.sujet)) {
				frappe.call("udshed.api.actes.sources_modele", { modele: nom }).then((r) => {
					this.sources = r.message || {};
					this.rendre();
				});
				this.page.set_indicator(__("Document sur plusieurs pages : le tableau de données s'étend ; ce qui est dessiné dessous le suit."), "blue");
			} else {
				this.page.clear_indicator();
			}
			const [l, h] = FORMATS[doc.format] || FORMATS["A4 portrait"];
			this.echelle = l < 100 ? 7 : 3;
			this.largeur = l; this.hauteur = h;
			this.$page.css({ width: l * this.echelle, height: h * this.echelle,
				backgroundImage: doc.image_fond ? `url("${doc.image_fond}")` : "none" });
			let layout = {};
			try { layout = JSON.parse(doc.layout || "{}"); } catch (e) { layout = {}; }
			this.elements = (layout.elements || []).map((el, i) => ({ id: "e" + i + Date.now(), ...el }));
			this.selection = null;
			this.rendre();
		});
	}

	px(mm) { return mm * this.echelle; }
	mm(px) { return Math.round((px / this.echelle) * 10) / 10; }

	ajouter(type, defaut) {
		if (!this.doc) return frappe.msgprint(__("Ouvrez d'abord un modèle."));
		const el = { id: "e" + Date.now(), type, x: 10, y: 10, ...JSON.parse(JSON.stringify(defaut)) };
		this.elements.push(el);
		this.selection = el.id;
		this.rendre();
		if (type === "image") this.televerser(el);
	}

	rendre() {
		this.$page.empty();
		// Filigrane Udshed : présent sur tous les documents (retiré seulement avec une clé d'activation).
		this.$page.append(`<img src="/assets/udshed/images/logo1.png" alt="" style="position:absolute;left:50%;top:50%;width:45%;transform:translate(-50%,-50%);opacity:.08;z-index:1000;pointer-events:none">
			<div style="position:absolute;left:0;right:0;bottom:4px;text-align:center;font-size:10px;color:#667085;z-index:1000;pointer-events:none">${__("Document généré par Udshed — contact@ndewa-360.com")}</div>`);
		this.elements.forEach((el) => {
			const $el = $(`<div class="ea-el" data-id="${el.id}"></div>`).css({
				left: this.px(el.x), top: this.px(el.y), width: this.px(el.w), height: this.px(el.h),
				fontSize: (el.taille || 11) * this.echelle * 0.3528 + "px", fontWeight: el.gras ? 700 : 400,
				fontStyle: el.italique ? "italic" : "normal", textAlign: el.align || "left", color: el.couleur || "",
				fontFamily: el.police || "",
			});
			if (el.id === this.selection) $el.addClass("sel");
			if (el.type === "texte") $el.text(el.contenu || "");
			else if (el.type === "cadre") $el.css({ border: `${(el.bordure ?? 0.5) * this.echelle}px solid ${el.couleur || "#1f3c88"}`,
				background: el.fond || "transparent", borderRadius: (el.arrondi || 0) * this.echelle });
			else if (el.type === "image" && el.src) $el.append(`<img src="${el.src}">`);
			else if (el.type === "logo" && frappe.boot.app_logo_url) $el.append(`<img src="${frappe.boot.app_logo_url}">`);
			else if (el.type === "signature" && this.doc.image_signature) $el.append(`<img src="${this.doc.image_signature}">`);
			else if (el.type === "cachet" && this.doc.image_cachet) $el.append(`<img src="${this.doc.image_cachet}">`);
			else if (el.type === "tableau_donnees") $el.append(this.apercuTableau(el));
			else {
				$el.append(`<div class="ea-ph">${NOMS_ELEMENTS[el.type] || el.type}</div>`);
			}
			$el.append(`<div class="ea-poignee"></div>`);
			this.brancherSouris($el, el);
			this.$page.append($el);
		});
		this.proprietes();
	}

	brancherSouris($el, el) {
		$el.on("mousedown", (e) => {
			e.preventDefault();
			this.selection = el.id;
			this.$page.find(".ea-el").removeClass("sel");
			$el.addClass("sel");
			this.proprietes();
			const redim = $(e.target).hasClass("ea-poignee");
			const depart = { x: e.pageX, y: e.pageY, ex: el.x, ey: el.y, ew: el.w, eh: el.h };
			$(document).on("mousemove.ea", (m) => {
				const dx = this.mm(m.pageX - depart.x), dy = this.mm(m.pageY - depart.y);
				if (redim) { el.w = Math.max(2, depart.ew + dx); el.h = Math.max(0.5, depart.eh + dy); }
				else {
					el.x = Math.min(Math.max(0, depart.ex + dx), this.largeur - 1);
					el.y = Math.min(Math.max(0, depart.ey + dy), this.hauteur - 1);
				}
				$el.css({ left: this.px(el.x), top: this.px(el.y), width: this.px(el.w), height: this.px(el.h) });
			});
			$(document).one("mouseup.ea", () => { $(document).off("mousemove.ea"); this.proprietes(); });
		});
	}

	courant() { return this.elements.find((e) => e.id === this.selection); }

	// Colonnes du tableau dans l'ordre réglé (réglages de l'élément, sinon colonnes de la source).
	colonnesTableau(el) {
		const src = (this.sources || {})[el.source] || { colonnes: [] };
		const reglages = el.colonnes || [];
		const parCle = Object.fromEntries(src.colonnes.map((c) => [c.cle, c]));
		// Largeur (mm) et en-tête vertical : réglage de l'élément, sinon valeur par défaut de la source.
		const mise = (r, c) => ({
			largeur: r && r.largeur !== undefined && r.largeur !== "" ? r.largeur : (c.largeur || ""),
			vertical: r && r.vertical !== undefined && r.vertical !== "" ? !!Number(r.vertical) : !!c.vertical,
		});
		const liste = reglages.filter((r) => parCle[r.cle]).map((r) => ({ cle: r.cle, titre: r.titre || parCle[r.cle].titre,
			defaut: parCle[r.cle].titre, masquer: !!r.masquer, ...mise(r, parCle[r.cle]) }));
		src.colonnes.forEach((c) => { if (!liste.some((l) => l.cle === c.cle)) liste.push({ cle: c.cle, titre: c.titre, defaut: c.titre, masquer: false, ...mise(null, c) }); });
		return liste;
	}

	apercuTableau(el) {
		const esc = frappe.utils.escape_html;
		const src = (this.sources || {})[el.source];
		if (!src) return `<div class="ea-ph">${__("Tableau de données")} — ${__("choisissez la source")}</div>`;
		const cols = this.colonnesTableau(el).filter((c) => !c.masquer);
		const taille = (el.taille || 8) * this.echelle * 0.3528;
		return `<div style="width:100%;height:100%;background:#fff;font-size:${taille}px">
			<div style="font-size:11px;color:#667085;padding:1px 3px">${esc(src.libelle)}</div>
			<table style="width:100%;border-collapse:collapse"><tr>${cols.map((c) => `<th style="border:1px solid #c9ced8;background:#eef2f8;padding:1px 2px">${esc(c.titre)}</th>`).join("")}</tr>
			${[1, 2, 3].map(() => `<tr>${cols.map(() => `<td style="border:1px solid #e4e7ec;height:${(el.hauteur_ligne || 4) * this.echelle}px"></td>`).join("")}</tr>`).join("")}</table>
			<div style="font-size:10px;color:#98a2b3;padding:1px 3px">${__("… s'étend sur les pages suivantes ; les colonnes calculées (UE, matières, épreuves, jours) s'ajoutent à l'impression.")}</div></div>`;
	}

	proprietesTableau(el) {
		const esc = frappe.utils.escape_html;
		const options = Object.entries(this.sources || {}).map(([cle, s]) =>
			`<option value="${esc(cle)}" ${el.source === cle ? "selected" : ""}>${esc(s.libelle)}</option>`).join("");
		const cols = el.source ? this.colonnesTableau(el) : [];
		return `<div class="form-group"><label class="small">${__("Données du tableau")}</label>
			<select class="form-control input-sm" data-cle="source"><option value="">${__("Choisir…")}</option>${options}</select></div>
			<div class="form-group"><label class="small">${__("Hauteur minimale des lignes (mm, 0 = automatique)")}</label>
			<input class="form-control input-sm" data-cle="hauteur_ligne" type="number" step="0.5" value="${esc(el.hauteur_ligne ?? "")}"></div>
			<div class="form-group"><label class="small">${__("Texte des cases vides (ex. « Pas de cours »)")}</label>
			<input class="form-control input-sm" data-cle="texte_vide" type="text" value="${esc(el.texte_vide ?? "")}"></div>
			<label class="small"><input type="checkbox" data-cle="afficher_legende" ${el.afficher_legende === false ? "" : "checked"}> ${__("Afficher la légende (types de cours…)")}</label>
			<div class="form-group"><label class="small">${__("Ligne de titre dans le tableau (ex. « Évaluations effectuées : »)")}</label>
			<input class="form-control input-sm" data-cle="titre_tableau" type="text" value="${esc(el.titre_tableau ?? "")}"></div>
			<div class="form-group"><label class="small">${__("Classe de style (pour le style du document, ex. pv-notes)")}</label>
			<input class="form-control input-sm" data-cle="classe_css" type="text" value="${esc(el.classe_css ?? "")}"></div>
			<label class="small"><input type="checkbox" data-cle="position_fixe" ${el.position_fixe ? "checked" : ""}> ${__("Tableau fixe : reste à sa place (petit tableau à côté d'un autre), sans s'étendre sur plusieurs pages")}</label>
			${cols.length ? `<div class="small mb-1"><b>${__("Colonnes")}</b> <span class="text-muted">${__("(cocher = affichée ; intitulé modifiable ; largeur en mm, vide = automatique ; V = en-tête vertical ; flèches = ordre)")}</span></div>
			<div class="ea-cols">${cols.map((c, i) => `<div class="d-flex align-items-center mb-1" data-col="${esc(c.cle)}">
				<input type="checkbox" class="ea-col-vis mr-1" ${c.masquer ? "" : "checked"}>
				<input class="form-control input-xs ea-col-titre" style="height:24px;font-size:12px" value="${esc(c.titre)}" placeholder="${esc(c.defaut)}">
				<input class="form-control input-xs ea-col-largeur ml-1" type="number" step="0.5" min="0" title="${__("Largeur (mm)")}" style="height:24px;font-size:12px;width:56px" value="${esc(c.largeur)}" placeholder="mm">
				<label class="small mb-0 ml-1" title="${__("En-tête vertical")}"><input type="checkbox" class="ea-col-vertical"${c.vertical ? " checked" : ""}> V</label>
				<button class="btn btn-xs btn-default ml-1 ea-col-haut" ${i === 0 ? "disabled" : ""}>↑</button>
				<button class="btn btn-xs btn-default ea-col-bas" ${i === cols.length - 1 ? "disabled" : ""}>↓</button></div>`).join("")}</div>` : ""}`;
	}

	brancherColonnes($p, el) {
		const lire = () => $p.find("[data-col]").map(function () {
			const $l = $(this);
			return { cle: $l.data("col"), titre: $l.find(".ea-col-titre").val(), masquer: !$l.find(".ea-col-vis").is(":checked"),
				largeur: $l.find(".ea-col-largeur").val(), vertical: $l.find(".ea-col-vertical").is(":checked") ? 1 : 0 };
		}).get();
		$p.find(".ea-col-vis, .ea-col-titre, .ea-col-largeur, .ea-col-vertical").on("input change", () => { el.colonnes = lire(); this.rendreSansProps(); });
		$p.find(".ea-col-haut, .ea-col-bas").on("click", (e) => {
			const liste = lire();
			const i = $(e.target).closest("[data-col]").index();
			const j = $(e.target).hasClass("ea-col-haut") ? i - 1 : i + 1;
			[liste[i], liste[j]] = [liste[j], liste[i]];
			el.colonnes = liste;
			this.rendre();
		});
	}

	proprietes() {
		const el = this.courant();
		const $p = this.$racine.find(".ea-props").empty();
		if (!el) return $p.append(`<div class="text-muted">${__("Sélectionnez un élément pour le régler.")}</div>`);
		const champ = (cle, libelle, type = "number", pas = 0.5) =>
			`<div class="form-group"><label class="small">${libelle}</label><input class="form-control input-sm" data-cle="${cle}" type="${type}" step="${pas}" value="${frappe.utils.escape_html(el[cle] ?? "")}"></div>`;
		let html = `<div class="small text-muted mb-2">${__("Élément")} : <b>${NOMS_ELEMENTS[el.type] || el.type}</b></div>
			<div class="row"><div class="col-6">${champ("x", "X (mm)")}</div><div class="col-6">${champ("y", "Y (mm)")}</div>
			<div class="col-6">${champ("w", __("Largeur (mm)"))}</div><div class="col-6">${champ("h", __("Hauteur (mm)"))}</div></div>`;
		if (el.type === "texte") {
			html += `<div class="form-group"><label class="small">${__("Texte (variables entre {{ }})")}</label>
				<textarea class="form-control" rows="5" data-cle="contenu">${frappe.utils.escape_html(el.contenu || "")}</textarea></div>
				<div class="ea-vars border rounded p-2 mb-2">${(this.variables || []).map((v) =>
					`<a href="#" data-var="${v.cle}">+ ${frappe.utils.escape_html(v.libelle)}</a>`).join("")}</div>`;
		}
		if (el.type === "tableau_donnees") html += this.proprietesTableau(el);
		if (el.type === "texte" || el.type.startsWith("tableau_")) html += champ("taille", __("Taille du texte (pt)"));
		if (el.type.startsWith("tableau_")) {
			html += `<div class="form-group"><label class="small">${__("Texte après le tableau (suit sa longueur réelle)")}</label>
				<textarea class="form-control" rows="4" data-cle="texte_apres">${frappe.utils.escape_html(el.texte_apres || "")}</textarea></div>`
				+ champ("taille_apres", __("Taille de ce texte (pt)"));
		}
		if (el.type === "texte") {
			html += `<div class="form-group"><label class="small">${__("Alignement")}</label><select class="form-control input-sm" data-cle="align">
				${["left", "center", "right", "justify"].map((a) => `<option value="${a}" ${el.align === a ? "selected" : ""}>${a}</option>`).join("")}</select></div>
				${champ("couleur", __("Couleur"), "color")}
				<div class="form-group"><label class="small">${__("Police")}</label><select class="form-control input-sm" data-cle="police">
				${[["", "Sans empattement"], ["serif", "Avec empattement"], ["monospace", "Chasse fixe"]].map(([v, l]) =>
					`<option value="${v}" ${(el.police || "") === v ? "selected" : ""}>${l}</option>`).join("")}</select></div>
				<label class="small"><input type="checkbox" data-cle="gras" ${el.gras ? "checked" : ""}> ${__("Gras")}</label>
				<label class="small ml-3"><input type="checkbox" data-cle="italique" ${el.italique ? "checked" : ""}> ${__("Italique")}</label>`;
		}
		if (el.type === "cadre") html += champ("bordure", __("Épaisseur bordure (mm)"), "number", 0.1) + champ("couleur", __("Couleur bordure"), "color")
			+ champ("fond", __("Couleur de fond (vide = transparent)"), "text") + champ("arrondi", __("Arrondi (mm)"));
		if (el.type === "image") html += `<button class="btn btn-default btn-sm mb-2 ea-televerser">${__("Choisir l'image")}</button>`;
		html += `<div class="mt-2"><button class="btn btn-default btn-sm ea-dupliquer">${__("Dupliquer")}</button>
			<button class="btn btn-default btn-sm ea-avant">${__("Premier plan")}</button>
			<button class="btn btn-default btn-sm ea-arriere">${__("Arrière-plan")}</button>
			<button class="btn btn-danger btn-sm ea-supprimer mt-2">${__("Supprimer")}</button></div>`;
		$p.html(html);
		$p.find("[data-cle]").on("input change", (e) => {
			const $i = $(e.target), cle = $i.data("cle");
			el[cle] = $i.attr("type") === "checkbox" ? $i.is(":checked") : ($i.attr("type") === "number" ? parseFloat($i.val()) || 0 : $i.val());
			if (cle === "source") { el.colonnes = []; this.rendre(); return; }
			this.rendreSansProps();
		});
		if (el.type === "tableau_donnees") this.brancherColonnes($p, el);
		$p.find("[data-var]").on("click", (e) => {
			e.preventDefault();
			const $t = $p.find("textarea[data-cle=contenu]")[0];
			const ins = `{{ ${$(e.target).data("var")} }}`;
			const pos = $t.selectionStart ?? $t.value.length;
			$t.value = $t.value.slice(0, pos) + ins + $t.value.slice(pos);
			el.contenu = $t.value;
			this.rendreSansProps();
		});
		$p.find(".ea-televerser").on("click", () => this.televerser(el));
		$p.find(".ea-dupliquer").on("click", () => {
			const copie = { ...JSON.parse(JSON.stringify(el)), id: "e" + Date.now(), x: el.x + 5, y: el.y + 5 };
			this.elements.push(copie); this.selection = copie.id; this.rendre();
		});
		$p.find(".ea-avant").on("click", () => { this.elements = this.elements.filter((e) => e !== el).concat([el]); this.rendre(); });
		$p.find(".ea-arriere").on("click", () => { this.elements = [el].concat(this.elements.filter((e) => e !== el)); this.rendre(); });
		$p.find(".ea-supprimer").on("click", () => { this.elements = this.elements.filter((e) => e !== el); this.selection = null; this.rendre(); });
	}

	rendreSansProps() {
		const props = this.proprietes;
		this.proprietes = () => {};
		this.rendre();
		this.proprietes = props;
	}

	televerser(el) {
		new frappe.ui.FileUploader({
			allow_multiple: false, restrictions: { allowed_file_types: ["image/*"] }, make_attachments_public: true,
			on_success: (file) => { el.src = file.file_url; this.rendre(); },
		});
	}

	clavier(e) {
		if (!this.selection || !$(e.target).is("body")) return;
		const el = this.courant();
		if (!el) return;
		const pas = e.shiftKey ? 5 : 0.5;
		const actions = { ArrowLeft: () => (el.x -= pas), ArrowRight: () => (el.x += pas), ArrowUp: () => (el.y -= pas), ArrowDown: () => (el.y += pas) };
		if (actions[e.key]) { e.preventDefault(); actions[e.key](); this.rendre(); }
		if (e.key === "Delete") { this.elements = this.elements.filter((x) => x !== el); this.selection = null; this.rendre(); }
	}

	layout() {
		return JSON.stringify({ elements: this.elements.map(({ id, ...reste }) => reste) });
	}

	enregistrer() {
		if (!this.modele) return;
		frappe.call("udshed.api.actes.enregistrer_layout", { modele: this.modele, layout: this.layout() })
			.then(() => frappe.show_alert({ message: __("Modèle enregistré"), indicator: "green" }));
	}

	editerStyle() {
		if (!this.doc) return;
		const d = new frappe.ui.Dialog({
			title: __("Style du document (CSS)"),
			size: "extra-large",
			fields: [
				{ fieldtype: "HTML", options: `<p class="text-muted small">${__("Classes utiles : table.donnees th / td, td.nom, td.echec, tr.section, .badge.valide / .echec, .legend .box, et pour le planning .event.cm / .td / .tp / .cc / .exam / .tpe, .event-kind, .empty.")}</p>` },
				{ fieldtype: "Code", fieldname: "css", options: "CSS", default: this.doc.css || "" },
			],
			primary_action_label: __("Enregistrer le style"),
			primary_action: (v) => frappe.db.set_value("Modele Acte", this.modele, "css", v.css || "").then(() => {
				this.doc.css = v.css || "";
				d.hide();
				frappe.show_alert({ message: __("Style enregistré : vérifiez avec l'aperçu PDF."), indicator: "green" });
			}),
		});
		d.show();
	}

	apercu() {
		if (!this.modele) return;
		open_url_post("/api/method/udshed.api.actes.apercu_modele", { modele: this.modele, layout: this.layout() }, true);
	}
}
