# Vietnam · 3–22 janvier 2027

[Voyage](https://alpharank.net/voyage/) est un service indépendant du Hub sur le [Mac](MAC.md). Le lien ← Accueil revient à AlphaRank. Le service ne dépend ni du build Vite, ni du portefeuille. Ne jamais copier ce dossier dans le build public.

## Avant le départ

1. Dans Safari sur iPhone, ouvrir Voyage, toucher Partager puis Sur l’écran d’accueil. Activer Ouvrir comme app web si proposé et ajouter l’icône.
2. Ouvrir **depuis l’icône avec Internet** et attendre **Prêt hors ligne** sur la photo. Fermer puis rouvrir en mode avion pour vérifier le programme, la carte, les adresses et le change. Refaire ce contrôle après une suppression du stockage Safari ou si l’app signale un cache incomplet.

La carte schématique et les listes fonctionnent sans réseau. Les liens externes et le carnet demandent une connexion. Aucun guidage hors ligne. À la prochaine ouverture connectée, le navigateur peut préparer une nouvelle version, utilisée à la réouverture.

## Carnet sans mot de passe

Depuis l’icône Vietnam, ouvrir Carnet avec Internet et coller le lien individuel complet depuis le message d’origine. Toucher **Activer cet iPhone** une fois. Le carnet rouvrira les réservations et les notes dans cette même app jusqu’au 24 janvier 2027 inclus, heure de Paris, sauf révocation ou effacement des données par le navigateur.

Un aperçu du lien ne suffit pas à l’activer. Pour une app déjà installée, éviter de valider dans Safari. La session Safari reste distincte de celle de l’app. Les prestataires conservent leurs propres contrôles. Les [instructions Mac](MAC.md) décrivent la création et la révocation des liens hors du dépôt.

## Sources et séparation des accès

- Le programme, les recommandations publiques et les crédits des sept photos sont dans `programme.html`. Conserver les liens par étape, mettre à jour les dates de contenu et garder les horaires provisoires signalés. `programme.js` détermine le jour au Vietnam avec `Asia/Ho_Chi_Minh`. Les dates de départ et de retour à Paris sont locales. Le volet public Résas affiche les horaires locaux, les gares, les terminaux et les liens publics dans l’ordre du voyage. Les intitulés de carte, heures et étapes sont communs au carnet via `trajets.js`. Les valeurs `until` pilotent le changement de raccourci et ne constituent pas des horaires de départ ou de sortie d’hôtel.
- La fiche d’une étape se partage uniquement via son identifiant non personnel. Le lien vers `prive#trajet-…` ouvre la même page privée avec le compte Voyage propre à chacun. Dans le carnet, « Confirmé » exige une confirmation explicite, « Vol renseigné » signale des informations de vol et « À confirmer » signifie que le carnet ne tranche pas. Les sites des prestataires gèrent eux-mêmes leurs accès. Ne jamais saisir leurs codes dans AlphaRank.
- L’itinéraire privé est injecté par le serveur dans la réponse authentifiée de `prive`, depuis un fichier local auprès du journal, sans route de téléchargement. Les boutons Booking et de gestion des compagnies restent dans `journal.js`. Aucun lien ne contient de code personnel. Le bouton de fiche d’hôtel et l’accès au compte Booking ont des destinations distinctes. Les liens externes sont indisponibles en mode avion.
- `manifest.webmanifest` et `sw.js` sont limités à `/voyage/`. Le serveur injecte dans le worker les empreintes des seules ressources listées dans `PUBLIC_FILES`. Toute modification de ces fichiers change sa version. Le précache anonyme vérifie les empreintes et le caractère public de chaque réponse. Aucune réponse de navigation n’est ajoutée dynamiquement. En cas d’échec, le cache précédent reste disponible. Seuls les caches portant le préfixe propre à Voyage peuvent être purgés.
- `change.js` utilise le [taux de référence ExchangeRate-API](https://www.exchangerate-api.com/docs/free) du jour, avec date de publication affichée en heure du Vietnam. Le taux vérifié intégré est daté du 2 janvier 2027 à 00 h 02 UTC. Actualisation depuis la page publique sans identifiants. Le dernier taux validé et une éventuelle saisie manuelle sont stockés sur l’appareil, jamais les montants. Vérifier tout taux de plus de 48 heures. Il s’agit d’une estimation hors frais bancaires.
- `index.html`, `journal.js`, `journal.css` et `retours` sont privés. Les favoris sont les propositions marquées « Retenue » dans le carnet, sans copie locale. Le serveur vérifie l’accès aux données SQLite et l’origine des écritures. Aucune synchronisation hors ligne. Ne jamais ajouter au programme public de billets, dossiers de réservation, identifiants ou retours privés.

## Vérification

Depuis ce dossier, utiliser le Python de Portfolio avec pytest, Playwright Core déjà installé via NODE_PATH et un navigateur Chrome local via CHROME. Les tests d’écriture n’utilisent que deux comptes temporaires et une base jetable.

```sh
"$PYTHON" -m pytest -q test_hosted.py
node test-change.cjs
node check.cjs
node check-pwa.cjs https://alpharank.net/voyage/
```

`check.cjs` lance le service sur un port local temporaire et vérifie les deux modes d’activation, le redémarrage du navigateur et les écritures partagées. `check-pwa.cjs` accepte aussi une URL locale sur loopback. Il utilise un profil temporaire distinct et des lectures anonymes, relance Chrome hors ligne, vérifie les clés du cache, les liens, le convertisseur, les largeurs mobiles et le retour du réseau. Toujours contrôler aussi la navigation depuis l’accueil public. La recette [Render](HEBERGEMENT.md) est une archive hors production et ne décrit pas cette PWA.
