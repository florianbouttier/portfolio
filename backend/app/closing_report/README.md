# Bilan du CTO de clôture à clôture ou de minuit à minuit

Le [prompt Dot](DOT.md) programme deux passages sur le Mac. Le générateur
produit un PNG privé par période, sans modifier le site ni déclencher la
synchronisation IBKR. Le planificateur externe appelle les deux commandes.
Le code sur GitHub seul ne donne pas accès aux relevés actuels du Mac.

| Passage | Jour | Semaine | Mois |
|---|---|---|---|
| Clôture américaine | Clôture précédente → clôture du jour | Vendredi précédent → vendredi | Dernière clôture du mois précédent → dernière clôture du mois |
| 7 h 15 à Paris | Mardi au samedi, 00 h la veille → 00 h du jour | Samedi précédent → samedi à 00 h | Le 1er, du 1er précédent au 1er à 00 h |

`schedule.py` utilise le [calendrier du NYSE](https://www.nyse.com/trade/hours-calendars).
Le soir, la dernière séance de la semaine remplace un vendredi férié, à
chaque borne. Les séances écourtées et les décalages d’heure entre New York
et Paris sont pris en compte. Le matin, le calendrier est civil, y compris
les jours de semaine où seul un marché européen est ouvert. Le 1er du mois
déclenche aussi un rapport le dimanche et le lundi. Les échéances se cumulent.

## Commandes

Depuis la racine, installer les dépendances avec `make backend-install` si
nécessaire. Pillow utilise Helvetica Neue sur le Mac et DejaVu Sans ailleurs.
Exemples pour une journée, une semaine et un mois civil.

```sh
cd backend
../.venv/bin/python -m app.closing_report --mode soir
../.venv/bin/python -m app.closing_report --mode matin
../.venv/bin/python -m app.closing_report --mode matin --read-flex
../.venv/bin/python -m app.closing_report --mode soir --replay 2026-12-31 --missing-only --read-flex
../.venv/bin/python -m app.closing_report --mode soir --replay 2026-12-24
../.venv/bin/python -m app.closing_report --t1 2026-12-24T19:00+01:00 --t2 2026-12-29T22:00+01:00
../.venv/bin/python -m app.closing_report --date 2025-03-10
../.venv/bin/python -m app.closing_report --t1 2025-03-24 --t2 2025-03-31
../.venv/bin/python -m app.closing_report --t1 2025-03-01T00:00:00+01:00 --t2 2025-04-01T00:00:00+02:00
```

- `period.py` exige deux clôtures américaines ou deux minuits parisiens.
  Entre clôtures, les exécutions suivent **]T1, T2]**. L’enchère de T1 est
  déjà dans l’inventaire initial et celle de T2 termine la période. Les
  mouvements postérieurs à chaque clôture sont retirés des soldes et des
  quantités avant valorisation. Entre minuits, la convention est **[T1, T2[**.
  Une date sans heure vaut minuit à Paris, même les jours de 23 ou 25 heures.
  Les rendements et contributions sont recalculés sur toute la période.
- `--mode soir` s’exécute pendant l’heure qui suit la clôture officielle.
  `--mode matin` utilise la date du passage à Paris. `--replay AAAA-MM-JJ`
  rejoue les échéances de cette **date de passage** avec les archives Flex,
  sans capture. Les deux modes refusent une borne future. L’heure de passage
  ou de capture ne remplace jamais T2.
- `__main__.py` écrit atomiquement le fichier dans
  `~/Library/Application Support/AlphaRank/reports/` ou le dossier privé
  hors dépôt donné par `--output-dir`. Seul le propriétaire peut le lire.
  Les périodes de plusieurs jours ont les deux dates dans le nom. Le suffixe
  `-provisoire` distingue les captures du soir.
- Seuls les chemins PNG écrits sur la sortie standard de cette exécution
  sont livrables. Chaque période réussie imprime son chemin, y compris lors
  d’une réussite partielle. `PAS_DE_SEANCE` et `HORS_CRENEAU` sont silencieux
  côté utilisateur. Les erreurs sont sur la sortie d’erreur avec la période.
  Code 3 pour des relevés manquants, 2 pour un contrôle bloquant, 0 sinon.
  Ne jamais parcourir les anciens fichiers pour compléter un envoi.

## Rattrapage des bilans

Chaque matin, `recovery.py` reprend la clôture de la veille puis les
échéances de minuit. Il utilise les mêmes calendriers et les mêmes bornes
que le passage initial. Par exemple, le 1er janvier 2027, il peut produire
les trois clôtures du 31 décembre (jour, semaine et mois) et deux bilans
civils (jour et mois). La semaine civile se termine le samedi 2 janvier.

Dans le dossier privé des rapports, `.next-morning` contient uniquement la
date du premier passage incomplet ou du prochain matin. Le verrou
`.reports.lock` sérialise les tentatives. Si Flex tarde, si un cours manque ou
si un passage est sauté, la reprise continue aux passages du matin suivants,
même le week-end. Un échec ne bloque pas les autres périodes. Un PNG valide,
définitif ou provisoire, sous le nom exact attendu évite une nouvelle émission
automatique. Cette vérification confirme la production locale de l’image.
Seul Dot peut confirmer sa livraison dans la conversation.

Un rejeu explicite avec `--replay` recalcule la date demandée. Utiliser
`--missing-only` pour reprendre seulement les images absentes ou corrompues.
Sur le Mac, `--read-flex` peut compléter les dates absentes avec une seule
lecture de la requête IBKR configurée via `scripts/sync_ibkr.py`. Cette option
est réservée au matin et aux rejeux. Elle ne modifie ni les archives ni les
parquets. Une absence persistante reste signalée par `FLEX_EN_ATTENTE`.
Le déclenchement reste assuré par le planificateur externe.

## Sources et horodatages

- `flex.py` cherche chaque date demandée dans les archives journalières du CTO,
  en gardant la version la plus récente pour chaque date. Une correction par
  IBKR peut donc modifier un historique. Les bornes utilisent les
  derniers cours de clôture IBKR disponibles et les soldes comptables en
  devise. Les jours de week-end reprennent l’inventaire du vendredi.
  Aucun cours de séance prolongée n’est supposé. Les taux récapitulatifs
  Flex servent à vérifier les espèces avant la valorisation aux deux bornes.
- Les horodatages Flex suivent le fuseau du relevé, par défaut New York.
  Les écritures de trésorerie passées après minuit à Paris sont décalées vers
  la bonne période. Les intérêts et taxes sans heure sont affectés à la date
  comptable. Les dividendes sont pris en compte à l’encaissement.
- `market.py` utilise le dernier cours de clôture du S&P 500 de prix hors
  dividendes disponible à chaque borne (Yahoo Finance, `^GSPC`, calendrier
  XNYS). Pour les ETF d’Amsterdam, lorsque le calendrier XAMS termine la
  séance du 24 ou du 31 décembre à 14 h 05, le [fixing Euronext](https://www.euronext.com/media/16687/download)
  intervient entre 14 h 00 et 14 h 00 min 30 s, heure locale. Les échanges
  suivants se font au prix fixé. Un dernier échange entre le début du fixing
  et 14 h 05 doit confirmer le cours journalier non ajusté. La sélection des
  séances terminées et les contrôles des autres places restent inchangés.
- `fx.py` inverse le cours `EURUSD=X` pour obtenir les euros par dollar.
  Chaque taux provient d’une bougie terminée au plus tard à l’instant demandé.
  À une heure ronde comme minuit, on lit la bougie horaire qui vient de
  finir. Le report du taux du vendredi est limité à la fermeture hebdomadaire.
  Entre deux heures rondes, on lit la dernière minute terminée. Les cours
  publics à la minute utilisés sont mémorisés sous
  `~/Library/Application Support/AlphaRank/market/EURUSD/` pour les futurs
  recalculs, sans détail du compte. Si cette minute n’existe plus chez le
  fournisseur ni localement, le bilan s’arrête sans changer de fréquence.
  Seuls les symboles publics et des intervalles de marché sont demandés.
- `broker.py` lit le JSON du connecteur IBKR via `--mode soir --mcp-stdin`.
  La capture doit dater de moins de 15 minutes et suivre la clôture de moins
  d’une heure. Les valeurs des positions et des soldes peuvent différer de
  0,25 % par devise au maximum, avec un minimum de deux centimes de tolérance
  sur les titres. Les commissions sont supposées en devise de cotation dans
  ce mode. Les relevés Flex ont priorité. Si seul le dernier manque, le
  connecteur complète les opérations depuis la fin du dernier relevé. La
  fenêtre de sept jours du connecteur ne limite donc pas le bilan mensuel.
  Les prix en direct contrôlent la cohérence de la capture. Pour le calcul,
  `market.stock_closes` reprend la clôture régulière de chaque titre à T2,
  commune aux images du passage. SXR8 utilise Xetra et IMEU Amsterdam.
  Toute place inconnue, tout cours manquant ou tout écart de trésorerie
  non expliqué, par exemple un dividende absent du connecteur, bloque
  la période concernée. Les cours et la capture doivent être disponibles
  avant la fin du créneau du soir.

## Calcul et lecture du waterfall

Dans `performance.py`, B est la valeur initiale du CTO en euros, liquidités
comprises. q1 et q2 sont les euros par dollar à T1 et T2. Le rendement d’une
ligne rapporte son gain net de frais et taxes à la valeur de départ augmentée
des achats bruts. Le dénominateur des contributions est toujours le CTO entier.

1. **Actions américaines**. Gain en dollars égal à la valeur finale moins
   la valeur initiale, plus ventes et revenus, moins achats, frais et taxes.
   Contribution en points égale à `100 × gain USD / (B / q1)`.
2. **ETF S&P 500**. La part iShares identifiée par son ISIN, ou SXR8 si le
   connecteur ne fournit que le symbole, reste comptabilisée en euros chez
   IBKR. Pour la barre en dollars, diviser les valorisations en euros par
   q1 et q2 respectivement. Chaque achat, vente ou commission en euros utilise
   son propre taux à l’exécution. Le prix de l’indice ne remplace jamais celui
   de l’ETF. Il s’agit d’une contre-valeur en USD, pas d’une cotation américaine
   simultanée. Le sous-total US repart de zéro.
3. **Change**. Revaloriser les titres et les espèces USD de fin de période
   de q1 à q2, ajouter les jambes des conversions internes évaluées à q1 et
   retirer le montant reclassé lors du passage du fonds S&P 500 en USD.
   Cette décomposition compte le change une seule fois. La barre a pour
   contribution `100 × effet de change EUR / B`.
4. **Europe**. IMEU garde sa performance en euros, y compris les fluctuations
   de devises internes à ce fonds. Contribution en points égale à
   `100 × gain EUR / B`. Les revenus et frais des liquidités non rattachés à
   un titre ont leur propre barre lorsqu’ils existent.
5. **Total**. La somme des contributions hors sous-totaux doit retrouver
   `100 × (valeur finale EUR / B − 1)`. Le comparatif en USD à change constant
   inclut aussi l’Europe convertie à q1. Le S&P 500 en euros utilise
   `(indice final / indice initial) × (q2 / q1) − 1`.

`image.py` utilise les valeurs exactes pour les barres et arrondit les
pourcentages et points à une décimale. Les gains sont en dollars avant la
barre Change, en euros ensuite. Les petites barres gardent leur hauteur
exacte avec leurs chiffres à proximité.

La ligne des liquidités USD montre leurs montants et poids aux deux bornes.
Un achat échange des espèces contre des titres. Seule la variation du titre
depuis l’exécution entre dans le gain, frais déduits. Le cash non rémunéré
reste dans le capital initial et contribue pour zéro en USD. Les intérêts et
frais éventuels figurent séparément du change. Comparer le cash à un placement
hypothétique dans l’indice est une simulation distincte du rendement comptable.

Les contrôles portent sur les relevés intermédiaires, les quantités, les
mouvements de trésorerie par devise, les poids et la somme des gains à un
demi-centime près. Le module bloque notamment les apports et retraits,
une valeur initiale nulle, les opérations sur titres, les ventes à découvert, une exécution de titres
après minuit nécessitant un autre inventaire et tout taux introuvable.
Les tests utilisent uniquement des comptes synthétiques.

```sh
cd backend && ../.venv/bin/python -m pytest -q tests/test_closing_*.py
```
