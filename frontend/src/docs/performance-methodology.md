# Methodologie de performance

## Resume executif

Le dashboard utilise maintenant une logique unifiee :

- `Portfolio local return`
- la courbe cumulative locale
- le drawdown local
- le `Local subtotal` du `Window impact`
- les contributions par actif du waterfall

racontent la **meme** histoire mathematique.

Le point cle est le suivant :

- on ne calcule plus la decomposition locale en faisant `PnL cumule / capital du premier jour`
- on calcule d'abord une **serie quotidienne locale flow-adjusted**
- puis on relie chaque contribution quotidienne d'actif a la performance locale finale de la fenetre

En pratique :

- un titre achete en cours de periode peut contribuer meme s'il valait `0` au debut
- un dividende ou une taxe peut contribuer meme si la ligne est deja sortie du portefeuille
- un flux sans ticker explicite apparait comme ligne dediee (`Cash tax`, `Cash fee`, etc.) au lieu de disparaitre dans un residu cache

## Pourquoi cette page existe

Le dashboard montre plusieurs vues differentes :

- `Portfolio local return` : performance locale du portefeuille, hors FX
- `SPY local return` : benchmark replique avec le meme timing
- `Excess vs benchmark` : portefeuille moins benchmark
- `FX translation` : passage de la perf locale a la perf EUR
- `EUR total` : perf finale en devise de base

Le risque classique est de melanger :

- un **TWR flow-adjusted**
- un **PnL cumule**
- une **contribution par actif**
- un **effet devise**

Cette page documente precisement ce que fait le moteur pour eviter les ambiguities.

## Sources de donnees

- transactions : achats, ventes, dividendes, depots, retraits, frais, taxes, splits
- prix quotidiens : clotures par symbole
- FX quotidiens : conversion vers la devise de base, en pratique `EUR`
- snapshots de positions : utilises pour la vue de book courant, pas comme source principale de la perf historique

## Vocabulaire

- `External flow` : cash qui entre ou sort depuis l'exterieur du portefeuille
  - exemples : `DEPOSIT`, `WITHDRAWAL`
- `Trade flow` : cash mobilise par un achat ou une vente de titre
  - achat : sortie de cash interne
  - vente : entree de cash interne
- `Internal flow` : flux economique interne au portefeuille
  - exemples : `DIVIDEND`, `FEE`, `TAX`, retenue a la source, ajustement de cash
- `Local return` : performance avant effet de change
- `EUR total` : performance finale une fois la traduction devise appliquee

## 1. Moteur global de performance locale

### 1.1 Panel quotidien par actif

Pour chaque actif $i$ et chaque jour $t$, on construit un panel journalier.

Notations :

- $V_{i,t}^{local}$ : valeur de marche locale de l'actif a la cloture de $t$
- $TF_{i,t}^{local}$ : cash de trade du jour en devise locale
- $IF_{i,t}^{local}$ : flux interne du jour en devise locale
- $FX_{i,t}$ : taux de change vers la devise de base a la cloture de $t$

Le numerateur local par actif est :

$$
N_{i,t}^{local}
=
V_{i,t}^{local}
- V_{i,t-1}^{local}
- TF_{i,t}^{local}
+ IF_{i,t}^{local}
$$

Interpretation :

- un achat ne cree pas de perf a lui seul
- une vente ne cree pas de perf a elle seule
- un dividende augmente la perf
- un frais ou une taxe la diminue

### 1.2 Rendement quotidien local du portefeuille

Le portefeuille local n'est pas calcule comme un simple ratio sur le capital du premier jour.

On commence par mesurer le capital expose la veille, dans un espace de poids commun :

$$
V_{t-1}^{link}
=
\sum_i V_{i,t-1}^{local} \times FX_{i,t-1}
$$

Puis on convertit chaque contribution locale d'actif dans ce meme espace :

$$
LS_{i,t}^{base}
=
N_{i,t}^{local} \times FX_{i,t-1}
$$

S'il existe des flux internes sans ticker explicite, on les garde comme lignes separees :

- `Cash tax`
- `Cash fee`
- `Cash dividend`
- `Cash interest`
- `Cash flow`

Le rendement local quotidien du portefeuille devient alors :

$$
r_t^{local}
=
\frac{
\sum_i LS_{i,t}^{base}
}{
V_{t-1}^{link}
}
$$

avec la convention :

$$
r_t^{local}=0
\quad \text{si} \quad
V_{t-1}^{link}=0
$$

### 1.3 Time-weighted return local

La performance locale sur toute la fenetre est un chainage de rendements quotidiens :

$$
R^{local}
=
\prod_t (1 + r_t^{local}) - 1
$$

Cette quantite est utilisee pour :

- le KPI `Portfolio local return`
- la courbe cumulative locale
- le drawdown local
- la volatilite et le Sharpe locaux
- le `Local subtotal` du waterfall

## 2. Decomposition locale par actif

### 2.1 Contribution quotidienne d'un actif

