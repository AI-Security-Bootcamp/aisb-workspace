import { type TextareaHTMLAttributes, useLayoutEffect, useRef } from "react";

/** A textarea as tall as its text (within the limits its CSS sets), so a long prompt is readable in full. */
export function AutoGrowTextarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const element = useRef<HTMLTextAreaElement>(null);

  useLayoutEffect(() => {
    const textarea = element.current!;
    let fittedWidth = -1;
    const fit = () => {
      fittedWidth = textarea.clientWidth;
      // Measuring makes the box short for a moment, which can shorten the page
      // enough to move it: put the page back where it was.
      const scroller = scrollingAncestor(textarea);
      const scrolledTo = scroller?.scrollTop ?? 0;
      // Measure from scratch: `scrollHeight` never shrinks below the current height.
      textarea.style.height = "auto";
      const borders = textarea.offsetHeight - textarea.clientHeight;
      textarea.style.height = `${textarea.scrollHeight + borders}px`;
      if (scroller && scroller.scrollTop !== scrolledTo) scroller.scrollTop = scrolledTo;
    };
    fit();
    // Lines wrap differently when the width changes (a side panel opens, the window is resized).
    const observer = new ResizeObserver(() => {
      if (textarea.clientWidth !== fittedWidth) fit();
    });
    observer.observe(textarea);
    return () => observer.disconnect();
  }, [props.value]);

  return <textarea ref={element} {...props} />;
}

/** The nearest element around `element` that scrolls up and down. */
function scrollingAncestor(element: Element): Element | null {
  for (let parent = element.parentElement; parent !== null; parent = parent.parentElement) {
    const overflow = getComputedStyle(parent).overflowY;
    if (overflow === "auto" || overflow === "scroll") return parent;
  }
  return null;
}
