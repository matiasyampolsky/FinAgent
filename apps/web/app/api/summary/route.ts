import { errorJson, isAuthenticated, proxyToBackend } from "@/lib/backend";

export const maxDuration = 60;

export async function GET(request: Request) {
  if (!(await isAuthenticated())) {
    return errorJson(401, "unauthorized", "Please sign in to continue.");
  }

  const url = new URL(request.url);
  const month = url.searchParams.get("month");
  const query = month ? `?month=${encodeURIComponent(month)}` : "";
  return proxyToBackend(`/api/summary${query}`, {
    method: "GET",
    requestHeaders: request.headers,
  });
}
