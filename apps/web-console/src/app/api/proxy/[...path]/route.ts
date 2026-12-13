import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const PLC_API_URL = (process.env.PLC_API_URL || "http://127.0.0.1:8001").replace(/\/$/, "");
const ML_API_URL = (process.env.ML_API_URL || "http://127.0.0.1:8002").replace(/\/$/, "");

async function handleProxy(
  req: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  const { path } = await context.params;
  if (!path || path.length < 2) {
    return NextResponse.json({ error: "Invalid proxy path" }, { status: 400 });
  }

  const [service, ...rest] = path;
  const baseUrl = service === "plc" ? PLC_API_URL : service === "ml" ? ML_API_URL : null;
  if (!baseUrl) {
    return NextResponse.json({ error: `Unknown target service: ${service}` }, { status: 400 });
  }

  const targetUrl = `${baseUrl}/${rest.join("/")}${req.nextUrl.search}`;

  try {
    const hasBody = !["GET", "HEAD"].includes(req.method);
    const bodyText = hasBody ? await req.text() : undefined;

    const upstream = await fetch(targetUrl, {
      method: req.method,
      headers: {
        "content-type": req.headers.get("content-type") || "application/json",
      },
      body: bodyText,
      cache: "no-store",
    });

    const contentType = upstream.headers.get("content-type") || "application/json";
    const disposition = upstream.headers.get("content-disposition");
    const responseBody = await upstream.text();

    const headers = new Headers({ "content-type": contentType });
    if (disposition) {
      headers.set("content-disposition", disposition);
    }

    return new NextResponse(responseBody, {
      status: upstream.status,
      headers,
    });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Upstream unreachable";
    return NextResponse.json(
      { error: "Upstream service unavailable", detail: message, target: service },
      { status: 503 }
    );
  }
}

export const GET = handleProxy;
export const POST = handleProxy;
export const PATCH = handleProxy;
export const PUT = handleProxy;
export const DELETE = handleProxy;
