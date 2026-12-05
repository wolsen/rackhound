# 0023 - Machine names are recorded as found

- Status: Accepted

## Context

A catalog is much easier to talk about with a hostname than with
`202612-39830`, so we looked for one in every available source.

- C3 has `device_id`, documented as "the device ID used by Testflinger to
  identify the machine". It was populated by a migration from the lab
  resource's `hostname` field, and on real machines it is sometimes a hostname
  (`devastator`), sometimes the canonical ID itself, and sometimes blank.
- C3 has `canonical_label`, but it means "unique identifier for the hardware
  configuration", not a hostname. It happens to equal `device_id` on some
  records.
- `maas_node_id` is a MAAS system ID (`mf48qr`), not a name.
- The submitted report contains no hostname at all: its `system_name` is a
  firmware product string, and scanning every key for host/name/fqdn found only
  package names.

## Decision

Store names as they are found and never synthesise one.

- `machine.device_id` holds the source's device ID, whatever it turns out to be.
- `machine.label` holds `canonical_label`, kept distinct because its meaning is
  different.
- The catalog does not derive a hostname from `device_id` when it looks like a
  canonical ID, and does not fall back to a label.
- `--host` searches both fields; full-text search indexes both.
- A local ledger may supply `device_id` for machines C3 does not name.

## Consequences

- A query can find `devastator` when the source knows it, and cannot pretend to
  know a name when the source does not.
- Two machines whose `device_id` equals their canonical ID are not silently
  given each other's identity.
- Hostname-based automation has no guarantee. A future source that actually
  provides hostnames becomes another writer to the same column, not a new
  concept.
