import { ScoutWorkspace } from "@/components/ScoutWorkspace";
import { TopNav } from "@/components/TopNav";

export default function ScoutPage() {
  return (
    <>
      <TopNav activePath="/scout" />
      <ScoutWorkspace />
    </>
  );
}

