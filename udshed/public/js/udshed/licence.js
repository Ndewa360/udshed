// Bandeau de licence, partout : desk (frappe.boot.udshed_licence) et pages web (etat_public).
// Rien ne s'affiche quand la licence est valide. Le rappel d'échéance n'est montré qu'aux
// administrateurs système ; la grâce et la lecture seule le sont à tous.
// Udshed.module_actif("finances") : vrai si le module est inclus dans la licence (vrai par défaut,
// faute d'information). Les écrans s'en servent pour masquer ce qui relève d'un module coupé.
(function () {
	if (typeof window === "undefined") return;
	window.Udshed = window.Udshed || {};
	window.Udshed.module_actif = function (code) {
		const l = window.frappe && frappe.boot && frappe.boot.udshed_licence;
		return !l || !Array.isArray(l.modules) || code === "socle" || l.modules.includes(code);
	};
})();

(function () {
	if (typeof window === "undefined" || window.__udshedBandeauLicence) return;
	window.__udshedBandeauLicence = true;

	const LIEN = "/app/licence-udshed";

	function afficher(etat, gestionnaire) {
		if (!etat || !etat.message || etat.statut === "valide") return;
		if (etat.statut === "rappel" && !gestionnaire) return;
		if (document.getElementById("udshed-bandeau-licence")) return;
		const div = document.createElement("div");
		div.id = "udshed-bandeau-licence";
		div.className = "udshed-bandeau-licence " + (etat.statut === "lecture_seule" ? "critique" : "avertissement");
		div.setAttribute("role", "alert");
		const critique = etat.statut === "lecture_seule";
		// Fixé en bas de l'écran, sur toute la largeur : le desk (grille) comme les pages web restent intacts.
		div.style.cssText = "position:fixed;left:0;right:0;bottom:0;z-index:1040;padding:8px 16px;font-size:13px;"
			+ "line-height:1.45;text-align:center;box-shadow:0 -2px 6px rgba(0,0,0,.06);"
			+ (critique ? "background:#fde8e8;color:#9b1c1c;border-top:1px solid #f8b4b4;"
				: "background:#fff6e0;color:#8a5300;border-top:1px solid #f5d38a;");
		const texte = document.createElement("span");
		texte.textContent = etat.message;
		div.appendChild(texte);
		if (gestionnaire) {
			const a = document.createElement("a");
			a.href = LIEN;
			a.style.cssText = "margin-left:8px;font-weight:600;color:inherit;text-decoration:underline;";
			a.textContent = " " + (window.__ ? __("Ouvrir la licence") : "Ouvrir la licence");
			div.appendChild(a);
		}
		document.body.appendChild(div);
		// Réserve la place du bandeau sous le contenu.
		const reserver = () => { document.body.style.paddingBottom = div.offsetHeight + "px"; };
		reserver();
		window.addEventListener("resize", reserver);
	}

	function demarrer() {
		const boot = window.frappe && frappe.boot;
		if (boot && boot.udshed_licence) {
			afficher(boot.udshed_licence, boot.udshed_licence.gestionnaire);
			return;
		}
		fetch("/api/method/udshed.licence.api.etat_public", { headers: { Accept: "application/json" } })
			.then((r) => (r.ok ? r.json() : null))
			.then((r) => r && afficher(r.message, false))
			.catch(() => {});
	}

	if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", demarrer);
	else demarrer();
})();
