/* Libra Média : choix de la ville, sections régionale et locale, recherche.
   Tout est calculé dans le navigateur. La ville choisie est gardée dans le
   stockage local de l'appareil et n'est jamais envoyée. */
(function () {
  "use strict";
  var BASE = window.LIBRA_BASE || "";
  var CLE = "libra_ville";
  var MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];
  var communes = null;

  function norm(s) {
    return (s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[-'’]/g, " ");
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function dateFr(iso) {
    var d = new Date(iso.length === 16 ? iso + ":00Z" : iso);
    if (isNaN(d)) return "";
    return d.getDate() + " " + MOIS[d.getMonth()] + " à " + String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  }
  function distance(a, b, c, d) {
    var r = Math.PI / 180, x = (d - b) * r * Math.cos(((a + c) / 2) * r), y = (c - a) * r;
    return Math.sqrt(x * x + y * y) * 6371;
  }
  function lire() { try { return JSON.parse(localStorage.getItem(CLE)); } catch (e) { return null; } }
  function ecrire(v) { try { v ? localStorage.setItem(CLE, JSON.stringify(v)) : localStorage.removeItem(CLE); } catch (e) {} }
  function charger(url) { return fetch(BASE + url).then(function (r) { if (!r.ok) throw r; return r.json(); }); }
  function chargerCommunes() {
    if (communes) return Promise.resolve(communes);
    return charger("donnees/communes.json").then(function (c) { communes = c; return c; });
  }

  function ligneArticle(a) {
    // a = [titre, lien, media, date, commune, departement, lat, lon]
    // Le titre se lit sur Libra ; un petit lien « source » permet de vérifier chez le média (nouvel onglet)
    var url = /^https?:\/\//i.test(a[1] || "") ? a[1] : "";
    return '<li><span class="media">' + esc(a[2]) + '</span> <span class="titre-article">' + esc(a[0]) + "</span>" +
      (url ? ' <a class="lien-source" href="' + esc(url) + '" rel="noopener" target="_blank">source<span class="nouvel-onglet"><span class="lecteur-ecran"> de « ' + esc(a[0]) + ' » chez ' + esc(a[2]) + ' (nouvel onglet)</span></span></a>' : "") + " <time>" + dateFr(a[3]) + "</time>" + (a[4] ? ' <span class="lieu">' + esc(a[4]) + "</span>" : "") + "</li>";
  }

  /* ---------- Accueil : ma ville, ma région, près de chez moi ---------- */
  function initAccueil() {
    var saisie = document.getElementById("saisie-ville");
    if (!saisie) return;
    var liste = document.getElementById("suggestions");
    var regions = window.LIBRA_REGIONS || {};

    function afficher(ville) {
      document.getElementById("choix-ville").hidden = !!ville;
      document.getElementById("ville-choisie").hidden = !ville;
      if (!ville) return;
      document.getElementById("nom-ville").textContent = ville.nom;
      document.dispatchEvent(new CustomEvent("libra-ville", { detail: ville }));
      var reg = regions[ville.region];
      var tR = document.getElementById("titre-region"), tL = document.getElementById("titre-local");
      if (tR) tR.textContent = reg ? "· " + reg[0] : "";
      if (tL) tL.textContent = "· autour de " + ville.nom;

      var zoneR = document.getElementById("contenu-region");
      if (zoneR) charger("donnees/region/" + ville.region + ".json").then(function (sujets) {
        if (!sujets.length) { zoneR.innerHTML = '<p class="vide">Pas de sujet régional repris par plusieurs médias pour le moment.</p>'; return; }
        zoneR.innerHTML = sujets.map(function (s) {
          return '<article class="carte"><h3><a href="' + BASE + "sujet/" + s.id + '.html">' + esc(s.titre) + "</a></h3>" +
            (s.resume ? '<p class="resume">' + esc(s.resume) + "</p>" : "") +
            '<p class="meta">' + s.nb + " média" + (s.nb > 1 ? "s" : "") + " · " + dateFr(s.date) +
            (s.justice ? ' <span class="badge justice">Justice · peines comparées</span>' : "") + "</p></article>";
        }).join("") + (reg ? '<p><a href="' + BASE + "region/" + reg[1] + '.html">Toute l\'actualité ' + esc(reg[0]) + "</a></p>" : "");
      }).catch(function () { zoneR.innerHTML = '<p class="vide">Données régionales indisponibles.</p>'; });

      var zoneL = document.getElementById("contenu-local");
      if (zoneL) charger("donnees/dep/" + ville.dep + ".json").then(function (arts) {
        var ici = [], proche = [], dep = [];
        arts.forEach(function (a) {
          if (norm(a[4]) === norm(ville.nom)) ici.push(a);
          else if (a[6] != null && ville.lat != null && distance(ville.lat, ville.lon, a[6], a[7]) <= 25) proche.push(a);
          else dep.push(a);
        });
        function bloc(titre, l, max) {
          return l.length ? "<h3>" + titre + ' <span class="meta">' + l.length + "</span></h3><ul class=\"articles\">" + l.slice(0, max).map(ligneArticle).join("") + "</ul>" : "";
        }
        var html = bloc("À " + esc(ville.nom), ici, 30) + bloc("À moins de 25 km", proche, 30) + bloc("Ailleurs dans le département", dep, 40);
        zoneL.innerHTML = html || '<p class="vide">Pas encore d\'article localisé dans votre département cette semaine.</p>';
      }).catch(function () { zoneL.innerHTML = '<p class="vide">Pas encore d\'article localisé dans votre département cette semaine.</p>'; });
    }

    function choisir(c) {
      var ville = { nom: c[0], dep: c[1], region: c[2], lat: c[3], lon: c[4] };
      ecrire(ville); liste.innerHTML = ""; saisie.value = ""; afficher(ville);
    }

    saisie.addEventListener("input", function () {
      var q = norm(saisie.value.trim());
      if (q.length < 2) { liste.innerHTML = ""; return; }
      chargerCommunes().then(function (cs) {
        var res = cs.filter(function (c) { return norm(c[0]).indexOf(q) === 0; }).slice(0, 8);
        liste.innerHTML = res.map(function (c, i) {
          return '<li><button type="button" data-i="' + cs.indexOf(c) + '">' + esc(c[0]) + " <small>(" + esc(c[1]) + ")</small></button></li>";
        }).join("") || "<li><em>Aucune commune trouvée (seules les communes de plus de 2 000 habitants sont listées, essayez la ville la plus proche).</em></li>";
      }).catch(function () { liste.innerHTML = "<li><em>Liste des communes momentanément indisponible.</em></li>"; });
    });
    liste.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-i]");
      if (b) choisir(communes[+b.dataset.i]);
    });
    // Accès rapide : grandes villes en un geste (la liste des communes est rangée par population)
    var rapides = document.querySelector(".villes-rapides");
    if (rapides) rapides.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-ville]");
      if (!b) return;
      chargerCommunes().then(function (cs) {
        var c = cs.filter(function (x) { return x[0] === b.dataset.ville; })[0];
        if (c) choisir(c);
        else liste.innerHTML = "<li><em>Ville introuvable dans la liste des communes, tapez son nom ci-dessus.</em></li>";
      }).catch(function () { liste.innerHTML = "<li><em>Liste des communes momentanément indisponible.</em></li>"; });
    });
    document.getElementById("me-localiser").addEventListener("click", function () {
      if (!navigator.geolocation) { alert("La localisation n'est pas disponible sur cet appareil."); return; }
      navigator.geolocation.getCurrentPosition(function (pos) {
        var la = pos.coords.latitude, lo = pos.coords.longitude;
        chargerCommunes().then(function (cs) {
          var best = null, bd = 1e9;
          cs.forEach(function (c) { if (c[3] == null) return; var d = distance(la, lo, c[3], c[4]); if (d < bd) { bd = d; best = c; } });
          if (best) choisir(best);
        }).catch(function () { liste.innerHTML = "<li><em>Liste des communes momentanément indisponible.</em></li>"; });
      }, function () { saisie.focus(); }, { maximumAge: 600000, timeout: 10000 });
    });
    document.getElementById("changer-ville").addEventListener("click", function () {
      document.getElementById("choix-ville").hidden = false; saisie.focus();
    });
    document.getElementById("oublier-ville").addEventListener("click", function () { ecrire(null); location.reload(); });

    afficher(lire());
  }


  /* ---------- Pages Régional, Départemental, Local ---------- */
  function carteSujet(s) {
    return '<article class="carte"><h3><a href="' + BASE + "sujet/" + s.id + '.html">' + esc(s.titre) + "</a></h3>" +
      '<p class="meta"><strong>' + s.nb + " média" + (s.nb > 1 ? "s" : "") + "</strong> · " + dateFr(s.date) + "</p></article>";
  }
  function parCommune(arts) {
    var g = {};
    arts.forEach(function (a) { var c = a[4] || "Sans commune précise"; (g[c] = g[c] || []).push(a); });
    return Object.keys(g).sort(function (x, y) { return g[y].length - g[x].length; }).map(function (c) {
      return '<details class="depli"><summary><span class="depli-nom">' + esc(c) + '</span><span class="depli-nb">' + g[c].length +
        " article" + (g[c].length > 1 ? "s" : "") + '</span><span class="depli-apercu">' + esc(g[c][0][0]) + "</span></summary>" +
        '<ul class="articles articles-sujet">' + g[c].slice(0, 40).map(ligneArticle).join("") + "</ul></details>";
    }).join("");
  }
  function afficherDep(code, zone, titre) {
    var noms = window.LIBRA_DEPS || {};
    if (titre) titre.textContent = code ? code + " " + (noms[code] || "") : "";
    zone.innerHTML = '<p class="vide">Chargement…</p>';
    charger("donnees/dep/" + code + ".json").then(function (arts) {
      zone.innerHTML = arts.length ? '<p class="meta">' + arts.length + " articles sur 7 jours, rangés par commune.</p>" + parCommune(arts)
        : '<p class="vide">Pas encore d\'article localisé dans ce département cette semaine.</p>';
    }).catch(function () { zone.innerHTML = '<p class="vide">Pas encore d\'article localisé dans ce département cette semaine.</p>'; });
  }
  function initNiveau() {
    var page = document.getElementById("niveau-page");
    if (!page) return;
    var niveau = page.dataset.niveau, zone = document.getElementById("niveau-contenu"), titre = document.getElementById("niveau-titre");
    var regions = window.LIBRA_REGIONS || {};
    var choixDep = document.getElementById("choix-dep");
    if (choixDep) choixDep.addEventListener("change", function () { if (choixDep.value) afficherDep(choixDep.value, zone, titre); });
    document.addEventListener("libra-ville", function (e) {
      var v = e.detail;
      if (niveau === "regional") {
        var reg = regions[v.region];
        titre.textContent = reg ? reg[0] : "";
        charger("donnees/region/" + v.region + ".json").then(function (sujets) {
          zone.innerHTML = (sujets.length ? '<div class="grille-cartes">' + sujets.map(carteSujet).join("") + "</div>"
            : '<p class="vide">Pas de sujet régional repris par plusieurs médias pour le moment.</p>') +
            (reg ? '<p class="tout"><a href="' + BASE + "region/" + reg[1] + '.html">Toute l\'actualité ' + esc(reg[0]) + ", département par département</a></p>" : "");
        }).catch(function () { zone.innerHTML = '<p class="vide">Données régionales indisponibles.</p>'; });
      } else if (niveau === "departemental") {
        if (choixDep) choixDep.value = v.dep;
        afficherDep(v.dep, zone, titre);
      } else if (niveau === "local") {
        titre.textContent = v.nom;
        charger("donnees/dep/" + v.dep + ".json").then(function (arts) {
          var ici = [], proche = [];
          arts.forEach(function (a) {
            if (norm(a[4]) === norm(v.nom)) ici.push(a);
            else if (a[6] != null && v.lat != null && distance(v.lat, v.lon, a[6], a[7]) <= 15) proche.push(a);
          });
          function bloc(t, l) { return l.length ? "<h3>" + t + ' <span class="meta">' + l.length + '</span></h3><ul class="articles articles-sujet">' + l.slice(0, 50).map(ligneArticle).join("") + "</ul>" : ""; }
          zone.innerHTML = bloc("À " + esc(v.nom), ici) + bloc("À moins de 15 km", proche) ||
            '<p class="vide">Aucun article ne cite votre commune cette semaine. Essayez le niveau départemental.</p>';
        }).catch(function () { zone.innerHTML = '<p class="vide">Aucun article ne cite votre commune cette semaine.</p>'; });
      }
    });
  }

  /* ---------- Recherche ---------- */
  function initRecherche() {
    var zone = document.getElementById("resultats");
    if (!zone) return;
    var q = new URLSearchParams(location.search).get("q") || "";
    document.getElementById("q").value = q;
    if (!q.trim()) return;
    var etat = document.getElementById("etat-recherche"), bouton = document.getElementById("plus-loin");
    var mots = norm(q).split(/\s+/).filter(Boolean), res = [];
    function filtrer(arts) {
      return arts.filter(function (a) {
        var t = norm(a[0] + " " + a[2] + " " + (a[4] || ""));
        return mots.every(function (m) { return t.indexOf(m) !== -1; });
      });
    }
    function afficher(periode) {
      etat.textContent = res.length + " article" + (res.length > 1 ? "s" : "") + " pour « " + q + " » sur " + periode +
        (res.length > 300 ? " (300 plus récents affichés)" : "") + ".";
      zone.innerHTML = res.slice(0, 300).map(ligneArticle).join("");
      var titreArticles = document.getElementById("titre-articles");
      if (titreArticles && res.length) titreArticles.hidden = false;
    }
    etat.textContent = "Recherche en cours…";
    // Sujets d'abord : une page qui résume ce que disent tous les médias vaut mieux qu'une liste de titres
    charger("donnees/sujets.json").then(function (sujets) {
      var trouves = sujets.filter(function (s) {
        var t = norm(s[1] + " " + s[4]);
        return mots.every(function (m) { return t.indexOf(m) !== -1; });
      }).slice(0, 6);
      if (!trouves.length) return;
      document.getElementById("liste-sujets").innerHTML = trouves.map(function (s) {
        return '<article class="carte"><h3><a href="' + BASE + "sujet/" + esc(s[0]) + '.html">' + esc(s[1]) + "</a></h3>" +
          (s[4] ? '<p class="resume-carte">' + esc(s[4]) + (s[4].length >= 160 ? "…" : "") + "</p>" : "") +
          '<p class="meta"><strong>' + s[2] + " média" + (s[2] > 1 ? "s" : "") + "</strong> · " + dateFr(s[3]) + "</p></article>";
      }).join("");
      document.getElementById("sujets-trouves").hidden = false;
      document.getElementById("titre-articles").hidden = false;
    }).catch(function () {});
    charger("donnees/recherche-1.json").then(function (arts) {
      res = filtrer(arts); afficher("les 3 derniers jours");
      if (bouton) bouton.hidden = false;
    }).catch(function () { etat.textContent = "La recherche est momentanément indisponible."; });
    if (bouton) bouton.addEventListener("click", function () {
      bouton.hidden = true; etat.textContent = "Recherche sur 30 jours…";
      Promise.all([charger("donnees/recherche-2.json"), charger("donnees/recherche-3.json")]).then(function (t) {
        res = res.concat(filtrer(t[0]), filtrer(t[1])); afficher("les 30 derniers jours");
      }).catch(function () { etat.textContent = "Les archives sont momentanément indisponibles."; });
    });
  }

  /* ---------- Filtres par rubrique ---------- */
  var filtres = document.getElementById("filtres-rubriques");
  if (filtres) filtres.addEventListener("click", function (e) {
    var b = e.target.closest("button[data-r]");
    if (!b) return;
    filtres.querySelectorAll("button").forEach(function (x) { x.classList.toggle("actif", x === b); });
    document.querySelectorAll("#national .carte").forEach(function (c) {
      c.hidden = b.dataset.r && c.dataset.rubrique !== b.dataset.r;
    });
  });

  /* ---------- Menu : signaler la page en cours ---------- */
  function marquerPageEnCours() {
    var ici = location.pathname.split("/").pop() || "index.html";
    document.querySelectorAll(".niveaux a, .bandeau a, .onglets-bas a, .onglet-plus .feuille a").forEach(function (a) {
      var cible = (a.getAttribute("href") || "").split("?")[0].split("#")[0];
      var page = cible.split("/").pop();
      var memeDossier = (cible.indexOf("rubrique/") !== -1) === (location.pathname.indexOf("/rubrique/") !== -1);
      if (page === ici && memeDossier) {
        a.setAttribute("aria-current", "page");
        a.classList.add("actif");
      }
    });
    // Pages filles : la section parente reste signalée dans les menus (une région -> « Ma région »...)
    var dossier = location.pathname.split("/").slice(-2, -1)[0];
    var parente = { region: "regional.html", candidat: "presidentielle-2027.html" }[dossier] ||
      { "sondages.html": "presidentielle-2027.html", "comparateur.html": "presidentielle-2027.html" }[ici];
    if (parente) document.querySelectorAll(".niveaux a, .onglets-bas a").forEach(function (a) {
      if ((a.getAttribute("href") || "").split("/").pop() === parente) { a.setAttribute("aria-current", "true"); a.classList.add("actif"); }
    });
    // Fondu à droite seulement si la barre déborde vraiment (sinon le dernier lien serait estompé pour rien)
    function deborde() {
      document.querySelectorAll(".liens, .raccourcis").forEach(function (b) {
        var fin = b.scrollLeft + b.clientWidth >= b.scrollWidth - 4;
        b.classList.toggle("deborde", b.scrollWidth > b.clientWidth + 4 && !fin);
      });
    }
    deborde();
    window.addEventListener("resize", deborde);
    document.querySelectorAll(".liens, .raccourcis").forEach(function (b) { b.addEventListener("scroll", deborde, { passive: true }); });
    // Menus déroulants de l'ordinateur : le menu qui contient la page en cours est signalé ;
    // un seul ouvert à la fois ; fermeture à côté ou avec Échap
    var deroulants = document.querySelectorAll(".menu-deroulant");
    deroulants.forEach(function (d) {
      if (d.querySelector("a.actif, a[aria-current]")) d.classList.add("actif");
      d.addEventListener("toggle", function () {
        if (d.open) deroulants.forEach(function (x) { if (x !== d) x.open = false; });
      });
    });
    document.addEventListener("click", function (e) {
      deroulants.forEach(function (d) { if (d.open && !d.contains(e.target)) d.open = false; });
    });
    document.addEventListener("keydown", function (e) {
      if (e.key !== "Escape") return;
      deroulants.forEach(function (d) { if (d.open) { d.open = false; d.querySelector("summary").focus(); } });
    });
    // Menu des rubriques : sur une page de rubrique, il affiche son nom ; il se ferme à côté ou avec Échap
    var menuR = document.querySelector(".menu-rubriques");
    if (menuR) {
      var courante = menuR.querySelector('.panneau-rubriques a[aria-current="page"]');
      if (courante) { menuR.classList.add("actif"); menuR.querySelector(".libelle-rubrique").textContent = courante.textContent; }
      document.addEventListener("click", function (e) { if (menuR.open && !menuR.contains(e.target)) menuR.open = false; });
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && menuR.open) { menuR.open = false; menuR.querySelector("summary").focus(); }
      });
    }
    // Le volet « Plus » se referme quand on touche ailleurs
    var plus = document.querySelector(".onglet-plus");
    // (un toucher sur le voile sombre arrive sur l'élément <details> lui-même)
    if (plus) document.addEventListener("click", function (e) {
      if (plus.open && (!plus.contains(e.target) || e.target === plus)) plus.open = false;
    });
    if (plus) document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && plus.open) { plus.open = false; plus.querySelector("summary").focus(); }
    });
  }

  // Partager : feuille de partage du téléphone, sinon copie du lien
  function initPartage() {
    document.querySelectorAll(".partager").forEach(function (b) {
      b.addEventListener("click", function () {
        // data-ancre : le lien garde la partie choisie de la page (thème du comparateur...)
        var donnees = { title: b.dataset.titre || document.title, url: b.hasAttribute("data-ancre") ? location.href : location.href.split("#")[0] };
        var libelle = b.querySelector("span");
        function dire(t) { libelle.textContent = t; setTimeout(function () { libelle.textContent = "Partager"; }, 2500); }
        function copier() {
          if (navigator.clipboard) navigator.clipboard.writeText(donnees.url).then(function () { dire("Lien copié"); }, function () { dire("Copie impossible"); });
          else dire("Copie impossible");
        }
        // Partage annulé par le lecteur : rien à faire ; autre échec : on copie le lien à la place
        if (navigator.share) { navigator.share(donnees).catch(function (err) { if (!err || err.name !== "AbortError") copier(); }); return; }
        copier();
      });
    });
  }

  /* ---------- Lecture : sujets déjà lus, nouveautés depuis la dernière visite, essentiel du jour ----------
     Tout reste sur l'appareil du lecteur (localStorage), rien n'est envoyé. */
  function initLecture() {
    function lire(cle, defaut) { try { return JSON.parse(localStorage.getItem(cle)) || defaut; } catch (e) { return defaut; } }
    function garder(cle, v) { try { localStorage.setItem(cle, JSON.stringify(v)); } catch (e) {} }
    var lus = lire("libra-lus", []);
    var m = location.pathname.match(/\/sujet\/([a-z0-9]+)\.html$/);
    if (m && lus.indexOf(m[1]) === -1) { lus.unshift(m[1]); lus = lus.slice(0, 400); garder("libra-lus", lus); }
    // Repère « nouveau » : début de la visite précédente (une visite = pas plus de 30 min d'inactivité)
    var maintenant = Date.now(), vu = lire("libra-vu", null), reference = lire("libra-reference", null);
    if (vu && maintenant - vu > 30 * 60 * 1000) { reference = vu; garder("libra-reference", reference); }
    garder("libra-vu", maintenant);
    document.querySelectorAll(".carte[data-id]").forEach(function (c) {
      var lu = lus.indexOf(c.dataset.id) !== -1;
      var h = c.querySelector("h3");
      if (lu) {
        c.classList.add("lu");
        if (h) h.insertAdjacentHTML("beforeend", ' <span class="badge-lu">Lu</span>');
      } else if (reference && Date.parse(c.dataset.date) > reference && h) {
        h.insertAdjacentHTML("afterbegin", '<span class="badge-nouveau">Nouveau</span> ');
      }
    });
    // L'essentiel du jour : les 5 grands sujets de la une, une info « qu'on peut finir »
    var zone = document.getElementById("progres-essentiel");
    if (zone) {
      var ids = [].map.call(document.querySelectorAll("#essentiel .carte[data-id]"), function (c) { return c.dataset.id; });
      if (ids.length) {
        var n = ids.filter(function (i) { return lus.indexOf(i) !== -1; }).length;
        zone.querySelector(".pe-texte").textContent = n >= ids.length
          ? (ids.length > 1 ? "Vous êtes à jour : les " + ids.length + " grands sujets du moment sont lus." : "Vous êtes à jour : le grand sujet du moment est lu.")
          : "L'essentiel du moment : " + n + " sujet" + (n > 1 ? "s" : "") + " lu" + (n > 1 ? "s" : "") + " sur " + ids.length;
        zone.querySelector(".pe-barre span").style.width = Math.round(100 * n / ids.length) + "%";
        zone.classList.toggle("fini", n >= ids.length);
        zone.hidden = false;
      }
    }
  }

  /* ---------- Rubriques suivies : en tête de l'accueil, ouvertes (choix gardé sur l'appareil) ---------- */
  function initSuivi() {
    var boutons = document.querySelectorAll(".suivre[data-r]");
    if (!boutons.length) return;
    var suivies;
    try { suivies = JSON.parse(localStorage.getItem("libra-suivies")) || []; } catch (e) { suivies = []; }
    var aide = document.querySelector(".aide-suivre");
    if (aide) aide.hidden = false;
    var ordre = [].slice.call(document.querySelectorAll(".rubriques-depliables details"));
    function appliquer() {
      boutons.forEach(function (b) {
        var oui = suivies.indexOf(b.dataset.r) !== -1, bloc = b.closest("details");
        b.hidden = false;
        b.setAttribute("aria-pressed", oui ? "true" : "false"); // libellé fixe, l'état est porté par aria-pressed
        bloc.classList.toggle("suivie", oui);
      });
      // Rubriques suivies en tête (dans l'ordre choisi), les autres dans leur ordre d'origine
      if (!ordre.length) return;
      var parent = ordre[0].parentNode;
      var rang = suivies.map(function (r) { return document.getElementById("r-" + r); }).filter(Boolean);
      rang.concat(ordre.filter(function (d) { return rang.indexOf(d) === -1; })).forEach(function (d) { parent.appendChild(d); });
      rang.forEach(function (d) { d.open = true; });
    }
    boutons.forEach(function (b) {
      b.addEventListener("click", function () {
        var i = suivies.indexOf(b.dataset.r);
        if (i === -1) suivies.push(b.dataset.r); else suivies.splice(i, 1);
        try { localStorage.setItem("libra-suivies", JSON.stringify(suivies)); } catch (e) {}
        appliquer();
      });
    });
    appliquer();
  }

  /* ---------- Appli : installable sur l'écran d'accueil, lisible hors connexion ---------- */
  function initAppli() {
    if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register(BASE + "sw.js").catch(function () {});
    var invite = null;
    window.addEventListener("beforeinstallprompt", function (e) {
      e.preventDefault(); invite = e;
      document.querySelectorAll(".installer").forEach(function (b) { b.hidden = false; });
    });
    document.querySelectorAll(".installer").forEach(function (b) {
      b.addEventListener("click", function () {
        if (!invite) return;
        invite.prompt();
        invite.userChoice.then(function () { invite = null; document.querySelectorAll(".installer").forEach(function (x) { x.hidden = true; }); });
      });
    });
  }

  marquerPageEnCours();
  initAppli();
  initSuivi();
  initLecture();
  initPartage();
  initNiveau();
  initAccueil();
  initRecherche();
})();
