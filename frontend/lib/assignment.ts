import type { DemoAccount } from "@/types/workbench";

export function assigneeLabel(accounts: DemoAccount[], account?: string | null) {
  return account ? accounts.find(item => item.id === account)?.label ?? account : "Unassigned";
}
