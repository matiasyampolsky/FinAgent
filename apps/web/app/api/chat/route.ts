import { errorJson, isAuthenticated, proxyToBackend } from "@/lib/backend";

export const maxDuration = 60;

export async function POST(request: Request) {
  if (!(await isAuthenticated())) {
    return errorJson(401, "unauthorized", "Please sign in to continue.");
  }

  let bodyText: string;
  try {
    const raw = (await request.json()) as unknown;
    bodyText = JSON.stringify(raw);
  } catch {
    return errorJson(400, "bad_request", "Invalid JSON body.");
  }

  return proxyToBackend("/api/chat", {
    method: "POST",
    body: bodyText,
    requestHeaders: request.headers,
  });
}