La contribution quotidienne locale de l'actif $i$ est :

$$
c_{i,t}
=
\frac{
LS_{i,t}^{base}
}{
V_{t-1}^{link}
}
$$

### 2.2 Contribution sur toute la fenetre

Une somme brute des $c_{i,t}$ ne suffit pas, car les rendements se chainent dans le temps.

On relie donc chaque contribution journaliere a la fin de fenetre avec un facteur de chainage futur :

$$
L_t
=
\prod_{u>t}(1 + r_u^{local})
$$

La contribution totale de l'actif $i$ sur la fenetre est :

$$
C_i
=
\sum_t c_{i,t} \times L_t
$$

Par construction :

$$
\sum_i C_i = R^{local}
$$

Autrement dit :

- la somme des barres d'actifs du waterfall
- plus les eventuelles lignes cash explicites
- redonne exactement le `Local subtotal`

### 2.3 Ce que montre chaque metrique dans le waterfall

Pour chaque ligne d'actif :

- `local_pnl_base` : somme des pas de PnL local convertis en devise de base
- `local_return_pct` : rendement local propre a la ligne, independamment de son poids
- `local_contribution_pct` : contribution reelle a la perf portefeuille sur la fenetre

Important :

- `local_return_pct` et `local_contribution_pct` ne mesurent pas la meme chose
- une ligne peut avoir un gros rendement local mais une petite contribution si son poids etait faible
- une ligne achetee en cours de periode peut avoir `start_value_base = 0` et pourtant une contribution non nulle
- le signe de `local_pnl_base` peut parfois differer du signe de `local_contribution_pct`
  - raison : `local_pnl_base` est une somme brute de pas de PnL
  - alors que `local_contribution_pct` est une contribution temporellement chainée dans le rendement portefeuille

## 3. Effet devise et EUR total

### 3.1 Pas local, pas FX, pas total

Pour chaque actif et chaque jour :

$$
FS_{i,t}^{base}
=
\left(
V_{i,t}^{local}
- TF_{i,t}^{local}
+ IF_{i,t}^{local}
\right)
\times
\left(
FX_{i,t} - FX_{i,t-1}
\right)
$$

Le pas total en devise de base est :

$$
TS_{i,t}^{base}
=
LS_{i,t}^{base}
+ FS_{i,t}^{base}
$$

Le rendement quotidien total en devise de base est :

$$
r_t^{EUR}
=
\frac{
\sum_i TS_{i,t}^{base}
}{
V_{t-1}^{link}
}
$$

et la performance EUR totale :

$$
R^{EUR}
=
\prod_t (1 + r_t^{EUR}) - 1
$$

### 3.2 Pourquoi `FX translation` est un residu et pas une simple somme brute

Le dashboard affiche :

$$
FX\ translation
=
R^{EUR} - R^{local}
$$

Cette definition est volontaire.

Elle garantit que :

$$
R^{local} + FX\ translation = R^{EUR}
$$

sur la fenetre affichee.

Le terme FX n'est donc pas un "rendement de change pur" pris isole jour par jour, mais le pont exact entre :

- la perf locale chainée
- la perf finale EUR chainée

## 4. Benchmark replique

Le benchmark n'utilise pas les depots/retraits reels comme s'ils etaient des gains.

Le principe :

1. on observe le timing des achats/ventes du portefeuille selectionne
2. on injecte ces memes flux sur un portefeuille fictif investi sur le benchmark
3. on calcule ensuite la serie benchmark en close-to-close

Le benchmark repond donc a la question :

> si le meme capital avait ete deploye aux memes dates sur l'indice, qu'aurais-je obtenu ?

Ce n'est pas :

- un buy-and-hold parfait depuis le debut du temps
- une simulation intraday
- une reconstitution exacte de slippage, fiscalite et microstructure benchmark

## 5. Cas metier geres

### Achat

- le cash de trade sort du portefeuille interne
- l'achat ne cree pas de perf a lui seul
- la ligne commence a contribuer via ses variations de marche, frais inclus

### Vente

- la vente retransforme une exposition en cash interne
- la perf de marche jusqu'a la vente reste attribuee a la ligne
- apres la vente, la ligne cesse d'avoir de la valeur de marche

### Renforcement

- traite comme un nouvel apport interne sur la meme ligne
- le trade n'est pas du rendement
- seule la variation economique apres execution est de la perf

### Allegement

- meme logique qu'une vente partielle
- la partie vendue cesse de porter du risque
- le reliquat continue a contribuer

### Nouvelle ligne en cours de fenetre

Une ligne peut avoir :

- `start_value_base = 0`
- une contribution non nulle

C'est normal.

Exemple :

- le portefeuille commence avec `AAA`
- on achete `BBB` au milieu de la fenetre
- `BBB` monte fortement ensuite

Ancienne erreur classique :

- prendre le PnL cumule de `BBB`
- le diviser par le capital du tout premier jour
- conclure a tort a une contribution trop grosse

Correction retenue :

