import { NextResponse } from "next/server";

import { isAuthenticated } from "@/lib/backend";

export async function GET() {
  const authenticated = await isAuthenticated();
  return NextResponse.json(
    { authenticated },
    { status: 200, headers: { "Cache-Control": "no-store" } },
  );
}
