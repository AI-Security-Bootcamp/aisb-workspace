// The model that answers in the chat, and how much effort it puts in.

import type { AssistantModel, Effort } from "../protocol";

export const EFFORTS: { level: Effort; label: string }[] = [
  { level: "low", label: "Low" },
  { level: "medium", label: "Medium" },
  { level: "high", label: "High" },
  { level: "xhigh", label: "X-high" },
  { level: "max", label: "Max" },
];

export function effortLabel(effort: Effort): string {
  return EFFORTS.find(({ level }) => level === effort)?.label ?? effort;
}

/** The chosen model among those on offer: Workspace may know it by another name ("opus"). */
export function findModel(models: AssistantModel[], chosen: string): AssistantModel | undefined {
  return models.find((model) => model.id === chosen || model.aliases.includes(chosen));
}

/** The models by family, in the order the server lists them. */
export function byFamily(models: AssistantModel[]): [family: string, models: AssistantModel[]][] {
  const families = [...new Set(models.map((model) => model.family))];
  return families.map((family) => [family, models.filter((model) => model.family === family)]);
}

/** The effort to use with a model: the chosen level, or the nearest lower one that the model has. */
export function effortFor(model: AssistantModel, chosen: Effort): Effort {
  const upToChosen = EFFORTS.slice(0, EFFORTS.findIndex(({ level }) => level === chosen) + 1);
  return upToChosen.findLast(({ level }) => model.efforts.includes(level))?.level ?? chosen;
}