- `BBB` ne contribue qu'a partir des jours ou elle existe
- sa contribution passe par les contributions quotidiennes $c_{i,t}$ puis le chainage $L_t$

### Ligne sortie mais flux interne plus tard

Exemple :

- la ligne est sold out
- un dividende, un ajustement de retenue a la source, ou un cash event arrive plus tard

Le moteur garde ce flux rattache a la ligne si le ticker est connu.

Donc :

- une ligne avec `prev_value_local = 0` peut encore contribuer
- si un flux interne economique lui est associe

### Dividende

- traite comme `internal_flow`
- augmente la performance
- meme si le prix ne bouge pas ce jour-la

### Frais de trade

- reintegres comme `internal_flow` negatif
- diminuent la performance
- ne doivent pas etre confondus avec un flux de capital

### Taxes / frais cash sans ticker

Si le ledger contient une taxe ou un frais sans ticker explicite, le waterfall ne les cache pas.

Ils apparaissent comme ligne dediee :

- `Cash tax`
- `Cash fee`
- `Cash dividend`
- `Cash interest`
- `Cash flow`

But :

- ne pas perdre de performance
- ne pas forcer un rattachement artificiel a un actif
- conserver une somme des contributions qui recolle exactement avec le total local

### Depot / retrait

- traites comme `external_flow`
- changent la taille du portefeuille
- ne doivent pas etre lus comme une perf

### Split

- change la quantite
- ne doit pas creer de perf artificielle
- seule la valeur economique ulterieure compte

### Reinvestissement

Cas typique :

1. un dividende credite du cash
2. ce cash est reinvesti dans une autre ligne

Lecture correcte :

- le dividende est une perf
- le buy suivant est un redeploiement de cash
- la nouvelle ligne contribue ensuite via sa propre trajectoire de marche

## 6. Filtres `include_symbols` / `exclude_symbols`

Les filtres sont appliques de facon coherente sur :

- la serie portefeuille
- les metrics
- le benchmark replique
- la composition
- le holdings snapshot
- le waterfall
- les vues activity / changes

Quand un filtre est actif :

- le portefeuille observe devient le **sleeve selectionne**
- les flux internes sans lien explicite avec les lignes selectionnees ne sont pas injectes artificiellement

## 7. Pourquoi `4 != 11` pouvait arriver avant

Le bug venait d'un melange de deux logiques incompatibles.

### Avant

Le KPI global local etait un TWR quotidien flow-adjusted, mais le waterfall local utilisait encore une logique du type :

$$
\frac{\text{PnL local cumule des lignes}}{\text{capital du debut de fenetre}}
$$

Probleme :

- si une nouvelle ligne entrait en milieu de periode
- son PnL futur etait divise par le capital initial du portefeuille
- on sur-estimait alors fortement le `Local subtotal`

### Maintenant

Le KPI global, la courbe cumulative et le waterfall utilisent tous la meme base :

- contributions locales quotidiennes flow-adjusted
- chainage temporel des contributions

Donc :

$$
Portfolio\ local\ return
=
Local\ subtotal
=
\sum_i C_i
$$

sur la meme fenetre.

## 8. Comment lire le dashboard

### Portfolio local return

- perf locale du portefeuille selectionne
- hors effet FX
- calculee comme un TWR flow-adjusted

### SPY local return

- perf du benchmark replique au meme timing
- dans la devise locale du benchmark

### Excess vs benchmark

$$
Excess = Portfolio\ local\ return - Benchmark\ local\ return
$$

### FX translation

- pont entre la perf locale et la perf EUR
- pas un simple "PnL FX brut" isole

### Cumulative local return

- compounding des $r_t^{local}$
- la ligne commence a `0%` au close du jour de debut

### Drawdown

- drawdown de la serie cumulative locale
- donc cohérent avec le meme moteur que le KPI local

### Window impact

Ordre de lecture :

1. barres par actif = contributions locales $C_i$
2. eventuelles lignes cash = taxes / fees / cash events sans ticker
3. `Local subtotal` = somme exacte des contributions locales
4. `FX translation` = pont vers la perf EUR
5. `EUR total` = performance finale en devise de base

## 9. Limites connues

- les calculs sont quotidiens en close-to-close, pas intraday
- si un prix ou un taux FX manque, le moteur peut forward-fill pour eviter une cassure de serie
- le benchmark est une replication de timing, pas une simulation microstructure
- la notion de `local return` sur un portefeuille multi-devises est une vue economique flow-adjusted agregee, pas une comptabilite legale ligne a ligne

## 10. Point d'audit a retenir

Pour auditer une fenetre :

1. regarde `Portfolio local return`
2. verifie que `Local subtotal` du waterfall raconte la meme perf
3. lis les principales contributions d'actifs
4. regarde s'il existe une ligne cash explicite
5. ajoute ensuite `FX translation`
6. compare enfin au benchmark

Si un jour une de ces etapes ne recolle plus, c'est un bug de methode et non juste un choix d'affichage.
