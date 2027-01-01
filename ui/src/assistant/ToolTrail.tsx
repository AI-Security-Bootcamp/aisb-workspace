// The activity trail: what the assistant did, one line per tool call.

import { Fragment, memo, type MouseEvent, useState } from "react";
import type { ToolChatItem } from "../protocol";
import { Icon, type IconName } from "../ui/Icon";
import { IconButton } from "../ui/IconButton";
import { CellChip } from "./CellChip";
import { describeSubagents, describeTool, type LabelPart } from "./toolLabels";
import { type ToolBlock, trailSteps } from "./transcript";

/**
 * A run of tool calls. While it is the latest thing in the conversation every
 * call is listed as it happens; once the turn has moved on, a run of several
 * folds into one line that can be opened again.
 */
export function ToolTrail({ block }: { block: ToolBlock }) {
  // null: follow the conversation (open while latest); otherwise what the participant chose.
  const [choice, setChoice] = useState<boolean | null>(null);
  const steps = trailSteps(block.calls);
  // A single step is its own line, with nothing to fold. It is drawn in the same place as
  // the steps of a longer run, so that it keeps its state (details opened) when a second arrives.
  const several = steps.length > 1;
  const open = !several || (choice ?? !block.settled);
  return (
    <div className="tool-trail">
      {several && (
        <div className="tool-trail-summary">
          <button type="button" className="tool-trail-toggle" aria-expanded={open} onClick={() => setChoice(!open)}>
            <Icon name={open ? "chevronDown" : "chevronRight"} size={13} /> {steps.length} steps
          </button>
          {!open && (
            <span className="tool-trail-labels">
              {steps.map((step, index) => (
                <Fragment key={step.id}>
                  {index > 0 && " · "}
                  {step.kind === "subagents" ? describeSubagents(step.calls) : <ToolLabel item={step} />}
                </Fragment>
              ))}
            </span>
          )}
        </div>
      )}
      {open &&
        steps.map((step) =>
          step.kind === "subagents" ? (
            <SubagentsLine key={step.id} calls={step.calls} />
          ) : (
            <ToolLine key={step.id} item={step} />
          ),
        )}
    </div>
  );
}

/** What one call did, in words, with its cells as chips and how it ended if not well. */
function ToolLabel({ item }: { item: ToolChatItem }) {
  const { label, outcome } = describeTool(item);
  return (
    <>
      {label.map((part, index) => (
        <LabelPartView key={index} part={part} />
      ))}
      {outcome && <span className={`tool-outcome ${outcome}`}> — {outcome}</span>}
    </>
  );
}

function LabelPartView({ part }: { part: LabelPart }) {
  if (typeof part === "string") return <>{part}</>;
  if ("cell" in part) return <CellChip id={part.cell} />;
  return <code>{part.code}</code>;
}

function StepIcon({ icon, running }: { icon: IconName; running: boolean }) {
  return (
    <span className="tool-icon">
      {running ? <span className="spinner" aria-label="Running" /> : <Icon name={icon} size={13} />}
    </span>
  );
}

/** The subagents at work, with nothing to open. */
function SubagentsLine({ calls }: { calls: ToolChatItem[] }) {
  return (
    <div className="tool-line">
      <div className="tool-line-head plain">
        <StepIcon icon="sparkle" running={calls.some((call) => call.status === "running")} />
        <span className="tool-label">{describeSubagents(calls)}</span>
      </div>
    </div>
  );
}

/** One tool call: its label, and on request exactly what was passed in and what came back. */
const ToolLine = memo(function ToolLine({ item }: { item: ToolChatItem }) {
  const [detailsShown, setDetailsShown] = useState(false);
  const { icon } = describeTool(item);
  const toggle = () => setDetailsShown(!detailsShown);

  // A click anywhere on the line opens the details, except on its cell chips.
  const onLineClick = (event: MouseEvent) => {
    if ((event.target as Element).closest("button") === null) toggle();
  };

  return (
    <div className={`tool-line ${item.status}`}>
      <div className="tool-line-head" onClick={onLineClick}>
        <StepIcon icon={icon} running={item.status === "running"} />
        <span className="tool-label">
          <ToolLabel item={item} />
        </span>
        <IconButton
          className="tool-details-toggle"
          icon={detailsShown ? "chevronDown" : "chevronRight"}
          label={detailsShown ? "Hide the details of this step" : "Show the details of this step"}
          size={13}
          aria-expanded={detailsShown}
          onClick={toggle}
        />
      </div>
      {detailsShown && <ToolDetails item={item} />}
    </div>
  );
});

/** The call as the assistant made it (tool name and arguments) and the text it got back. */
function ToolDetails({ item }: { item: ToolChatItem }) {
  const inputs = Object.entries(item.input);
  return (
    <div className="tool-details">
      <div className="tool-details-heading">
        Tool <code>{item.name}</code>
        {inputs.length === 0 && " (no input)"}
      </div>
      {inputs.map(([name, value]) => (
        <div key={name} className="tool-argument">
          <span className="tool-argument-name">{name}</span>
          <pre>{typeof value === "string" ? value : JSON.stringify(value, null, 2)}</pre>
        </div>
      ))}
      {item.result !== undefined && (
        <div className="tool-argument">
          <span className="tool-argument-name">result</span>
          <pre>{item.result || "(nothing)"}</pre>
        </div>
      )}
    </div>
  );
}
