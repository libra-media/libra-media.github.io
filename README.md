# Libra Média

Site d'actualité française qui rassemble les titres de plus de 170 médias (nationaux, régionaux, service public, médias en ligne, médias étrangers), les regroupe par sujet, les range par région et département, résume chaque sujet de façon neutre et compare les peines prévues par la loi en France et dans cinq pays européens.

Coût : 0 €. Le site est hébergé par GitHub Pages et mis à jour toutes les heures par GitHub Actions.

## Mise en ligne (une seule fois, environ 20 minutes)

Ces étapes demandent vos comptes personnels, elles ne peuvent pas être faites à votre place.

1. **Créer un compte GitHub** sur https://github.com (gratuit).
2. **Créer un dépôt public** nommé par exemple `libra-media` (bouton « New repository », cocher « Public »). Un dépôt public donne des minutes GitHub Actions illimitées.
3. **Envoyer les fichiers** : sur la page du dépôt, « Add file » puis « Upload files », glisser tout le contenu de ce dossier (y compris le dossier `.github`), puis « Commit changes ».
4. **Activer GitHub Pages** : Settings → Pages → Source : choisir « GitHub Actions ».
5. **Ajouter les clés d'IA** (au moins Gemini) : Settings → Secrets and variables → Actions.
   - Onglet « Secrets » : `GEMINI_API_KEY` (et si vous les avez : `GROQ_API_KEY`, `MISTRAL_API_KEY`, `OPENROUTER_API_KEY`).
   - Onglet « Variables » (facultatif pour Gemini, qui choisit seul un modèle Flash récent) : `GROQ_MODEL`, `MISTRAL_MODEL`, `OPENROUTER_MODEL` avec le nom exact d'un modèle gratuit.
   - Sans aucune clé, le site fonctionne quand même, simplement sans résumés.
6. **Mentions légales** : le site est édité de façon anonyme (éditeur non professionnel, article 1-1, II de la LCEN). Si le site devient payant ou commercial, l'anonymat n'est plus possible.
7. **Lancer la première mise à jour** : onglet Actions → « Mise à jour du site » → « Run workflow ». Au bout de quelques minutes, l'adresse du site s'affiche (du type `https://votre-pseudo.github.io/libra-media/`).

## Réglages complémentaires

- **Newsletter** (gratuit jusqu'à 300 e-mails par jour avec Brevo) : créer un compte sur brevo.com, créer un formulaire d'inscription avec double confirmation et un champ `REGION`, puis coller l'adresse du formulaire dans `config/site.yaml` (`newsletter_url`). Renseigner aussi `site_url` avec l'adresse publique du site. Chaque semaine, une lettre prête à envoyer est générée par région dans `newsletter/<region>.html` : il suffit de l'importer dans une campagne Brevo envoyée au segment de la région.
- **Présidentielle 2027** : les fiches candidats se remplissent dans `config/elections.yaml`, toutes avec la même structure. Aucun fait sans source datée, et chaque fait est classé par niveau (condamnation définitive, non définitive, mise en examen, enquête, accusation).
- **Période électorale** : ne pas publier de sondage la veille ni le jour du scrutin, et aucun résultat avant 20 h le jour du vote. Les titres collectés suivent déjà ces règles chez les médias, mais il faut y penser si vous ajoutez du contenu vous-mêmes.

## Après le premier lancement

Ouvrir la page « Sources » du site : elle indique quels flux répondent. Pour les médias marqués « indisponible », lancer en local `python -m libra.verifier`, qui teste chaque flux et propose l'adresse trouvée automatiquement. Il suffit ensuite de corriger `config/medias.yaml`.

## Ajouter des médias

Ajouter une ligne dans `config/medias.yaml`. Si l'adresse du flux RSS n'est pas connue, mettre seulement l'adresse du site (`site:`) : le programme cherche le flux tout seul.

## Compléter le comparatif des peines

Le fichier `config/peines.yaml` contient les peines maximales, chacune avec sa source officielle. Les cases à `null` s'affichent « à compléter ». N'ajouter une valeur qu'avec un lien vers le texte de loi officiel. Revérifier les valeurs au moins une fois par an.

## Ce qui tourne

| Étape | Fichier | Rôle |
|---|---|---|
| Collecte | `libra/collecte.py` | lit les flux RSS, garde titre, lien, date (30 jours) |
| Localisation | `libra/localisation.py` | rattache chaque article à une commune (référentiel INSEE via geo.api.gouv.fr) |
| Sujets | `libra/regroupement.py` | regroupe les articles qui parlent du même événement, sans IA, puis réunit les sujets en double (nom propre rare commun) |
| Résumés | `libra/resume.py` + `relais_ia.py` | résumé neutre par IA, en passant d'un fournisseur gratuit à l'autre |
| Peines | `libra/peines.py` | repère les condamnations et affiche le comparatif |
| Site | `libra/site.py` + `site/templates` | génère les pages HTML et les données de la recherche |
| Ma ville, recherche | `site/static/app.js` | sections région et local, géolocalisation, recherche, tout dans le navigateur |

Tester sans internet : `python -m tests.test_hors_ligne` et `python -m tests.test_fusion`.

## Règles respectées

- Droit voisin des éditeurs de presse : seul le titre est affiché (très court extrait), avec le média et la date, jamais le texte des articles. Seuls les articles sont des liens sortants (nouvel onglet, Libra reste ouvert) ; les autres liens vers d'autres sites sont transformés en citations à la génération, sauf « Signaler une erreur ».
- Aucun cookie, aucun traceur, aucune police chargée depuis un site tiers : pas de bandeau de consentement nécessaire.
- Résumés signalés comme générés par IA, avec renvoi systématique aux articles d'origine.
- Présomption d'innocence rappelée sur toutes les pages qui parlent d'une affaire judiciaire.
- Mentions légales anonymes (éditeur non professionnel) et page données personnelles fournies.

## Signaler une erreur

Chaque page sujet a un lien « Signaler une erreur » qui ouvre un signalement public prérempli dans ce dépôt (onglet Issues). Chaque demande accompagnée d'une source est examinée.

## Vrai ou faux

`libra/verifications.py` lit les rubriques de vérification des faits (Les Décodeurs, CheckNews, Vrai ou Fake, Fake Off) pour la page « Vrai ou faux » et l encart de l accueil. Elles ne sont pas comptées comme des médias à part, pour ne pas fausser le classement des sujets.
