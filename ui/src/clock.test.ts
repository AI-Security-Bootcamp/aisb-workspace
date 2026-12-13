import { describe, expect, it } from "vitest";
import { clockSkew } from "./clock";

const NOON = Date.parse("2026-03-02T12:00:00Z");
const HEADER = "Mon, 02 Mar 2026 12:00:00 GMT";

describe("clockSkew", () => {
  it("is none when the clocks agree to within what the header can tell", () => {
    expect(clockSkew(NOON + 100, NOON + 140, HEADER)).toBe(0);
    expect(clockSkew(NOON + 1400, NOON + 1500, HEADER)).toBe(0);
  });

  it("is positive when the browser's clock is ahead", () => {
    const fiveMinutes = 5 * 60 * 1000;
    expect(clockSkew(NOON + fiveMinutes, NOON + fiveMinutes + 100, HEADER)).toBe(fiveMinutes - 450);
  });

  it("is negative when the browser's clock is behind", () => {
    expect(clockSkew(NOON - 60_000, NOON - 60_000, HEADER)).toBe(-60_500);
  });

  it("is unknown without a readable header", () => {
    expect(clockSkew(NOON, NOON, null)).toBeNull();
    expect(clockSkew(NOON, NOON, "soon")).toBeNull();
  });
});
