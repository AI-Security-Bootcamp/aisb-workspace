import { useState } from "react";
import { useWorkspace } from "../context";
import type { AssistantSnapshot } from "../protocol";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { ModelMenu } from "./ModelMenu";

/** The chat's controls in the side panel's header: which model answers, and a fresh start. */
export function ChatActions({ assistant }: { assistant: AssistantSnapshot }) {
  const workspace = useWorkspace();
  const [confirming, setConfirming] = useState(false);
  return (
    <>
      <ModelMenu assistant={assistant} />
      <button
        type="button"
        className="link"
        title="Clear this conversation and start a new one"
        // A turn in progress has to end (or be stopped) before the conversation can be cleared.
        disabled={assistant.running || assistant.chat.length === 0}
        onClick={() => setConfirming(true)}
      >
        New conversation
      </button>
      {confirming && (
        <ConfirmDialog
          title="Start a new conversation?"
          confirmLabel="Start new"
          onCancel={() => setConfirming(false)}
          onConfirm={() => {
            setConfirming(false);
            workspace.resetAssistant();
          }}
        >
          <p>The messages here are cleared and the assistant forgets them. Your lab stays as it is.</p>
        </ConfirmDialog>
      )}
    </>
  );
}
