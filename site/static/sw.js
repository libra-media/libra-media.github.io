/* Libra : lecture hors connexion des pages déjà ouvertes.
   Toujours le réseau d'abord (l'actualité doit être fraîche) ; la copie gardée ne sert que sans connexion.
   Copié à la racine du site par la génération, pour couvrir toutes les pages. */
var CACHE = "libra-v1", MAX = 80;

self.addEventListener("install", function () { self.skipWaiting(); });
self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (cles) {
    return Promise.all(cles.filter(function (c) { return c !== CACHE; }).map(function (c) { return caches.delete(c); }));
  }).then(function () { return self.clients.claim(); }));
});

var ATTENTE = 4000; // au-delà, sur un réseau qui traîne, on sert la copie gardée si elle existe

function garder(requete, reponse) {
  return caches.open(CACHE).then(function (c) {
    return c.put(requete, reponse).then(function () { return c.keys(); }).then(function (cles) {
      return Promise.all(cles.slice(0, Math.max(0, cles.length - MAX)).map(function (k) { return c.delete(k); }));
    });
  }).catch(function () {}); // stockage plein ou refusé : on continue sans copie
}

function horsLigne(r) {
  return caches.match(r).then(function (copie) {
    if (copie) return copie;
    if (r.mode !== "navigate") return Response.error();
    var racine = self.registration.scope;
    return caches.match(racine).then(function (a) { return a || caches.match(racine + "index.html"); }).then(function (accueil) {
      return accueil || new Response("<meta charset=utf-8><p style='font:18px system-ui;padding:24px'>Pas de connexion. Les pages déjà ouvertes restent lisibles ; revenez quand le réseau est là.</p>",
        { headers: { "Content-Type": "text/html; charset=utf-8" } });
    });
  });
}

self.addEventListener("fetch", function (e) {
  var r = e.request, url = new URL(r.url);
  if (r.method !== "GET" || url.origin !== location.origin) return;
  // Les gros fichiers de recherche ne sont pas gardés (plusieurs Mo) : seules les pages et le style le sont
  var aGarder = r.mode === "navigate" || url.pathname.indexOf("/static/") !== -1;
  var reseau = fetch(r).then(function (rep) {
    if (rep.ok && aGarder) e.waitUntil(garder(r, rep.clone()));
    return rep;
  });
  // Le réseau d'abord ; si une page met plus de 4 s et qu'une copie existe, la copie s'affiche
  var delai = new Promise(function (ok) {
    setTimeout(function () { caches.match(r).then(function (copie) { if (copie && r.mode === "navigate") ok(copie); }); }, ATTENTE);
  });
  e.respondWith(Promise.race([reseau, delai]).catch(function () { return horsLigne(r); }));
});
