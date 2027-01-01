import { describe, expect, it } from "vitest";
import { isOutdated } from "./outdated";

describe("an outdated page", () => {
  it("was loaded with another script than the server has now", () => {
    expect(isOutdated("index-new.js", "./assets/index-old.js")).toBe(true);
    expect(isOutdated("index-old.js", "./assets/index-old.js")).toBe(false);
  });

  it("is not suspected in development, nor with a server that does not say", () => {
    expect(isOutdated("index-new.js", null)).toBe(false);
    expect(isOutdated("", "./assets/index-old.js")).toBe(false);
    expect(isOutdated(undefined, "./assets/index-old.js")).toBe(false);
  });
});
