import { useEffect, useState } from "react";
import { useWorkspace } from "../context";
import type { AssistantModel, AssistantSnapshot } from "../protocol";
import { Icon } from "../ui/Icon";
import { Popover } from "../ui/Popover";
import { byFamily, EFFORTS, effortFor, effortLabel, findModel } from "./models";

/** Which model answers and at what effort, and a menu to change both. */
export function ModelMenu({ assistant }: { assistant: AssistantSnapshot }) {
  const workspace = useWorkspace();
  // null: not known yet.
  const [models, setModels] = useState<AssistantModel[] | null>(null);
  useEffect(() => {
    void workspace.assistantModels().then(setModels);
  }, [workspace]);

  const { model: chosen, effort } = assistant;
  const current = findModel(models ?? [], chosen);
  // Changing either would stop them.
  const fixed = assistant.background_tasks > 0;
  return (
    <Popover
      className="menu model-menu"
      trigger={(open, toggle) => (
        <button
          type="button"
          className={open ? "link model-button active" : "link model-button"}
          title="The model that answers, and its effort"
          aria-expanded={open}
          onClick={toggle}
        >
          {current?.name ?? chosen} · {effortLabel(effort)} <Icon name="chevronDown" size={12} />
        </button>
      )}
    >
      {() => (
        <>
          <div className="menu-heading">Model</div>
          {models === null && <p className="menu-note">Looking up the models…</p>}
          {models?.length === 0 && <p className="menu-note">Could not look up the models.</p>}
          {byFamily(models ?? []).map(([family, versions]) => (
            <div key={family} className="model-family" role="group" aria-label={family}>
              <span className="model-family-name">{family}</span>
              {versions.map((model) => (
                <button
                  key={model.id}
                  type="button"
                  aria-label={model.name}
                  aria-pressed={model === current}
                  disabled={fixed}
                  onClick={() => workspace.configureAssistant(model.id, effortFor(model, effort))}
                >
                  {model.version}
                </button>
              ))}
            </div>
          ))}
          <div className="menu-heading">Effort</div>
          <div className="effort-levels" role="group" aria-label="Effort">
            {EFFORTS.map(({ level, label }) => (
              <button
                key={level}
                type="button"
                aria-pressed={level === effort}
                disabled={fixed || (current !== undefined && !current.efforts.includes(level))}
                onClick={() => workspace.configureAssistant(chosen, level)}
              >
                {label}
              </button>
            ))}
          </div>
          <p className="menu-note">
            {fixed ? "Can be changed once the background tasks have finished." : "Applies from the next message."}
          </p>
        </>
      )}
    </Popover>
  );
}
