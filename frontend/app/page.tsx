import Queue from "@/components/organisms/queue";
import Workbench from "@/components/organisms/workbench";

export default async function QueuePage({ searchParams }: { searchParams: Promise<{ view?: string }> }) {
  const inbox = (await searchParams).view === "inbox";
  return <Workbench inbox={inbox}><Queue key={inbox ? "inbox" : "queue"} inbox={inbox} /></Workbench>;
}
