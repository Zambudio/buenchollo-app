import { createFileRoute } from "@tanstack/react-router";
import { AutopilotPanel } from "@/features/admin/components/AutopilotPanel";

export const Route = createFileRoute("/admin/automatico")({
  component: AutopilotPanel,
});
