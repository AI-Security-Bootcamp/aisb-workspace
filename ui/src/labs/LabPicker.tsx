// The whole page while no lab is open: Workspace was started without one.

import { useWorkspace } from "../context";
import type { InstanceLabel as Label } from "../protocol";
import { InstanceLabel } from "./InstanceLabel";
import { LabList } from "./LabList";

export function LabPicker({ instance }: { instance: Label | null }) {
  const workspace = useWorkspace();
  return (
    <main className="standalone-message lab-picker">
      <h1>Open a lab</h1>
      <InstanceLabel label={instance} />
      <LabList current={null} onChoose={(lab) => void workspace.openLab(lab.path)} />
    </main>
  );
}
