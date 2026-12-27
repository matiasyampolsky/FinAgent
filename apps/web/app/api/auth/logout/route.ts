import { NextResponse } from "next/server";

import { isSecureRequest, sessionCookieOptions } from "@/lib/session";

export async function POST(request: Request) {
  const secure = isSecureRequest(request.headers, request.url);
  const response = NextResponse.json({ authenticated: false }, { status: 200 });
  response.cookies.set({ ...sessionCookieOptions(0, secure), value: "" });
  return response;
}
