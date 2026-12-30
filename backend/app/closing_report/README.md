# Bilan quotidien du CTO

Une image privée, produite localement, sans démarrage du site. Le
[prompt Dot](DOT.md) propose deux passages. Aucune planification n’est installée.
Dot doit pouvoir exécuter le programme sur le Mac et lire le PNG. Le canal
IBKR en lecture seule sert uniquement pour une estimation du soir si le relevé
final manque.

## Exécution

Installer les dépendances du backend avec `make backend-install` à la racine
si nécessaire. Pillow utilise Helvetica Neue sur le Mac et DejaVu Sans ailleurs.
Depuis la racine, pour une séance donnée, remplacer la date dans la commande.

```sh
cd backend
../.venv/bin/python -m app.closing_report --date 2025-03-10
```

Le fichier est écrit de manière atomique dans
`~/Library/Application Support/AlphaRank/reports/`, en lecture et écriture pour
le propriétaire seul. `--output-dir` accepte un dossier privé hors dépôt.
Les fichiers provisoires portent le suffixe `-provisoire`. Une nouvelle génération
confirmée pour la même séance remplace son propre fichier.

| Mode | Séance retenue |
|---|---|
| `--date AAAA-MM-JJ` | Date exacte, déjà clôturée, avec deux relevés Flex |
| `--mode soir` | Séance du jour à New York, dans l’heure qui suit la clôture, y compris anticipée |
| `--mode matin` | Veille civile à Paris, relevés Flex uniquement, y compris le vendredi pour le samedi |

Seul un code de sortie 0 accompagné du chemin PNG permet la diffusion.
`PAS_DE_SEANCE` et `HORS_CRENEAU` indiquent un passage sans image. Le code 3
signale un relevé manquant. Le code 2 bloque la diffusion en cas de donnée
invalide, d’indice indisponible ou d’échec de rapprochement.

## Sources et calculs

- `market.py` sélectionne deux séances consécutives du NYSE. Il lit les deux
  clôtures de l’indice de prix S&P 500 en USD (`^GSPC`, Yahoo Finance, hors
  dividendes). Seules les dates sont envoyées avec le symbole public.
- `flex.py` lit les relevés quotidiens du seul compte étiqueté CTO dans les
  deux archives locales récentes utilisées par Today Focus. La valeur retenue
  est la somme des titres et du solde comptable par devise, sans intérêts ni
  dividendes à recevoir. Le PEA reste séparé.
- `broker.py` accepte le format IBKR décrit dans le prompt via `--mode soir
  --mcp-stdin`. Il contrôle l’heure de capture (moins de 15 minutes), les
  soldes EUR et USD et les valorisations (écart maximal de 0,25 % par devise
  entre appels sur les titres, avec une tolérance minimale de deux centimes).
  Le taux et les prix sont ceux de la capture, susceptibles de varier après
  clôture. Les commissions sont supposées en devise de cotation dans ce mode.
- `performance.py` calcule le gain de chaque ligne en euros par différence
  de valorisation, plus ventes, moins achats, frais et taxes, avec les revenus
  encaissés rattachables. Les opérations du jour sont converties au taux final.
  La performance de ligne rapporte ce gain à la valeur de départ augmentée des
  achats bruts. La contribution en points divise le gain par la valeur initiale
  du CTO, liquidités incluses, puis multiplie par 100.
- Les liquidités portent le change sur leur solde initial, le résultat des
  conversions de devises et les mouvements non attribués aux titres. Pour la
  lecture en USD constants, les taux restent ceux du départ, les deux jambes
  des conversions sont neutralisées et les frais restent imputés. L’indice en
  euros inclut le même mouvement du dollar que le portefeuille.
- `image.py` reprend le graphique en cascade de Today Focus. Les titres sont
  ordonnés par impact absolu en euros. Chaque barre ajoute la contribution à
  change constant. Elle affiche la performance en devise de cotation en %
  et la contribution en points. Les petites barres gardent leur hauteur
  exacte et leurs chiffres sont décalés vers l’extérieur. Les gains sous
  chaque titre sont en euros au taux initial. La ligne des liquidités apparaît
  pour un revenu ou des frais hors change. Leur change reste dans « Change ».
  Les totaux et les écarts sont calculés avant arrondi à une décimale.

### Comment lire les devises

On note `q0` et `q1` la valeur en euros d’une unité de devise aux deux
clôtures. Pour l’euro ces taux valent 1. Pour le dollar il s’agit d’euros
par dollar, l’inverse du nombre de dollars par euro.

1. **Local** additionne les gains de chaque ligne dans sa devise de cotation,
   convertis en euros à `q0`. Sur une ligne achetée pendant la séance,
   on part du prix payé, commissions déduites du gain. La performance est
   calculée sur le capital de la ligne. La contribution utilise le capital
   initial du compte entier. Le gain en USD constants est le résultat local
   en euros divisé par `q0_USD`.
2. **Change** est la différence entre résultat en euros et résultat local.
   Elle inclut la revalorisation des positions et des liquidités en devises,
   ainsi que la différence entre le cours exécuté sur les conversions et le
   cours final. Les deux montants échangés entre devises restent internes au
   CTO. Leurs commissions sont des frais. On peut contrôler le change en
   additionnant, pour chaque devise, le solde de départ en espèces et les
   titres de fin de journée augmentés de leurs flux signés, multipliés par
   `q1 - q0`. Ajouter les autres flux hors conversions multipliés par
   `q1 - q0` puis les deux jambes des conversions valorisées à `q1`.
3. **Total** mesure la variation du compte en euros. Pour obtenir le rendement
   en dollars courants, utiliser `(valeur1_EUR / q1_USD) / (valeur0_EUR / q0_USD) - 1`.
   C’est une autre mesure que le rendement à taux fixes. L’indice de prix
   S&P 500 est lu en USD puis converti en euros via
   `(indice1 / indice0) × (q1_USD / q0_USD) - 1`.

La devise de cotation indique comment valoriser la ligne chez le courtier.
Un ETF coté en euros peut détenir des titres étrangers. Leurs effets de change
restent alors dans le cours en euros, y compris dans « Local ». Le programme
ne tente pas de décomposer les devises des actifs internes aux fonds.

Le programme vérifie les quantités, les mouvements de trésorerie par devise,
les poids et la somme des gains à un demi-centime près. Il bloque notamment les
apports et retraits, les opérations sur titres, les ventes à découvert et les
allers-retours sur un instrument absent des deux inventaires. Un cours ou un
relevé manquant ne sont jamais remplacés par des données de démonstration.

## Tests hors ligne

Depuis la racine du dépôt, exécuter les contrôles sur des comptes synthétiques.

```sh
cd backend && ../.venv/bin/python -m pytest -q tests/test_closing_*.py
```
