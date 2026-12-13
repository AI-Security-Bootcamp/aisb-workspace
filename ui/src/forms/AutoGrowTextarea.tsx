import { type TextareaHTMLAttributes, useLayoutEffect, useRef } from "react";

/** A textarea as tall as its text (within the limits its CSS sets), so a long prompt is readable in full. */
export function AutoGrowTextarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const element = useRef<HTMLTextAreaElement>(null);

  useLayoutEffect(() => {
    const textarea = element.current!;
    // Measure from scratch: `scrollHeight` never shrinks below the current height.
    textarea.style.height = "auto";
    const borders = textarea.offsetHeight - textarea.clientHeight;
    textarea.style.height = `${textarea.scrollHeight + borders}px`;
  }, [props.value]);

  return <textarea ref={element} {...props} />;
}
