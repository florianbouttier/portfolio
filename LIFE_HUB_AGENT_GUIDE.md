# Florian Hub — mode d'emploi et contrat d'extension

## But du site

Florian Hub est le point d'entrée unique de la vie personnelle de Florian. La
Finance est l'espace ouvert par défaut et contient sans suppression tout le
dashboard Portfolio existant : suivi, focus du jour, risque, corrélations,
documentation et recherche AlphaRank.

Les autres espaces affichés dans la navigation sont des emplacements préparés.
Ils restent volontairement sans données tant qu'une fonctionnalité réelle n'a
pas été définie et branchée.

## Utiliser le site

Depuis la racine du dépôt :

```bash
make run
```

Puis ouvrir [http://localhost:5173](http://localhost:5173). Le site arrive sur
**Finance**. Les sous-onglets de la colonne gauche donnent accès aux écrans
financiers existants. Les espaces marqués `À construire` ouvrent une page
d'attente et n'inventent aucune donnée.

Pour arrêter les serveurs locaux :

```bash
make stop
```

Le fonctionnement durable sur le Mac mini, le tunnel Cloudflare et les
commandes de production restent documentés dans `README.md` et
`PROD_RESTART.md`.

## Carte technique

- `frontend/src/App.tsx` : shell central, navigation globale et espace Finance.
- `frontend/src/lifeHub.ts` : registre unique des espaces et espace par défaut.
- `frontend/src/styles.css` : design system et mise en page responsive.
- `frontend/src/api/client.ts` : appels typés vers FastAPI.
- `backend/app/api/routes.py` : routes de données.
- `life-hub.agent-policy.json` : permissions de travail lisibles par un agent.

Le frontend reste volontairement sans routeur externe. L'espace actif est un
état React, et un rechargement revient toujours sur Finance. Cette règle évite
qu'un ancien lien ouvre par surprise une zone personnelle sensible.

## Ajouter un espace, par exemple Maison

1. Lire `AGENTS.md`, ce guide, les README des dossiers touchés et
   `life-hub.agent-policy.json`.
2. Vérifier `git status --short` et préserver tous les travaux déjà présents.
3. Dans `frontend/src/lifeHub.ts`, passer l'espace `home` de `planned` à
   `active`. Pour un autre domaine, ajouter un identifiant à `LifeAreaId`, puis
   une seule entrée dans `LIFE_AREAS`.
4. Créer un composant dédié, par exemple
   `frontend/src/areas/home/HomeArea.tsx`. Si le dossier `areas/` ou `home/` est
   créé, ajouter son README et référencer le nouveau dossier dans le README de
   son parent, conformément à `AGENTS.md`.
5. Dans `AdditionalLifeArea` de `frontend/src/App.tsx`, ajouter un cas pour
   rendre le nouveau composant. Ne déplacer ni ne dupliquer l'espace Finance.
6. Si des données sont nécessaires, ajouter un contrat TypeScript, une route
   FastAPI limitée au nouveau domaine, puis un service séparé. Ne jamais lire
   directement les fichiers Finance depuis un composant Maison.
7. Ajouter les états vide, chargement, erreur et fraîcheur. Une donnée absente
   reste absente : ne pas la remplacer par une valeur de démonstration sur le
   site personnel.
8. Vérifier l'affichage clair et sombre, le mobile, puis exécuter les contrôles
   listés plus bas.

Exemple de branchement dans `AdditionalLifeArea` :

```tsx
switch (area.id) {
  case "home":
    return <HomeArea />;
  default:
    return <LifeAreaPlaceholder area={area} onToggleTheme={onToggleTheme} />;
}
```

## Codes d'autorisation pour un autre agent

Ces codes sont des règles de gouvernance, pas des mots de passe et pas des
jetons d'API. Ils autorisent un type de travail dans ce dépôt ; ils ne donnent
jamais accès à un service externe.

| Code | Décision | Portée |
|---|---|---|
| `LH-READ` | Autorisé | Lire code, documentation, tests et fixtures non secrètes. |
| `LH-AREA-ADD` | Autorisé | Ajouter un espace de vie, sa navigation, ses vues, sa doc et ses tests. |
| `LH-UI-EDIT` | Autorisé | Faire évoluer le shell et les styles sans casser Finance. |
| `LH-API-ADD` | Autorisé avec validation | Ajouter une API ciblée, typée et testée. |
| `LH-DOC-UPDATE` | Autorisé | Maintenir guides et README conformes au code. |
| `LH-TEST` | Autorisé | Lancer builds, tests et contrôles locaux. |
| `LH-SECRET-READ` | Interdit | Ne jamais lire, afficher, copier ou committer les `.env`. |
| `LH-REAL-DATA-MUTATE` | Demander à Florian | Modifier ou supprimer des données personnelles réelles. |
| `LH-EXTERNAL-WRITE` | Demander à Florian | Écrire dans un calendrier, envoyer un message, piloter un appareil, passer un ordre ou modifier un service tiers. |
| `LH-PUBLISH` | Demander à Florian | Changer l'hébergement, le DNS, le tunnel ou l'URL publique. |

La version structurée qui fait foi pour ces codes est
`life-hub.agent-policy.json`.

## Secrets et nouvelles intégrations

- Ne jamais placer un token, mot de passe ou identifiant privé dans le code, le
  guide, un commit, un rapport de test ou une capture d'écran.
- Documenter uniquement le **nom** d'une nouvelle variable dans
  `.env.example` ou `.env.prod.example`, avec une valeur vide ou fictive.
- Florian renseigne lui-même la vraie valeur dans `.env` ou `.env.prod`.
- Le backend lit la variable et expose seulement les données minimales dont la
  vue a besoin.
- Toute action qui modifie un système externe demande une confirmation
  explicite, même si la clé existe déjà localement.

## Contrôles avant livraison

Pour un changement frontend :

```bash
cd frontend && npm run build
```

Pour un changement backend :

```bash
make test
```

Après une évolution de l'arborescence documentaire :

```bash
python3 scripts/validate_documentation.py
```

Enfin, vérifier le diff, ne sélectionner que les fichiers de la tâche et faire
un commit atomique. Les données générées, les secrets et les travaux non liés
déjà présents ne doivent pas entrer dans ce commit.

## Définition de terminé pour un nouvel espace

Un espace n'est `active` que si sa navigation fonctionne, son écran est
responsive, ses états vide/erreur sont traités, ses données sont sourcées, ses
permissions sont explicites, sa documentation est à jour et les contrôles
pertinents passent. Sinon il reste `planned`.
