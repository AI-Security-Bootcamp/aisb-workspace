import { describe, expect, it } from "vitest";
import { chosenOption } from "./options";

describe("chosenOption", () => {
  it("finds a text value among the choices", () => {
    expect(chosenOption("medium", ["small", "medium", "large"])).toBe("medium");
  });

  it("finds a number among choices that are numbers written as text", () => {
    expect(chosenOption(5, ["1", "5", "10"])).toBe("5");
    expect(chosenOption(0.5, ["0.1", "0.5"])).toBe("0.5");
  });

  it("matches a number however Python spelled it", () => {
    expect(chosenOption(1, ["0.5", "1.0", "2.0"])).toBe("1.0");
    expect(chosenOption(1000, ["1e3", "1e4"])).toBe("1e3");
  });

  it("finds a choice that was just made and is still text", () => {
    expect(chosenOption("10", ["1", "5", "10"])).toBe("10");
  });

  it("is null for a value typed into the code that is not a choice", () => {
    expect(chosenOption("huge", ["small", "large"])).toBeNull();
    expect(chosenOption(7, ["1", "5", "10"])).toBeNull();
    expect(chosenOption(0, ["", "none"])).toBeNull();
    expect(chosenOption(true, ["True", "False"])).toBeNull();
  });
});
