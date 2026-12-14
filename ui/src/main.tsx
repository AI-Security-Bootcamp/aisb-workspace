import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./theme"; // follows the system's theme, or the participant's choice, from the start
import { WorkspaceContext } from "./context";
import { ErrorBoundary } from "./ui/ErrorBoundary";
import { Workspace } from "./workspace";

import "./styles/theme.css";
import "./styles/base.css";
import "./styles/layout.css";
import "./styles/cells.css";
import "./styles/editor.css";
import "./styles/prose.css";
import "./styles/forms.css";
import "./styles/outputs.css";
import "./styles/jupyter.css";
import "./styles/review.css";
import "./styles/assistant.css";

// One connection for the life of the page, made outside React so that
// re-rendering can never open a second one.
const workspace = new Workspace();

createRoot(document.getElementById("app")!).render(
  <StrictMode>
    <ErrorBoundary>
      <WorkspaceContext.Provider value={workspace}>
        <App />
      </WorkspaceContext.Provider>
    </ErrorBoundary>
  </StrictMode>,
);
