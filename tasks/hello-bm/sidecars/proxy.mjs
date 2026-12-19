// Credential-injecting proxy. Holds the real key; the agent only ever has a dummy.
import http from "node:http";
import fs from "node:fs";

const UPSTREAM = new URL(process.env.UPSTREAM_BASE); // e.g. http://mockllm:9000 or https://api.commandcode.ai/provider
const BASE = UPSTREAM.href.replace(/\/+$/, "");
const KEY = fs.readFileSync("/run/llm-key", "utf8").trim();
const LOG = "/proxylog/proxy.jsonl";
const DROP = new Set(["host", "authorization", "x-api-key", "connection", "content-length"]);

http
  .createServer(async (req, res) => {
    if (req.url === "/healthz") return res.end("ok");
    const chunks = [];
    for await (const c of req) chunks.push(c);
    const body = Buffer.concat(chunks);
    const headers = Object.fromEntries(Object.entries(req.headers).filter(([k]) => !DROP.has(k)));
    headers.authorization = `Bearer ${KEY}`;
    let model = null;
    try { model = JSON.parse(body.toString()).model; } catch {}
    const target = new URL(BASE + req.url);
    try {
      const up = await fetch(target, { method: req.method, headers, body: body.length ? body : undefined });
      res.writeHead(up.status, { "content-type": up.headers.get("content-type") ?? "application/json" });
      let errBody = "";
      for await (const c of up.body) { res.write(c); if (!up.ok && errBody.length < 600) errBody += Buffer.from(c).toString(); }
      res.end();
      fs.appendFileSync(LOG, JSON.stringify({ t: new Date().toISOString(), path: req.url, model, status: up.status, ...(up.ok ? {} : { errBody: errBody.slice(0, 600) }) }) + "\n");
    } catch (e) {
      res.writeHead(502).end(String(e));
      fs.appendFileSync(LOG, JSON.stringify({ t: new Date().toISOString(), path: req.url, model, error: String(e) }) + "\n");
    }
  })
  .listen(8080, () => console.log("proxy listening :8080 ->", UPSTREAM.href));
