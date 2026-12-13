import { useEffect, useRef } from "react";

/** Text with terminal colour codes, such as a traceback, shown with those colours. */
export function AnsiText({ text }: { text: string }) {
  const host = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let current = true;
    void import("./jupyter").then(({ renderAnsiText }) => {
      if (current && host.current) void renderAnsiText(host.current, text);
    });
    return () => {
      current = false;
    };
  }, [text]);

  // `jp-RenderedText` is the class Jupyter's stylesheet colours ANSI spans under.
  return <div ref={host} className="jp-RenderedText ansi-text" />;
}
