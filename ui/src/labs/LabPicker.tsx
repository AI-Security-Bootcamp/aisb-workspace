// The whole page while no lab is open: Workspace was started without one.

import { useWorkspace } from "../context";
import { LabList } from "./LabList";

export function LabPicker() {
  const workspace = useWorkspace();
  return (
    <main className="standalone-message lab-picker">
      <h1>Open a lab</h1>
      <LabList current={null} onChoose={(path) => void workspace.openLab(path)} />
    </main>
  );
}
