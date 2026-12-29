// Videos in a private R2 bucket. Anyone can watch what is under /public/, which the landing page shows.
// Everything else, including every change, needs a link signed by the studio, see backend/bucket.py.
const TYPES = { mp4: "video/mp4", jpg: "image/jpeg" };
const PATH = /^\/(?:videos\/[0-9a-f]{32}\/(?:video|poster)|public\/[a-z0-9-]{1,60})\.(mp4|jpg)$/;
const bytes = text => new TextEncoder().encode(text);

/** A link works for one method and one file until it expires. */
async function allowed(request, url, secret) {
  const [until, sign, save] = ["until", "sign", "save"].map(name => url.searchParams.get(name) ?? "");
  if (!/^\d{10}$/.test(until) || until * 1000 < Date.now() || !/^[0-9a-f]{64}$/.test(sign)) return false;
  const method = request.method === "HEAD" ? "GET" : request.method;
  const key = await crypto.subtle.importKey("raw", bytes(secret), { name: "HMAC", hash: "SHA-256" }, false, ["verify"]);
  return crypto.subtle.verify("HMAC", key, Uint8Array.from(sign.match(/../g), pair => parseInt(pair, 16)),
    bytes([method, url.pathname, until, save].join("\n")));
}

async function send(request, url, bucket, name) {
  // Without this, a player could join parts of two different uploads.
  const range = request.headers.has("If-Range") ? undefined : request.headers;
  let file;
  try {
    file = await bucket.get(name, { range, onlyIf: request.headers });
  } catch (error) {
    if (!String(error.message).endsWith("(10039)")) throw error;
    const whole = await bucket.head(name);
    return new Response(null, { status: 416, headers: { "Content-Range": `bytes */${whole?.size ?? 0}` } });
  }
  if (!file) return new Response("Not found", { status: 404 });
  const headers = new Headers({ "Accept-Ranges": "bytes", "Cache-Control": `${name.startsWith("public/") ? "public" : "private"}, max-age=3600`,
    "X-Content-Type-Options": "nosniff", ETag: file.httpEtag });
  file.writeHttpMetadata(headers);
  const save = url.searchParams.get("save");
  if (save) headers.set("Content-Disposition", `attachment; filename*=UTF-8''${encodeURIComponent(save)}`);
  if (!file.body) return new Response(null, { status: request.headers.has("If-None-Match") ? 304 : 412, headers });
  let status = 200, length = file.size;
  if (range?.has("Range") && file.range) {
    const start = file.range.offset ?? 0;
    length = file.range.length ?? file.size - start;
    headers.set("Content-Range", `bytes ${start}-${start + length - 1}/${file.size}`);
    status = 206;
  }
  headers.set("Content-Length", length);
  return new Response(request.method === "HEAD" ? null : file.body, { status, headers });
}

export default {
  async fetch(request, env) {
    if (!env.LINK_SECRET) return new Response("LINK_SECRET is not set", { status: 503 });
    const url = new URL(request.url), found = PATH.exec(url.pathname);
    if (!found) return new Response("Not found", { status: 404 });
    const reading = request.method === "GET" || request.method === "HEAD";
    const open = reading && url.pathname.startsWith("/public/");
    if (!open && !await allowed(request, url, env.LINK_SECRET)) return new Response("This link has expired or is not valid", { status: 403 });
    const name = url.pathname.slice(1);
    if (reading) return send(request, url, env.VIDEOS, name);
    if (request.method === "PUT") {
      await env.VIDEOS.put(name, request.body, { httpMetadata: { contentType: TYPES[found[1]] } });
      return new Response(null, { status: 201 });
    }
    if (request.method === "DELETE") {
      await env.VIDEOS.delete(name);
      return new Response(null, { status: 204 });
    }
    return new Response("Method not allowed", { status: 405 });
  },
};
