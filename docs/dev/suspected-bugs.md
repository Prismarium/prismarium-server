# Suspected bugs

Places where the code and the documentation disagree and the code is the likely culprit, found
while fact-checking the docs. The docs describe the intended behavior; each entry here is a
candidate fix on the code side. Verification states which checks were done: **read** means
the code was read, **run** means the behavior was reproduced.

## Renaming a node leaves links to its old slug broken

- **Where:** `prismarium/services/vault.py` — `rename_node`; `POST /nodes/{slug}/rename`.
- **Behavior:** the route derives a new slug from the new title and renames the file. No code rewrites `[[old-slug]]`
  or `![[old-slug]]` in other files, so those links render as broken. This is the one place the code does not follow
  Axiom 9 of the ontology ("a node's slug never changes, so all DSL links remain valid").
- **Verification:** read (`vault.rename_node`, the route); links to a renamed node were not exercised.

## The knowledge-graph process is reachable on every interface and has no access control

- **Where:** `prismarium/server/supervisor.py` (the `kg` worker) and `prismarium/server/kg_app.py`.
- **Behavior:** ChromaDB is started with `--host 127.0.0.1`, and the supervisor's control API binds
  `127.0.0.1`, but the knowledge-graph worker is started with `--host <the serve host>`. With the image's
  default `prismarium serve --host 0.0.0.0` it listens on all interfaces, and `kg_app.py` adds no
  authentication or zone check. `architecture.md` described it as "loopback only". The web process
  (`web_app.py`) has the same lack of a check; it serves the built UI and a `POST /reload/ui` that remounts
  the static files.
- **Impact:** harmless while the port is not published, as in the documented container command. Anything
  that publishes it, such as host networking, exposes the process without a password.
- **Verification:** read.

## The forwarded header lets any client choose its own access zone

- **Where:** `prismarium/server/supervisor.py` (`main`, `_proxy_header_flags`) and `prismarium/server/auth.py`
  (`classify_zone`).
- **Behavior:** the `api` and `web` workers are started with `--proxy-headers --forwarded-allow-ips "*"`. Uvicorn
  then sets the request's client address from `X-Forwarded-For`, trusting every sender. `AuthMiddleware` and
  `/auth/login` classify the address uvicorn hands them, so `server.trusted_proxies` is never consulted for the
  real sender.
- **Run:** with uvicorn 0.51's `ProxyHeadersMiddleware(trusted_hosts="*")`, a request from the public address
  `203.0.113.9` carrying `X-Forwarded-For: 127.0.0.1` reaches the application as client `127.0.0.1`, which
  `classify_zone` returns as `local`.
- **Expected:** the address the application classifies is the real TCP peer, so `trusted_proxies` decides which
  peers may speak for a client. The forwarded-headers flag should trust only the proxy addresses, not `*`.
- **Impact:** anyone who can reach the API port can skip the password and the `wan` refusal by adding one header,
  also behind a proxy that appends to a client-supplied header. The deployment guide already warns about this and
  says to block direct access to the listeners.
- **Verification:** run.
