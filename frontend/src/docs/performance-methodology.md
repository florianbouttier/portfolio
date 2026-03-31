# Methodologie de performance

## Pourquoi cette page existe

Le dashboard compare plusieurs vues de performance qui ne racontent pas exactement la meme chose :

- `Portfolio return` : performance locale du portefeuille selectionne, hors impact FX.
- `SPY return` : benchmark replique avec le meme timing de trades.
- `Excess return` : portefeuille moins benchmark.
- `FX effect` : impact de la traduction devise -> EUR.
- `EUR total` : performance finale apres ajout de l'effet FX.

L'objectif est que les graphes, tableaux et waterfall racontent maintenant la meme histoire de calcul sur la fenetre choisie.

## Sources de donnees

- Transactions : achats, ventes, dividendes, depots, retraits, frais, taxes, splits.
- Prix : series de cloture quotidiennes par symbole.
- FX : series quotidiennes de conversion vers la devise de base, en general `EUR`.
- Snapshot de positions : utile pour la vue de book actuelle, pas pour recalculer l'historique de performance.

## Vocabulaire

- `External flow` : cash qui entre ou sort du portefeuille depuis l'exterieur.
  - exemples : `DEPOSIT`, `WITHDRAWAL`
- `Internal flow` : cash genere ou consomme a l'interieur du portefeuille sans changer le capital apporte de l'exterieur.
  - exemples : `DIVIDEND`, `FEE`, `TAX`
- `Trade flow` : cash mobilise par un achat ou une vente de titre.
  - achat : sortie de cash interne
  - vente : entree de cash interne
- `Local return` : performance du titre ou du portefeuille dans sa devise native, avant effet de change.
- `FX effect` : variation de valeur due uniquement au taux de change.

## Serie quotidienne portefeuille

La serie portefeuille est calculee en close-to-close.

Pour un jour $t$ :

$$
\mathrm{daily\_return}_t
=
\frac{
value_t - value_{t-1} - \mathrm{flow\_adjust}_t + \mathrm{internal\_flow}_t
}{
value_{t-1}
}
$$

Avec :

- $value_t$ : valeur de marche du sleeve selectionne a la cloture de $t$
- $\mathrm{flow\_adjust}_t$ :
  - portefeuille complet : $\mathrm{external\_flow}_t$
  - selection de symboles : $\mathrm{trade\_flow}_t$ des titres selectionnes
- $\mathrm{internal\_flow}_t$ : dividendes, frais, taxes et frais de trade

Interpretation :

- un depot ne doit pas creer artificiellement de performance
- un achat finance par du cash deja present dans le portefeuille ne doit pas etre traite comme une perf
- un dividende oui, car il enrichit le portefeuille sans apport externe
- des frais et taxes detruisent de la perf

## Serie benchmark

Le benchmark n'utilise pas les depots/retraits reels comme s'ils etaient des gains.

Le principe est :

- on observe le timing des achats/ventes du portefeuille selectionne
- on injecte ces memes flux dans un portefeuille fictif investi sur le benchmark, par defaut `SPY`
- on calcule ensuite la serie benchmark close-to-close

Cette vue repond a la question :

`si j'avais deploye le meme capital aux memes dates sur SPY, qu'aurais-je obtenu ?`

## Decomposition locale + FX sur une fenetre

La decomposition de fenetre repose maintenant sur un panel commun journalier par symbole.

Pour chaque symbole et chaque jour :

$$
\mathrm{local\_numerator\_local}_t
=
value^{\mathrm{local}}_t
- value^{\mathrm{local}}_{t-1}
- \mathrm{trade\_flow}^{\mathrm{local}}_t
+ \mathrm{internal\_flow}^{\mathrm{local}}_t
$$

Puis :

$$
\mathrm{local\_step\_pnl}^{\mathrm{base}}_t
=
\mathrm{local\_numerator\_local}_t \times fx_{t-1}
$$

$$
\mathrm{fx\_step\_pnl}^{\mathrm{base}}_t
=
\left(
value^{\mathrm{local}}_t
- \mathrm{trade\_flow}^{\mathrm{local}}_t
+ \mathrm{internal\_flow}^{\mathrm{local}}_t
\right)
\times
\left(
fx_t - fx_{t-1}
\right)
$$

Enfin :

$$
\mathrm{total\_step\_pnl}^{\mathrm{base}}_t
=
\mathrm{local\_step\_pnl}^{\mathrm{base}}_t
+
\mathrm{fx\_step\_pnl}^{\mathrm{base}}_t
$$

Ces trois proprietes sont voulues :

- la somme des $\mathrm{local\_step\_pnl}^{\mathrm{base}}$ par symbole redonne exactement le `local subtotal`
- la somme des $\mathrm{fx\_step\_pnl}^{\mathrm{base}}$ par devise redonne exactement l'effet FX
- `local subtotal + FX = EUR total`

## Pourquoi un titre peut apparaitre en cours de periode sans avoir vendu l'ancien

Le graphe de composition montre des **poids relatifs**, pas les quantites.

Donc :

- si `NVDA` pesait 100% au debut
- puis `GOOGL` est achete le 3 mars
- alors le poids de `NVDA` baisse mecanquement
- meme si aucune action `NVDA` n'a ete vendue

Une baisse de poids ne veut donc pas dire vente.
Elle peut venir de :

