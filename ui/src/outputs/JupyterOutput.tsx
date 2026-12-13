import { memo, useEffect, useLayoutEffect, useRef } from "react";
import type { DisplayOutput, StreamOutput } from "../protocol";
import type { OutputRenderer } from "./jupyter";

/** One stream or display output, drawn by Jupyter's renderers. A changed `output` updates it in place. */
export const JupyterOutput = memo(function JupyterOutput({ output }: { output: StreamOutput | DisplayOutput }) {
  const host = useRef<HTMLDivElement>(null);
  const renderer = useRef<OutputRenderer | null>(null);
  // Renders take turns, so two quick updates cannot finish in the wrong order.
  const turn = useRef<Promise<void>>(Promise.resolve());
  const unmounted = useRef(false);

  useEffect(() => {
    turn.current = turn.current
      .then(async () => {
        const { OutputRenderer } = await import("./jupyter");
        if (unmounted.current || !host.current) return;
        renderer.current ??= new OutputRenderer(host.current);
        await renderer.current.render(output);
      })
      .catch((error: unknown) => {
        console.error("Could not draw an output", error);
        // Start afresh next time: a renderer that failed may be in no state to draw the next version.
        renderer.current?.dispose();
        renderer.current = null;
        if (host.current) host.current.textContent = "This output could not be drawn.";
      });
  }, [output]);

  // A layout effect, because its cleanup runs while the host is still in the
  // page, which the renderer needs in order to detach itself.
  useLayoutEffect(() => {
    unmounted.current = false;
    return () => {
      unmounted.current = true;
      renderer.current?.dispose();
      renderer.current = null;
    };
  }, []);

  const className = output.output_type === "stream" ? `output output-stream ${output.name}` : "output output-display";
  return <div ref={host} className={className} />;
});
