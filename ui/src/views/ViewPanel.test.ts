import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { View } from "../protocol";
import { ViewPanel } from "./ViewPanel";

const view: View = { name: "live", title: "Live", revision: 1, kind: "server", unframed: false };

function stoppedPanel(assistantBusy: boolean, onRestart: (() => void) | null): string {
  const address = { kind: "stopped" } as const;
  return renderToStaticMarkup(createElement(ViewPanel, { view, address, reloads: 0, assistantBusy, onRestart }));
}

describe("a view whose server is not running", () => {
  it("offers to ask the assistant, but not while the assistant is at work: it may be starting it", () => {
    expect(stoppedPanel(false, () => {})).toContain("<button");
    expect(stoppedPanel(true, () => {})).not.toContain("<button");
    expect(stoppedPanel(true, () => {})).toContain("The assistant is working");
  });

  it("only says so without an assistant", () => {
    expect(stoppedPanel(false, null)).not.toContain("<button");
    expect(stoppedPanel(false, null)).toContain("not running");
  });
});