- achat d'un nouveau titre
- renforcement d'une autre ligne
- sous-performance relative d'un titre
- surperformance relative d'un autre

## Cas metier geres

### Achat

- `quantity_delta > 0`
- le cash sort du portefeuille interne
- l'achat lui-meme n'est pas une performance
- la performance commence a partir de l'exposition de marche apres l'entree en position

Point important :

- un titre achete en cours de fenetre peut maintenant apparaitre dans le `window impact`
- meme si sa $\mathrm{start\_value}^{\mathrm{base}}$ a la date de debut etait `0`
- sa contribution vient des jours suivants, pas d'un faux rendement cree le jour d'achat

### Vente

- `quantity_delta < 0`
- la vente transforme une exposition en cash interne
- la perf de marche jusqu'a la vente reste attribuee au titre
- apres la vente, la ligne cesse de contribuer

### Renforcement

- meme logique qu'un achat supplementaire
- le trade ne cree pas de perf a lui seul
- seule la variation de prix du capital deja expose cree de la perf

### Allegement

- meme logique qu'une vente partielle
- on retire une partie de l'exposition
- le reliquat continue a contribuer ensuite

### Dividende

- traite comme `internal_flow`
- augmente la performance sans etre un apport externe
- peut rester visible meme si le prix du titre ne bouge pas ce jour-la

### Frais et taxes

- traites comme `internal_flow` negatif
- diminuent la performance
- les frais de trade sont bien reintegres dans la mesure de perf, pour que l'achat/vente ne soit pas confondu avec du rendement

### Split

- modifie la quantite
- ne doit pas creer artificiellement de perf
- l'effet economique vient ensuite des prix de marche

### Depot / retrait

- traites comme `external_flow`
- changent la taille du portefeuille
- ne doivent pas etre lus comme des gains ou des pertes

### Reinvestissement

Le cas typique :

- dividende recu
- cash reutilise pour acheter autre chose

Lecture correcte :

- le dividende compte comme performance interne
- l'achat suivant est un redeploiement de cash, pas une nouvelle performance
- la nouvelle ligne contribue ensuite a partir de ses variations de marche

## Comment lire les widgets

### Cumulative local return

- base 0% au close du jour de debut
- montre la performance du portefeuille selectionne hors FX

### Drawdown

- mesure l'ecart au plus haut precedent de la serie cumulee

### Portfolio weights over time

- montre la repartition relative des valeurs investies
- ne montre ni les quantites, ni les flux cash

### Window impact

Ordre de lecture :

1. chaque barre titre = contribution locale du titre sur la fenetre
2. `Local subtotal` = somme des contributions locales
3. `FX translation` = effet devise vers EUR
4. `EUR total` = resultat final

Important :

- une ligne a $\mathrm{start\_value}^{\mathrm{base}} = 0$ peut quand meme contribuer si elle a ete achetee pendant la fenetre
- c'est normal et voulu

### Currency detail

- regroupe les titres par devise
- separe la perf locale de l'effet de change

## Filtres de symboles

Les filtres `include_symbols` et `exclude_symbols` sont appliques de facon coherente sur :

- la serie portefeuille
- les metrics
- le benchmark replique
- la composition
- le holdings snapshot
- la decomposition de fenetre
- la vue activity / changes

Consequence :

- si tu demandes `include=NVDA,GOOGL`
- alors la perf, la composition et le waterfall parlent bien de ce sous-ensemble
- pas d'un autre portefeuille cache

## Limites connues

- La serie portefeuille locale reste agregee sur le sleeve selectionne. Sur des selections multi-devises, la lecture `local return` est une vue economique utile mais moins intuitive qu'une comptabilite 100% base-currency.
- Les calculs sont quotidiens en close-to-close. Ce n'est pas une attribution intraday tick par tick.
- Si un prix ou un taux FX manque, le moteur peut forward-fill pour eviter des trous de serie.
- Le benchmark est une replication de timing, pas une simulation parfaite de carnet, de slippage ou de fiscalite benchmark.

## Audit cible du cas mars 2026

Cas regarde :

- compte `CTO`
- `2026-03-01` -> `2026-03-31`
- `include_symbols=NVDA,GOOGL`
- `exclude_symbols=WBD`

Constats :

- `NVDA` etait deja en portefeuille au debut
- `GOOGL` entre en cours de periode
- il n'y a pas eu de vente `NVDA`
- si le poids de `NVDA` baisse, cela peut venir de l'entree de `GOOGL`, pas d'une vente

Bug corrige :

- l'ancien `window impact` ignorait les titres dont la valeur de debut de fenetre etait `0`
- donc un achat en cours de periode pouvait disparaitre du waterfall
- le total local du waterfall ne recollait alors plus avec le total local du portefeuille

Comportement corrige :

- les titres achetes pendant la fenetre restent visibles
- la somme des contributions par titre recolle avec le `Local subtotal`
- la decomposition locale recolle avec la decomposition devise

## Lecture recommandee

Si tu veux comprendre une periode :

1. regarde la serie cumulative locale
2. regarde la composition pour voir si un nouveau titre est entre
3. regarde le `window impact` pour savoir qui explique la perf locale
4. regarde `currency detail` pour savoir ce qui vient du FX
5. compare enfin au benchmark replique

Cette sequence evite de confondre :

- changement de poids
- changement de quantite
- performance locale
- effet de change
- effet de timing vs benchmark
