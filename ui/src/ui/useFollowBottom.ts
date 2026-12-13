import { type RefObject, useCallback, useEffect, useRef } from "react";

/** Closer to the bottom than this (in pixels) counts as "at the bottom". */
const NEAR_BOTTOM = 40;

interface FollowBottomOptions {
  /** Follow only while this holds (while a cell runs, say). Defaults to always. */
  enabled?: boolean;
  /** False while the two elements are not rendered, so the hook knows when to start watching. */
  attached?: boolean;
  /** Also called whenever the content changes size. */
  onResize?(content: HTMLElement): void;
}

interface FollowBottom<Scroller, Content> {
  scroller: RefObject<Scroller>;
  content: RefObject<Content>;
  /** Give this to the scroller's `onScroll`. */
  onScroll(): void;
  /** Go back to following, whatever the reader did before (they just sent a message, say). */
  follow(): void;
}

/**
 * Keeps a scrolling area at its bottom while its content grows, like a
 * terminal or a chat, until the reader scrolls up to look at something.
 * Put `scroller` on the element that scrolls and `content` on its one child.
 */
export function useFollowBottom<Scroller extends HTMLElement, Content extends HTMLElement>(
  options: FollowBottomOptions = {},
): FollowBottom<Scroller, Content> {
  const { attached = true } = options;
  const scroller = useRef<Scroller>(null);
  const content = useRef<Content>(null);
  const following = useRef(true);
  const lastTop = useRef(0);
  const latest = useRef(options);
  latest.current = options;

  useEffect(() => {
    if (!attached) return;
    const observer = new ResizeObserver(() => {
      latest.current.onResize?.(content.current!);
      const area = scroller.current!;
      if (following.current && (latest.current.enabled ?? true)) area.scrollTop = area.scrollHeight;
    });
    // The content growing and the area shrinking (something beside it grew) both push the bottom out of view.
    observer.observe(content.current!);
    observer.observe(scroller.current!);
    return () => observer.disconnect();
  }, [attached]);

  const onScroll = useCallback(() => {
    const area = scroller.current!;
    const atBottom = area.scrollHeight - area.scrollTop - area.clientHeight < NEAR_BOTTOM;
    // Only moving up, away from the bottom, means "stop following". Being short of the
    // bottom alone does not: content may have grown since this scroll event was queued.
    if (atBottom) following.current = true;
    else if (area.scrollTop < lastTop.current) following.current = false;
    lastTop.current = area.scrollTop;
  }, []);

  const follow = useCallback(() => {
    following.current = true;
  }, []);

  return { scroller, content, onScroll, follow };
}
