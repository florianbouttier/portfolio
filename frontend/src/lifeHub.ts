export type LifeAreaId = "finance" | "home" | "health" | "agenda" | "projects" | "documents";

export type LifeAreaStatus = "active" | "planned";

export type LifeAreaDefinition = {
  id: LifeAreaId;
  label: string;
  shortLabel: string;
  eyebrow: string;
  description: string;
  status: LifeAreaStatus;
};

export const DEFAULT_LIFE_AREA_ID: LifeAreaId = "finance";

export const LIFE_AREAS: readonly LifeAreaDefinition[] = [
  {
    id: "finance",
    label: "Finance",
    shortLabel: "FI",
    eyebrow: "Patrimoine",
    description: "Portefeuille, risque, recherche et documentation AlphaRank.",
    status: "active",
  },
  {
    id: "home",
    label: "Maison",
    shortLabel: "MA",
    eyebrow: "Habitat",
    description: "Entretien, énergie, équipements et projets de la maison.",
    status: "planned",
  },
  {
    id: "health",
    label: "Santé",
    shortLabel: "SA",
    eyebrow: "Bien-être",
    description: "Suivi personnel, habitudes et documents de santé.",
    status: "planned",
  },
  {
    id: "agenda",
    label: "Agenda",
    shortLabel: "AG",
    eyebrow: "Temps",
    description: "Rendez-vous, rappels et échéances importantes.",
    status: "planned",
  },
  {
    id: "projects",
    label: "Projets",
    shortLabel: "PR",
    eyebrow: "Actions",
    description: "Projets personnels, prochaines étapes et décisions.",
    status: "planned",
  },
  {
    id: "documents",
    label: "Documents",
    shortLabel: "DO",
    eyebrow: "Archives",
    description: "Documents utiles, contrats et références personnelles.",
    status: "planned",
  },
] as const;

export function getLifeArea(areaId: LifeAreaId): LifeAreaDefinition {
  return LIFE_AREAS.find((area) => area.id === areaId) ?? LIFE_AREAS[0];
}
