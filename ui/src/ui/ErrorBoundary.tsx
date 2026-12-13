import { Component, type ReactNode } from "react";

/**
 * If drawing the page fails, say so instead of leaving it blank. The lab lives
 * on the server, so reloading the page loses nothing.
 */
export class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  render() {
    if (this.state.error === null) return this.props.children;
    return (
      <main className="standalone-message">
        <h1>The Workspace page ran into a problem</h1>
        <p>Your work is kept by Workspace, not by this page. Reload the page to carry on.</p>
        <pre>{this.state.error.message}</pre>
      </main>
    );
  }
}
