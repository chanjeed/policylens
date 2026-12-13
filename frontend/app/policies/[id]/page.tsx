import PolicyDetail from "@/components/organisms/policy-detail";

export default async function PolicyPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <PolicyDetail key={id} id={id} />;
}
