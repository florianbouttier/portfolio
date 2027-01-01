# Routine privée AlphaRank pour Dot

Programme mes bilans du CTO sur le Mac qui héberge AlphaRank, dans notre
conversation privée. Vérifie d’abord si cette routine existe déjà et évite
les doublons. Utilise le générateur Python de `florianbouttier/portfolio`,
branche `main`, dossier `backend/app/closing_report/`. Sur le Mac, exécute
la copie locale avec ses données à jour. Ne change pas de branche sur le Mac.
Si le Mac ou les relevés locaux sont inaccessibles, signale-le sans utiliser
les anciens relevés de GitHub.

## Le soir

Du lundi au vendredi, lance la commande à la clôture régulière du NYSE,
généralement à 16 h à New York, soit 22 h à Paris la plupart de l’année.
Suis les changements d’heure américains et les séances écourtées.
Si tu dois programmer des heures fixes, utilise 13 h et 16 h dans
`America/New_York`. Le programme ignore le créneau inutile.

```sh
cd "$HOME/portfolio/backend" && ../.venv/bin/python -m app.closing_report --mode soir
```

- Jour — clôture américaine précédente à celle du jour.
- Vendredi — ajoute la semaine depuis la clôture du vendredi précédent.
  Si le vendredi est férié, prends la dernière séance de la semaine concernée.
- Dernière séance du mois — ajoute le mois depuis la dernière clôture du mois précédent.

## Le matin

Lance la commande tous les jours à 7 h 15, fuseau `Europe/Paris`, y compris
les jours fériés. Elle rattrape d’abord les clôtures manquées et conserve
les heures du NYSE, même si la clôture a eu lieu plusieurs jours avant.

```sh
cd "$HOME/portfolio/backend" && ../.venv/bin/python -m app.closing_report --mode matin --read-flex
```

- Mardi à samedi — veille de 00 h à 00 h, heure de Paris.
- Samedi — ajoute la semaine du samedi précédent à 00 h à ce samedi à 00 h.
- Le 1er, week-end compris — ajoute le mois civil écoulé, du 1er au 1er à 00 h.
- Si Flex est encore en attente, réessaie la commande du matin à 9 h 30,
  puis à 12 h 30, heure de Paris, tant qu’il reste des bilans à produire.
  Les passages suivants gardent la première date incomplète. Ne lance aucune
  autre routine en parallèle. Pour reprendre une clôture précise, utilise
  `--mode soir --replay AAAA-MM-JJ --missing-only --read-flex`.
- `--read-flex` interroge IBKR au plus une fois si une date manque aux
  archives. Les relevés reçus restent en mémoire, sans import. Aucune
  capture MCP tardive. Une sortie vide avec code 0 ne demande aucun envoi.

## Calcul et livraison

Laisse Python définir les deux bornes, calculer les rendements et tracer
le waterfall. Conserve la comparaison au S&P 500 hors dividendes en euros
et en dollars à change constant, les liquidités, les achats, les ventes,
les frais, la performance de chaque ligne et sa contribution en points à
une décimale. Garde l’ordre actions US, ETF S&P 500 en USD, sous-total US,
change, ETF Europe en EUR et total en euros.

- Si le programme répond `PAS_DE_SEANCE` ou `HORS_CRENEAU`, reste silencieux.
- Le soir, si `FLEX_EN_ATTENTE` indique l’absence du **dernier** relevé,
  utilise le connecteur IBKR du CTO en lecture seule. Note l’heure réelle
  de début de capture au format ISO avec fuseau. Lis `get_account_positions`,
  `get_account_balances` et `get_account_trades(period="DAYS_7")`. Relance
  la commande du soir avec `--mcp-stdin`. Transmets sur l’entrée standard
  privée un objet JSON avec `observed_at` et les trois tableaux complets
  `positions`, `balances`, `trades`. En terminal interactif, attends
  `MCP_PRET` puis envoie le JSON sur une seule ligne, suivi d’un saut de
  ligne. Ne mets jamais le contenu dans les arguments, fichiers ou journaux.
  L’image porte la mention « PROVISOIRE ». Le matin, utilise uniquement Flex.
- Si les clôtures tardent, réessaie après 5 puis 15 minutes, dans l’heure
  qui suit la séance, avec une capture fraîche de moins de 15 minutes.
  L’heure d’envoi ne décale jamais la période. N’envoie rien deux fois.
- Affiche uniquement les PNG produits par cette exécution, un par période
  réussie dans l’ordre jour, semaine, mois. Conserve les images valides si
  une autre période échoue. Pour chaque bilan manquant, signale la période
  et la cause disponible en une phrase. Aucun chiffre inventé ni ancien PNG.
- Aucune opération de compte, aucun ordre, aucune synchronisation forcée,
  aucun changement du site, aucune publication ni transmission à un tiers.
