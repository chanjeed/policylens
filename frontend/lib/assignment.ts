import { accounts } from "@/types/workbench";

export function assigneeLabel(account?: string | null) {
  return account ? accounts.find(item => item.id === account)?.label ?? account : "Unassigned";
}
