import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";
export const maxDuration = 60;

function getBackendOrigin(): string {
  return (process.env.TALENTSCOUT_API_ORIGIN ?? "http://127.0.0.1:8000").replace(/\/$/, "");
}

async function proxyRequest(
  req: NextRequest,
  context: { params: Promise<{ path: string[] }> }
): Promise<NextResponse> {
  const { path } = await context.params;
  const targetUrl = `${getBackendOrigin()}/${path.join("/")}${req.nextUrl.search}`;

  const headers = new Headers();
  const contentType = req.headers.get("content-type");
  if (contentType) {
    headers.set("content-type", contentType);
  }

  const init: RequestInit = {
    method: req.method,
    headers,
    cache: "no-store",
  };
  if (req.method !== "GET" && req.method !== "HEAD") {
    init.body = await req.text();
  }

  try {
    const upstream = await fetch(targetUrl, init);
    const body = await upstream.arrayBuffer();
    const resHeaders = new Headers();
    const resType = upstream.headers.get("content-type");
    if (resType) resHeaders.set("content-type", resType);
    const disp = upstream.headers.get("content-disposition");
    if (disp) resHeaders.set("content-disposition", disp);
    return new NextResponse(body, { status: upstream.status, headers: resHeaders });
  } catch {
    return NextResponse.json(
      { detail: "TalentScout API backend is unreachable." },
      { status: 502 }
    );
  }
}

export const GET = proxyRequest;
export const POST = proxyRequest;
export const PUT = proxyRequest;

