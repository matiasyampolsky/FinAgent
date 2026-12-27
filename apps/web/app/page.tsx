import { FinanceWorkspace } from "@/components/FinanceWorkspace";
import { LoginScreen } from "@/components/LoginScreen";
import { isAuthenticated } from "@/lib/backend";
import { getServerConfig } from "@/lib/env";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  const authed = await isAuthenticated();
  if (!authed) {
    return <LoginScreen />;
  }
  const { referenceMonth } = getServerConfig();
  return <FinanceWorkspace initialMonth={referenceMonth} />;
}
