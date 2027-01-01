import { describe, expect, it } from "vitest";
import type { AssistantModel, Effort } from "../protocol";
import { byFamily, effortFor, findModel } from "./models";

const ALL: Effort[] = ["low", "medium", "high", "xhigh", "max"];
const model = (family: string, version: string, efforts = ALL, alias: string | null = null): AssistantModel => ({
  id: `claude-${family.toLowerCase()}-${version.replace(".", "-")}`,
  name: `${family} ${version}`,
  family,
  version,
  efforts,
  alias,
});
const opus55 = model("Opus", "5.5", ALL, "opus");
const opus46 = model("Opus", "4.6", ["low", "medium", "high", "max"]);
const haiku = model("Haiku", "5.5");

describe("the assistant's models", () => {
  it("finds the chosen model by its id or its short name", () => {
    expect(findModel([opus46, opus55], "opus")).toBe(opus55);
    expect(findModel([opus46, opus55], "claude-opus-4-6")).toBe(opus46);
    expect(findModel([opus46, opus55], "another-model")).toBeUndefined();
  });

  it("groups the versions by family", () => {
    expect(byFamily([opus55, opus46, haiku])).toEqual([
      ["Opus", [opus55, opus46]],
      ["Haiku", [haiku]],
    ]);
  });

  it("keeps the effort, or takes the nearest lower level the model has", () => {
    expect(effortFor(opus46, "high")).toBe("high");
    expect(effortFor(opus46, "xhigh")).toBe("high");
  });
});
