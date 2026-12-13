// ipywidgets' controls typeset LaTeX in their labels by calling MathJax 2's
// global `MathJax.Hub.Queue`, if `window.MathJax` exists. It does exist once
// our typesetter (MathJax 3) has loaded, but without a `Hub`, and the call
// throws. This gives whatever sits in `window.MathJax` a small `Hub` that
// passes the request on to our typesetter.

import { typesetMath } from "../math";

interface MathJaxGlobal {
  Hub?: { Queue(request: unknown): void };
}

const hub: MathJaxGlobal["Hub"] = {
  Queue(request) {
    const [command, , element] = Array.isArray(request) ? request : [];
    const mayHoldMath = element instanceof HTMLElement && /\$|\\\(|\\\[/.test(element.textContent ?? "");
    if (command === "Typeset" && mayHoldMath) void typesetMath(element);
  },
};

/** Make sure `window.MathJax`, now and whenever MathJax replaces it, answers `Hub.Queue`. */
export function provideMathJaxHub(): void {
  const page = window as unknown as { MathJax?: MathJaxGlobal };
  let current = page.MathJax;
  if (current !== undefined && current.Hub === undefined) current.Hub = hub;
  Object.defineProperty(page, "MathJax", {
    configurable: true,
    get: () => current,
    // MathJax 3 assigns a fresh object to `window.MathJax` when it loads.
    set(value: MathJaxGlobal | undefined) {
      if (value !== undefined && value.Hub === undefined) value.Hub = hub;
      current = value;
    },
  });
}
