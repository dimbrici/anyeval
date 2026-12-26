// Key proxy for eval trials. It alone holds the real model key; the trial has a dummy one.
// UPSTREAM_BASE  where requests go; the request path is appended to it (required)
// KEY_FILE       file holding the real key (default /run/llm-key)
// KEY_HEADER     header that carries it (default authorization, sent as "Bearer <key>")
// PORT           default 8080
// It logs one line per request to stdout: path, model and status. Never the key.
import http from "node:http";
import fs from "node:fs";

const base = new URL(process.env.UPSTREAM_BASE).href.replace(/\/+$/, "");
const key = fs.readFileSync(process.env.KEY_FILE ?? "/run/llm-key", "utf8").trim();
const keyHeader = (process.env.KEY_HEADER || "authorization").toLowerCase();
const port = Number(process.env.PORT ?? 8080);
const dropped = new Set(["host", "authorization", "x-api-key", "connection", "content-length", keyHeader]);

http
  .createServer(async (req, res) => {
    if (req.url === "/healthz") return res.end("ok");
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    const body = Buffer.concat(chunks);
    const headers = Object.fromEntries(Object.entries(req.headers).filter(([name]) => !dropped.has(name)));
    headers[keyHeader] = keyHeader === "authorization" ? `Bearer ${key}` : key;
    let model = null;
    try { model = JSON.parse(body.toString()).model; } catch {}
    const log = (entry) => console.log(JSON.stringify({ path: req.url, model, ...entry }));
    try {
      const up = await fetch(base + req.url, { method: req.method, headers, body: body.length ? body : undefined });
      res.writeHead(up.status, { "content-type": up.headers.get("content-type") ?? "application/json" });
      for await (const chunk of up.body ?? []) res.write(chunk);
      res.end();
      log({ status: up.status });
    } catch (error) {
      if (!res.headersSent) res.writeHead(502);
      res.end(String(error));
      log({ error: String(error) });
    }
  })
  .listen(port);
