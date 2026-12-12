import CaseDetail from "@/components/organisms/case-detail";
import Workbench from "@/components/organisms/workbench";

export const metadata = { title: "Case review" };

export default async function CasePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <Workbench><CaseDetail caseId={id} /></Workbench>;
}
