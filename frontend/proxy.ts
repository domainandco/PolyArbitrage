import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

// Cheap gate: pages need the session cookie to exist. The API verifies its signature
// on every request and the client sends the user back to /login on a 401.
export function proxy(request: NextRequest) {
  if (!request.cookies.has("polyarb_session")) {
    const url = new URL("/login", request.url);
    const next = request.nextUrl.pathname + request.nextUrl.search;
    if (next !== "/") url.searchParams.set("next", next);
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!login|api|_next|favicon.ico|icon.svg).*)"],
};
