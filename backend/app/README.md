# Application FastAPI

## Dossiers enfants

- `analytics/` : moteur de performance et de risque.
- `api/` : routes HTTP.
- [`closing_report/`](closing_report/README.md) génère le bilan privé du CTO en une image.
- `core/` : configuration applicative.
- `models/` : schémas d'échange.
- `services/` : accès aux données et intégrations.

`main.py` construit l'application, branche les routes et sert le frontend de
production.
