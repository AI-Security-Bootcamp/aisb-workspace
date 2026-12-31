import { type FormEvent, useState } from "react";
import { useWorkspace } from "../context";
import type { Forward } from "../protocol";
import { Icon } from "../ui/Icon";
import { IconButton } from "../ui/IconButton";
import { Popover } from "../ui/Popover";
import { portUrl } from "./address";
import { ForwardByHand, NO_RELAY_REASON } from "./ForwardByHand";

/**
 * The "Ports" button: the servers on the machine that Workspace forwards to this browser, each
 * opened at its own address. Servers started in the terminal appear by themselves; any port can be
 * added or removed here.
 */
export function PortsMenu({ forwards, relayWorks }: { forwards: Forward[]; relayWorks: boolean }) {
  const listening = forwards.filter((forward) => forward.listening).length;
  return (
    <Popover
      className="menu ports-menu"
      trigger={(open, toggle) => (
        <button
          type="button"
          className={open ? "button active" : "button"}
          title="Ports: servers on the machine (such as inspect view) that open in this browser through Workspace"
          aria-label={`Forwarded ports: ${forwards.length}`}
          aria-expanded={open}
          onClick={toggle}
        >
          <Icon name="ports" size={14} />
          {listening > 0 && <span className="ports-count">{listening}</span>}
        </button>
      )}
    >
      {() => <PortList forwards={forwards} relayWorks={relayWorks} />}
    </Popover>
  );
}

/** `relayWorks`: false in a browser that does not open relayed addresses (see check.ts). */
function PortList({ forwards, relayWorks }: { forwards: Forward[]; relayWorks: boolean }) {
  const workspace = useWorkspace();
  const [port, setPort] = useState("");

  const add = (event: FormEvent) => {
    event.preventDefault();
    void workspace.addPort(Number(port)).then((added) => added && setPort(""));
  };

  return (
    <>
      <div className="menu-heading">Forwarded ports</div>
      <p className="menu-note">
        Servers on the machine, opened in this browser through Workspace. One started in the terminal is added by
        itself.
        {!relayWorks && ` ${NO_RELAY_REASON} Forward each port over SSH instead.`}
      </p>
      {forwards.length === 0 ? (
        <p className="menu-empty">None yet.</p>
      ) : (
        <ul className="port-list" aria-label="Forwarded ports">
          {forwards.map((forward) => (
            <li key={forward.port} className="port-row">
              {relayWorks ? (
                <a
                  className="port-link"
                  href={portUrl(forward.port)}
                  target="_blank"
                  rel="noopener noreferrer"
                  title={`Open ${portUrl(forward.port)} in a new tab`}
                >
                  {forward.port} <Icon name="external" size={12} />
                </a>
              ) : (
                <span className="port-link">{forward.port}</span>
              )}
              <span className="port-label" title={forward.label}>
                {forward.listening ? forward.label || "listening" : "nothing listening"}
              </span>
              <IconButton
                icon="x"
                size={12}
                className="icon-button"
                label={`Stop forwarding port ${forward.port}`}
                onClick={() => void workspace.removePort(forward.port)}
              />
              {!relayWorks && (
                <p className="port-by-hand">
                  <ForwardByHand port={forward.port} />
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
      <form className="port-add" onSubmit={add}>
        <input
          type="number"
          min={1}
          max={65535}
          placeholder="Port"
          aria-label="Port to forward"
          value={port}
          onChange={(event) => setPort(event.target.value)}
        />
        <button type="submit" className="button" disabled={!port}>
          Forward
        </button>
      </form>
    </>
  );
}
