# Bilan du CTO entre deux minuits

Le [prompt Dot](DOT.md) utilise le même générateur Python pour l’estimation
du soir et le bilan du matin. Le rendu tient sur un seul PNG privé. Le module
ne lance ni site, ni synchronisation, ni planification.

## Commandes

Depuis la racine, installer les dépendances avec `make backend-install` si
nécessaire. Pillow utilise Helvetica Neue sur le Mac et DejaVu Sans ailleurs.
Exemples pour une journée, une semaine et un mois civil.

```sh
cd backend
../.venv/bin/python -m app.closing_report --date 2025-03-10
../.venv/bin/python -m app.closing_report --t1 2025-03-24 --t2 2025-03-31
../.venv/bin/python -m app.closing_report --t1 2025-03-01T00:00:00+01:00 --t2 2025-04-01T00:00:00+02:00
```

- `period.py` applique **[T1, T2[** à tous les mouvements. Une date signifie
  minuit à Paris. Les horodatages ISO avec fuseau doivent correspondre à un
  minuit parisien. `--date X` va du début de X au début du lendemain, même
  si la journée compte 23 ou 25 heures. Pour un mois, prendre le premier jour
  du mois suivant comme fin. Les calculs utilisent directement les deux
  inventaires et tous les flux de la période. Additionner les rendements
  journaliers donnerait une base de contribution différente.
- Pour un historique, l’horloge ne sert qu’à refuser une fin future ou à
  choisir la veille en mode matin. À données identiques, avancer l’horloge
  après T2 ne change ni les taux demandés ni le rapport. Le calendrier de
  marché et les heures des opérations déterminent ce qui est connu aux bornes.
  Le programme ne remplace jamais T2 par l’heure de capture.
- `--mode matin` rapporte la veille civile à Paris. `--mode soir` prépare une
  estimation pendant l’heure qui suit la clôture américaine. Le passage du
  soir s’arrête à l’heure de capture réelle. Il ne peut pas anticiper minuit.
  Ces deux modes suivent le calendrier du NYSE. Les dates explicites peuvent
  aussi couvrir un marché européen ouvert seul, un week-end ou un jour férié.
- `__main__.py` écrit atomiquement le fichier dans
  `~/Library/Application Support/AlphaRank/reports/` ou le dossier privé
  hors dépôt donné par `--output-dir`. Seul le propriétaire peut le lire.
  Les périodes de plusieurs jours ont les deux dates dans le nom. Le suffixe
  `-provisoire` distingue les captures du soir.
- Seul un code 0 **avec un chemin PNG** permet de diffuser le résultat.
  `PAS_DE_SEANCE` et `HORS_CRENEAU` indiquent un passage sans image.
  Le code 3 indique un relevé attendu et le code 2 un contrôle bloquant.
  Ne jamais diffuser un ancien fichier en cas d’échec.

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
  XNYS). `fx.py` inverse le cours `EURUSD=X` pour obtenir les euros par dollar.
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
  ce mode. Les cours provisoires peuvent inclure des variations après séance.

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
