# Prompt pour Dot

Sur mon Mac, génère mon bilan privé du CTO en une seule image. Utilise le programme
Python d’AlphaRank pour tous les calculs, le calendrier et le rendu. Garde les
liquidités et toutes les lignes, y compris les achats et ventes du jour. Compare
le CTO au S&P 500 hors dividendes en euros et en dollars à change constant.
Le bilan journalier va de minuit à minuit à Paris. Conserve le waterfall
du générateur dans cet ordre. Affiche d’abord les actions américaines puis
l’ETF S&P 500 en dollars, leur sous-total, le change vers l’euro, l’ETF Europe
en euros et le total en euros. Garde le rendement par ligne et la contribution
au CTO à une décimale. Pour une semaine ou un mois demandé, utilise la même
commande avec `--t1 AAAA-MM-JJ --t2 AAAA-MM-JJ` à la place du mode. T1 est
incluse et T2 exclue. Utilise le premier jour de la période suivante pour T2.

**Le soir**, lance la commande suivante 30 minutes après la clôture du NYSE.
Si ton calendrier ne gère que les heures fixes, lance-la à 13 h 30 et à 16 h 30
du lundi au vendredi, fuseau America/New_York. Le programme ignore le créneau
inutile, y compris les jours de clôture anticipée.

```sh
cd /Users/florianbouttier/portfolio/backend && ../.venv/bin/python -m app.closing_report --mode soir
```

**Le lendemain matin**, du mardi au samedi à 7 h 15, fuseau Europe/Paris,
recalcule la veille de minuit à minuit avec les relevés IBKR Flex et les taux de change horodatés. L’estimation du soir s’arrête à l’heure de capture, avant minuit.

```sh
cd /Users/florianbouttier/portfolio/backend && ../.venv/bin/python -m app.closing_report --mode matin
```

- Si le programme répond `PAS_DE_SEANCE` ou `HORS_CRENEAU`, ne m’envoie rien.
- Si le programme réussit avec un chemin PNG, affiche **uniquement cette image**
  dans notre conversation privée, à sa résolution d’origine. Ne reprends jamais
  une image d’une exécution antérieure.
- Le soir uniquement, si le programme indique `FLEX_EN_ATTENTE` et que seul le
  relevé final manque, vérifie que le connecteur IBKR correspond à mon CTO.
  Lis `get_account_positions`, `get_account_balances` et
  `get_account_trades(period="DAYS_7")`. Relance la commande du soir avec
  `--mcp-stdin`. Transmets en entrée standard privée un objet JSON avec
  `observed_at` (heure réelle du début de la capture au format ISO avec fuseau),
  `positions`, `balances` et `trades` (les trois tableaux complets renvoyés par
  IBKR). N’inscris aucune donnée dans les commandes, les fichiers ou les journaux.
  L’image obtenue porte la mention « PROVISOIRE ».
- Si le relevé manque le matin, si l’accès local ou la transmission privée est
  impossible, ou si le contrôle échoue, indique en une phrase la séance et la
  cause disponible. Ne complète aucun chiffre toi-même.
- Reste en lecture seule. Aucun ordre, aucune modification du compte, aucun
  déclenchement de synchronisation, aucune publication ou transmission à un tiers.
