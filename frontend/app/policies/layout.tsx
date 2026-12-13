import type { ReactNode } from "react";
import Workbench from "@/components/organisms/workbench";

export const metadata = { title: "Policy library" };

export default function PolicyLayout({ children }: { children: ReactNode }) {
  return <Workbench library>{children}</Workbench>;
}
