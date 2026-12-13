// LaTeX typesetting, shared by the instructions and the outputs. MathJax is
// large, so it is fetched the first time something actually contains math.

/** Typeset the LaTeX (`$...$`, `$$...$$`) inside an element. */
export async function typesetMath(element: HTMLElement): Promise<void> {
  const { latexTypesetter } = await import("./outputs/jupyter");
  await latexTypesetter.typeset(element);
}
