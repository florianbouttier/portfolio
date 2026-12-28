# Roadmap

Updated: 2026-12-28

## AlphaRank documentation

- [x] `SITE-009` — ouvrir la rubrique AlphaRank sur son accueil permanent,
  synchroniser le catalogue public contrôlé et préserver les autres rapports.
  `/` ouvre la dernière cible. `/#evolution`, `/#backtest`, `/#avant-achat`
  et `/#documents` gardent les URL partageables. `/#portfolio` ouvre le Hub.
  Après le build Vite, `scripts/sync_alpharank_portal.py` installe uniquement
  les trois fichiers vérifiés de `outputs/alpharank_portal/current.json`
  dans `frontend/dist/research/`. Définir `ALPHARANK_REPO` si AlphaRank
  n’est pas le dépôt voisin. Relancer cette synchronisation suffit après une
  publication `REPORT-037`, y compris pour le serveur de développement.
  L’index bascule après le HTML autonome et le ZIP. Si la source manque,
  la version déjà servie reste visible, sinon une indisponibilité est signalée.
  Treize tests de synchronisation, contrôles TypeScript, build et navigation
  sur ordinateur et mobile.

- [x] `SITE-008` — intégrer la vue Avant achat dans Alpha research, avec
  les autres rapports inchangés et sans publier de données de compte.
  Le 28 décembre 2026, la vue publique du 24 décembre est servie par
  `/#avant-achat`. Seul `avant_achat.html` du générateur AlphaRank se copie
  dans `frontend/public/research/`. Le scénario privé reste dans le navigateur.
  Contrôle de la copie Vite et de l’import à 390 et 1 440 pixels.

- [x] `SITE-002` — afficher le guide méthodologique canonique synchronisé depuis
  AlphaRank, conserver la méthodologie Portfolio dans un onglet séparé et rendre
  correctement les tableaux GitHub Markdown.
- [x] `SITE-003` — publier le rapport de backtest complet AlphaRank sans recalcul
  frontend, l'ouvrir par défaut dans Alpha research et synchroniser son manifeste.
- [x] `SITE-004` — republier le rapport comparatif AlphaRank avec les onze
  stratégies en colonnes, le multiselect des courbes et les model cards
  cumulées/annuelles bornées par la fenêtre active.
- [x] `SITE-005` — republier le rapport AlphaRank corrigé : toutes les vues
  suivent les courbes affichées, le drawdown occupe une ligne complète et le
  laboratoire combine à poids égaux les stratégies choisies face au SPY.
- [x] `SITE-006` — publier la matrice de corrélation des poches, la corrélation
  mensuelle du portefeuille au SPY et sa richesse relative au benchmark.
- [x] `SITE-007` — republier le rapport AlphaRank en séparant juillet, dernier
  mois de performance réalisé, du portefeuille d'août encore en vigueur au
  28 août, pour Legacy et les huit variantes Boosting.

## Near term

- Simplify the main dashboard so each panel answers one question only.
  - Keep the flow-neutralized cumulative return chart.
  - Remove redundant panels that restate the same story with a different visual.
- Clarify the account summary semantics.
  - Distinguish `book snapshot date` from `live valuation timestamp`.
  - Stop implying that the account value is stale just because the last inventory snapshot is older than today.

## Today Focus

- Improve timeline clarity.
  - Keep pre-market, cash open, and cash close markers.
  - Add clearer timezone wording so Paris and New York are unambiguous.

## Account Value Freshness

- Rework the account value card so it reflects the latest usable state:
  - latest known positions from the most recent IBKR inventory snapshot
  - latest known cash balances
  - latest available market prices for valuation
- Surface three timestamps separately:
  - positions snapshot timestamp
  - cash snapshot timestamp
  - live market valuation timestamp
- Investigate whether the current `summary.as_of` is tied to the last positions snapshot (`2026-03-06` in the current data) rather than the latest valuation pass.

## Performance

- Reduce dashboard latency.
  - Audit frontend overfetching and stop loading data that is not rendered.
  - Cache expensive live valuation and FX computations where safe.
  - Consider splitting heavy charts behind deferred loading.
- Measure end-to-end timings on the Mac mini live setup.
  - API response times
  - frontend render cost
  - chart payload sizes

## Design

- Rework the hero area.
  - Less border-heavy cards
  - Cleaner title and subtitle hierarchy
  - Better handling of the selected window summary
- Revisit the visual density of dashboard cards.
  - Reduce the "outlined box" feel
  - Make the main story more obvious before secondary detail

## Data Model

- Keep the current historical IBKR position snapshots as the source of truth for historical holdings.
- Preserve the separation between:
  - IBKR-imported history
  - manual/demo data
  - derived current positions
  - live valuation outputs
- Add a daily integrity check so the previous day's share counts are easy to verify account by account.
