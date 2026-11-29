// Espace candidat « Mon dossier » : suivi du dossier, convocation au concours,
// résultat et, pour un admis, confirmation de la place (inscription) ou renoncement.
// Le jeton d'inscription ne passe jamais dans l'URL : il est remis au formulaire
// d'inscription par le stockage de session du navigateur.
$(document).ready(function () {
    var numero = "", nom = "", infos = null;

    function esc(s) {
        return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
            return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
        });
    }

    function erreur(message) {
        $(".auth-card .alert-danger").remove();
        $("#adm-form").before('<div class="alert-danger" role="alert"><p class="alert-text">' + esc(message) + "</p></div>");
    }

    function message_serveur(r) {
        try {
            var m = JSON.parse(r._server_messages);
            return JSON.parse(m[0]).message.replace(/<[^>]+>/g, "");
        } catch (e) {
            return "Une erreur est survenue. Veuillez réessayer.";
        }
    }

    $("#adm-form").on("submit", function (e) {
        e.preventDefault();
        numero = $("#adm_dossier").val().trim().toUpperCase();
        nom = $("#adm_nom").val().trim();
        if (!numero || !nom) { erreur("Veuillez remplir les deux champs."); return; }
        $("#adm_valider").prop("disabled", true);
        $(".auth-card .alert-danger").remove();
        frappe.call({
            method: "udshed.api.concours_finalisation.consulter_admission",
            args: { numero_dossier: numero, nom_candidat: nom },
            callback: function (r) {
                $("#adm_valider").prop("disabled", false);
                if (r.message) { infos = r.message; afficher(); }
            },
            error: function (r) {
                $("#adm_valider").prop("disabled", false);
                erreur(message_serveur(r));
            },
        });
    });

    function bloc(icone, classe, titre, corps) {
        return '<div class="adm-icone ' + classe + '">' + icone + '</div>'
            + '<h2 class="adm-titre">' + esc(titre) + "</h2>" + corps
            + '<p style="margin-top:18px"><a href="#" class="adm-autre" style="font-size:13px">Consulter un autre dossier</a></p>';
    }

    function afficher() {
        var i = infos, html = "";
        var formation = i.formation ? '<p class="adm-formation">' + esc(i.formation) + "</p>" : "";
        var contexte = i.concours ? "<p class=\"text-muted\" style=\"font-size:13px\">" + esc(i.concours) + "</p>" : "";

        if (i.etat === "admis" && !i.delai_depasse) {
            var reste = i.jours_restants;
            var compte = reste == null ? "" : (reste === 0 ? "Dernier jour aujourd'hui" : '<span class="adm-compte">' + reste + "</span> jour(s) restant(s)");
            html = bloc("✓", "ok", "Félicitations, vous êtes admis(e) !", contexte + formation
                + '<div class="adm-boite' + (reste != null && reste <= 3 ? " alerte" : "") + '">'
                + (i.date_limite ? "Confirmez votre place en finalisant votre inscription <b>avant le " + esc(i.date_limite) + "</b>.<br>" + compte + "<br>" : "")
                + "Passé ce délai, votre place sera attribuée au candidat suivant.</div>"
                + '<button class="btn btn-primary btn-block adm-confirmer"><span class="btn-label">Je confirme ma place et je m\'inscris</span></button>'
                + '<a href="#" class="adm-renoncer">Je ne viendrai pas : je renonce à ma place</a>');
        } else if (i.etat === "admis") {
            html = bloc("!", "att", "Délai de confirmation dépassé", formation
                + '<div class="adm-boite alerte">Le délai pour confirmer votre place a expiré le <b>' + esc(i.date_limite)
                + "</b>. Contactez la scolarité au plus vite en indiquant votre numéro de dossier <b>" + esc(i.numero_dossier) + "</b>.</div>");
        } else if (i.etat === "inscrit") {
            html = bloc("✓", "ok", "Votre inscription est confirmée", formation
                + (i.matricule ? '<p style="margin:0">Votre matricule :</p><div class="adm-mat">' + esc(i.matricule) + "</div>" : "")
                + (i.pdf_url ? '<a class="btn btn-primary btn-block" href="' + esc(i.pdf_url) + '"><span class="btn-label">Télécharger ma fiche d\'inscription</span></a>' : ""));
        } else if (i.etat === "attente") {
            var rangs = (i.rangs || []).map(function (r) { return "<li>" + esc(r.formation) + " : rang <b>" + esc(r.rang) + "</b></li>"; }).join("");
            html = bloc("⏳", "att", "Vous êtes sur liste d'attente", contexte
                + '<div class="adm-boite">Si une place se libère, elle vous sera proposée par e-mail dans l\'ordre du classement.'
                + (rangs ? '<ul class="adm-rangs">' + rangs + "</ul>" : "") + "</div>");
        } else if (i.etat === "refuse") {
            html = bloc("✕", "non", "Candidature non retenue", contexte
                + (i.motif ? '<div class="adm-boite">' + esc(i.motif) + "</div>" : ""));
        } else if (i.etat === "desiste") {
            html = bloc("–", "neutre", "Vous avez renoncé à votre place", '<div class="adm-boite">' + esc(i.motif || "") + "</div>");
        } else if (i.etat === "convoque") {
            var conv = i.convocation || {};
            html = bloc("✎", "att", "Vous êtes convoqué(e) au concours", contexte + formation
                + '<div class="adm-boite">'
                + (conv.centre ? "Centre d'examen : <b>" + esc(conv.centre) + "</b><br>" : "")
                + (conv.numero_table ? "Numéro de table : <b>" + esc(conv.numero_table) + "</b><br>" : "")
                + (conv.dates ? "Épreuves : <b>" + esc(conv.dates) + "</b><br>" : "")
                + "Votre convocation détaillée vous a été envoyée par e-mail. Présentez-vous avec une pièce d'identité.</div>");
        } else {
            html = bloc("…", "neutre", "Candidature en cours de traitement", contexte + formation
                + '<div class="adm-boite">Statut actuel : <b>' + esc(i.statut) + "</b>"
                + (i.mode ? "<br>Mode d'admission : <b>" + esc(i.mode) + "</b>" : "")
                + (i.depose_le ? "<br>Déposée le " + esc(i.depose_le) : "")
                + "<br>Vous serez informé(e) par e-mail de chaque étape.</div>");
        }

        $("#adm-form, .adm-intro").hide();
        $("#adm-resultat").html(html + dossier_html()).show();
    }

    // Pièces à fournir selon le niveau et ticket des frais de dossier (udshed/utils/pieces_candidature.py, tickets.py).
    function dossier_html() {
        var i = infos;
        if (!i || !i.jeton_pieces) return "";
        var lignes = (i.pieces || []).map(function (p, k) {
            var etat = p.statut === "Validée" ? '<span style="color:#15803d">Validée</span>'
                : p.statut === "Rejetée" ? '<span style="color:#b42318">À refaire' + (p.commentaire ? " : " + esc(p.commentaire) : "") + "</span>"
                : p.fourni ? '<span style="color:#1d4ed8">Déposée</span>'
                : (p.obligatoire ? '<span style="color:#b42318">Manquante</span>' : '<span style="color:#667085">Facultative</span>');
            var bouton = p.statut === "Validée" ? "" : '<label class="btn btn-default btn-xs" style="margin:0;cursor:pointer">'
                + (p.fourni ? "Remplacer" : "Déposer") + '<input type="file" class="adm-piece" data-k="' + k + '" accept=".pdf,.jpg,.jpeg,.png" style="display:none"></label>';
            return '<tr><td style="padding:6px 4px;text-align:left">' + esc(p.piece) + (p.obligatoire ? " *" : "") + "</td><td>" + etat + "</td><td>" + bouton + "</td></tr>";
        }).join("");
        var ticket = "";
        if (i.frais_dossier) {
            ticket = '<h3 style="font-size:16px;margin:22px 0 8px">Frais de dossier : ' + esc(i.frais_dossier) + "</h3>"
                + '<p style="font-size:13px" class="text-muted">Générez votre ticket, payez avec le moyen choisi en indiquant le code du ticket, puis gardez la preuve de paiement.</p>'
                + '<select class="form-control adm-moyen" style="margin-bottom:8px">' + (i.moyens || []).map(function (m) { return "<option>" + esc(m) + "</option>"; }).join("") + "</select>"
                + '<button class="btn btn-default btn-block adm-ticket">Générer mon ticket de paiement</button>';
        }
        return '<div class="adm-dossier" style="margin-top:22px;text-align:left"><h3 style="font-size:16px;margin:0 0 8px">Pièces de votre dossier</h3>'
            + (lignes ? '<table style="width:100%;font-size:13px"><tbody>' + lignes + "</tbody></table>"
                + '<p class="text-muted" style="font-size:12px;margin-top:6px">* pièce obligatoire — PDF, JPG ou PNG, 10 Mo au plus.</p>' : "")
            + ticket + "</div>";
    }

    $("#adm-resultat").on("change", ".adm-piece", function () {
        var fichier = this.files && this.files[0];
        var piece = (infos.pieces || [])[$(this).data("k")];
        if (!fichier || !piece) return;
        if (fichier.size > 10 * 1024 * 1024) { erreur("Le fichier doit faire moins de 10 Mo."); return; }
        var lecteur = new FileReader();
        lecteur.onload = function () {
            frappe.call({
                method: "udshed.utils.pieces_candidature.deposer",
                type: "POST",
                args: { numero_dossier: numero, nom_candidat: nom, jeton: infos.jeton_pieces, piece: piece.piece,
                        nom_fichier: fichier.name, contenu: lecteur.result },
                callback: function () { piece.fourni = true; piece.statut = "Déposée"; afficher(); },
                error: function (r) { erreur(message_serveur(r)); },
            });
        };
        lecteur.readAsDataURL(fichier);
    });

    $("#adm-resultat").on("click", ".adm-ticket", function () {
        frappe.call({
            method: "udshed.utils.tickets.generer_ticket_candidat",
            args: { numero_dossier: numero, nom_candidat: nom, moyen: $(".adm-moyen").val(), jeton: infos.jeton_pieces },
            callback: function (r) {
                if (!r.message) return;
                window.open("/api/method/udshed.utils.tickets.telecharger?ticket=" + encodeURIComponent(r.message.name)
                    + "&jeton=" + encodeURIComponent(r.message.jeton));
            },
            error: function (r) { erreur(message_serveur(r)); },
        });
    });

    $("#adm-resultat").on("click", ".adm-autre", function (e) {
        e.preventDefault();
        infos = null;
        $("#adm-resultat").hide().empty();
        $("#adm-form, .adm-intro").show();
    });

    $("#adm-resultat").on("click", ".adm-confirmer", function () {
        try {
            sessionStorage.setItem("udshed_inscription", JSON.stringify({
                numero_dossier: numero, nom_candidat: nom, token: infos.token || ""
            }));
        } catch (e) {
            erreur("Votre navigateur bloque le stockage de session : autorisez-le pour finaliser votre inscription.");
            return;
        }
        window.location.href = "/inscription-form";
    });

    $("#adm-resultat").on("click", ".adm-renoncer", function (e) {
        e.preventDefault();
        var motif = window.prompt("Vous allez renoncer définitivement à votre place : elle sera proposée à un autre candidat.\n\nMotif (facultatif) :", "");
        if (motif === null) return;
        if (!window.confirm("Confirmez-vous renoncer à votre admission ? Cette action est définitive.")) return;
        frappe.call({
            method: "udshed.api.concours_finalisation.renoncer_admission",
            args: { numero_dossier: numero, nom_candidat: nom, token: infos.token, motif: motif },
            callback: function (r) {
                if (r.message && r.message.status === "ok") {
                    infos = { etat: "desiste", motif: "Votre renoncement est enregistré. Nous vous souhaitons une bonne continuation." };
                    afficher();
                }
            },
            error: function (r) { erreur(message_serveur(r)); },
        });
    });
});
