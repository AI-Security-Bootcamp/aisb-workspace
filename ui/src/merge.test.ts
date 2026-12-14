import { describe, expect, it } from "vitest";
import { rebase } from "./merge";

describe("rebase", () => {
  const base = "a = 1\nb = 2\nc = 3\n";

  it("keeps both edits when they change different lines", () => {
    expect(rebase(base, base.replace("a = 1", "a = 10"), base.replace("c = 3", "c = 30"))).toBe(
      "a = 10\nb = 2\nc = 30\n",
    );
  });

  it("follows lines that moved because the other edit inserted some above", () => {
    expect(rebase(base, `${base}d = 4\n`, `x = 0\n${base}`)).toBe(`x = 0\n${base}d = 4\n`);
  });

  it("gives up where both changed the same text", () => {
    expect(rebase(base, base.replace("b = 2", "b = 20"), base.replace("b = 2", "b = 22"))).toBeNull();
  });
});
