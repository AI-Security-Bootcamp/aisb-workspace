import { Component, type ReactNode } from "react";

interface ErrorBoundaryProps {
  children: ReactNode;
  /** What to show in place of the part that failed; without it, a message for the whole page. */
  fallback?(error: Error, retry: () => void): ReactNode;
}

/**
 * If drawing something fails, say so instead of leaving the page blank. The
 * lab lives on the server, so reloading the page loses nothing.
 */
export class ErrorBoundary extends Component<ErrorBoundaryProps, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  render() {
    const { error } = this.state;
    if (error === null) return this.props.children;
    if (this.props.fallback) return this.props.fallback(error, () => this.setState({ error: null }));
    return (
      <main className="standalone-message">
        <h1>The Workspace page ran into a problem</h1>
        <p>Your work is kept by Workspace, not by this page. Reload the page to carry on.</p>
        <pre>{error.message}</pre>
      </main>
    );
  }
}

/**
 * A boundary around one part of the page (a cell, a chat message), so that a
 * part that cannot be drawn costs only itself, not the page.
 */
export function PartBoundary({ what, children }: { what: string; children: ReactNode }) {
  return (
    <ErrorBoundary
      fallback={(error, retry) => (
        <div className="broken-part" role="alert">
          <span>
            This {what} could not be drawn, because of a problem in Workspace itself. The rest of the page is
            unaffected, and your work is kept.
          </span>
          <button type="button" className="link" onClick={retry}>
            Try again
          </button>
          <pre>{error.message}</pre>
        </div>
      )}
    >
      {children}
    </ErrorBoundary>
  );
}
