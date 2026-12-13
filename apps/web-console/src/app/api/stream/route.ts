import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

const ML_API_URL = (process.env.ML_API_URL || "http://127.0.0.1:8002").replace(/\/$/, "");

export async function GET() {
  try {
    const upstream = await fetch(`${ML_API_URL}/api/stream`, {
      cache: "no-store",
      headers: { Accept: "text/event-stream" },
    });

    if (!upstream.ok || !upstream.body) {
      return NextResponse.json(
        { error: "ML SSE stream unavailable" },
        { status: 503 }
      );
    }

    return new Response(upstream.body, {
      status: 200,
      headers: {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache, no-transform",
        Connection: "keep-alive",
        "X-Accel-Buffering": "no",
      },
    });
  } catch {
    return NextResponse.json(
      { error: "Cannot connect to ML Engine SSE stream" },
      { status: 503 }
    );
  }
}
