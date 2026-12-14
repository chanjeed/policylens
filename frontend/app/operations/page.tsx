import Operations from "@/components/organisms/operations";
import Workbench from "@/components/organisms/workbench";

export const metadata = { title: "Operations" };
export const dynamic = "force-dynamic";

export default function OperationsPage() {
  const port = Number(process.env.POLICYLENS_PHOENIX_PORT);
  const phoenixPort = Number.isInteger(port) && port > 0 && port <= 65535 ? port : 6006;
  return <Workbench library><Operations phoenixPort={phoenixPort} /></Workbench>;
}
