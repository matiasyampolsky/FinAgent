import { errorJson, isAuthenticated, proxyToBackend } from "@/lib/backend";

export const maxDuration = 60;

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export async function GET(
  request: Request,
  context: { params: Promise<{ id: string }> },
) {
  if (!(await isAuthenticated())) {
    return errorJson(401, "unauthorized", "Please sign in to continue.");
  }

  const { id } = await context.params;
  if (!UUID_RE.test(id)) {
    return errorJson(400, "bad_request", "Invalid conversation ID.");
  }

  return proxyToBackend(`/api/conversations/${encodeURIComponent(id)}`, {
    method: "GET",
    requestHeaders: request.headers,
  });
}
