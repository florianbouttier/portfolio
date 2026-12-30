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
- `image.py` classe les lignes par gain en euros et arrondit après calcul
  des totaux. Les barres représentent la contribution en euros autour de zéro.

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
