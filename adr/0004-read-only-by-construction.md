# 0004 - Read-only by construction

- Status: Accepted

## Context

A C3 session cookie is not a scoped token: it is a live login, and the same
cookie can create and modify records on the web application. The REST API
happens to reject unsafe methods from cookie authentication because no CSRF
token is sent, but relying on that is relying on a server behaviour we do not
control.

The catalog build only needs to read. The installed tool needs to read a local
SQLite file.

## Decision

Remove the ability to write from the code, not just from the call sites.

- The HTTP client has one verb. There is no `method` argument on the public
  request helper; it constructs a `GET` and nothing else. Any attempt to model a
  POST is a programming error, not a runtime option.
- The cookie is attached only to requests whose scheme and host match the pinned
  base URL, and redirects are not followed, so the cookie cannot be replayed to
  a login page or a third party.
- The runtime CLI opens the catalog read-only (`mode=ro` and
  `PRAGMA query_only`). `find --sql` and `sql` share that connection.
- The only writer is the build entry point (`python -m rackhound.build`), which
  the snap build invokes and which is not part of the installed CLI
  (ADR-0019).

## Consequences

- A compromised query string, a malicious `--sql`, or a bad fixture cannot
  modify the catalog or the server.
- The read-only claim in ADR-0001 survives an audit by reading the HTTP layer.
- Building the catalog requires an explicit, separate invocation. That is the
  point: the installed binary cannot regenerate data.
