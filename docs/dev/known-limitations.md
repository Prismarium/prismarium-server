# Known limitations

What the product does not do yet, on purpose or for lack of a design. These are not defects to fix one by one: each
waits for a decision that is bigger than the item. [Suspected bugs](suspected-bugs.md) lists the places where the code
disagrees with the documentation and a fix is expected.

## Access control is not a security boundary yet

Access is limited to the host's own network and an optional shared password
([Access control](specs/access-control.md)). It is the only access mechanism there is, and it assumes the listeners
are not reachable from outside the private network. A real design (authentication that does not depend on the client
address, TLS, roles) is a later piece of work; until then, treat the three points below as part of how the product
behaves, and keep the ports off the public internet. The [deployment guide](../wiki/setup/deployment-models.md) says
how.

- **The client address can be chosen by the client.** The `api` and `web` workers are started with
  `--proxy-headers --forwarded-allow-ips "*"`, so uvicorn replaces the client address with the first address of
  `X-Forwarded-For` from any sender, before the application classifies it. A request that sends
  `X-Forwarded-For: 127.0.0.1` is treated as `local`: no password, and the `wan` refusal does not apply.
  `server.trusted_proxies` is therefore not consulted for the real sender. The flag exists so that URLs built behind a
  TLS-terminating proxy use the original scheme and host. Reproduced with uvicorn's own middleware. Anyone who can
  reach the API port can do this, and also behind a proxy that appends to a client-supplied header.
- **The knowledge-graph process listens on every interface the server does.** ChromaDB and the supervisor's control
  API bind `127.0.0.1`, but the `kg` worker is started with `--host <the serve host>` (`0.0.0.0` in the image), and
  `kg_app.py` adds no authentication or zone check. It is harmless while its port is not published, as in the documented
  container command.
- **The web process has no check either.** `web_app.py` serves the built UI and one `POST /reload/ui` that remounts the
  static files, to anyone who can reach its port.

When this is designed, the three points go together: the trusted-proxy rule, a check on each process, and what
binds to what.

## Original files are served from the app's own origin, as they are

`GET /notes/{slug}/original` sends an uploaded file as it is, with the content type of its extension and no
`Content-Security-Policy`, `X-Content-Type-Options` or `Content-Disposition` header. An HTML or SVG original that
contains a script runs it, with the app's origin, when someone opens that URL directly. The web UI avoids this for an
HTML original by showing it in a frame with `sandbox="allow-scripts"` and no same-origin access, but the route itself
does not. Reproduced with an HTML and an SVG upload through the route. It belongs with the access-control design above:
who may upload, and what an upload may do, are decided there. Viewers for more formats
([Slugs and forms](specs/slugs-and-forms.md)) must not rely on the route being safe.

