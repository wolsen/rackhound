# 0001 - Session-cookie authentication, build time only

- Status: Accepted

## Context

The catalog is built from C3 (`https://certification.canonical.com`, "C3")
using its V2 REST API. The deployed OpenAPI document declares two security
schemes: `cookieAuth` (an `apiKey` in the `sessionid` cookie) and `oauth2` with
empty flows. 171 of 192 operations are documented as `cookieAuth`.

There is no application-registration path available to this project, so client
credentials do not exist and the bearer-token flow is not reachable. The official
guide (`docs/how-to/authenticate.rst`) offers the session cookie as an
alternative, noting that it "only grants read access" and "should never be used
in production".

The catalog is now produced during the snap build (ADR-0019), so credentials are
needed on a build host, never on an installed system.

## Decision

Authenticate with `Cookie: sessionid=<sid>` against a pinned
`https://certification.canonical.com`.

- The session ID is read from `RACKHOUND_SESSION_ID` or a `0600` file. It is
  never written to the catalog, a dump, a log line, an exception message or a
  URL, and never attached to a request whose scheme/host does not match the
  pinned base URL.
- The client refuses redirects and treats `401`, `403`, or a redirect to a login
  page as "the session ID is dead", printing the copy-paste command to obtain a
  new one. There is no retry loop around authentication.
- We record the deviation from "testing only" explicitly: the tool is
  read-only by construction (ADR-0004), single-user, and its credential is a
  build input revoked by logging out of the browser session that supplied it.

## Consequences

- The session ID rotates. Django's defaults apply (`SESSION_COOKIE_AGE` and
  `SESSION_SAVE_EVERY_REQUEST` are unset on C3), so an ID expires about 14 days
  after login. A long build may therefore fail mid-run with a dead session; the
  error tells the operator to paste a new one.
- Losing a session ID is equivalent to handing over a live browser login, so the
  build machine is treated as holding a credential. It must not be a shared box
  and the session file is `0600`.
- The read-only guarantee is ours, not the server's: a C3 web session can also
  write. ADR-0004 removes the ability to build a non-GET request, which is what
  keeps this claim true.
- `secure_id` is *not* a credential for this tool. It is a per-machine device
  secret exposed by the read serializer, and the catalog never stores it
  (ADR-0015).
