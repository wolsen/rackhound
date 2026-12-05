# 0026 - Provisioning attachment is not network connectivity

- Status: Accepted

## Context

A switch port on a lab resource means a machine can be provisioned. It does not
mean the machine can reach the internet, a peer node, or a GPU fabric. The first
version of this filter was called `--attached`, which implied the latter and
was wrong.

What the sources contain, checked against real data:

- The report's `NETWORK` devices carry vendor, product, PCI IDs, bus and driver.
  The sampled records had `interface: UNKNOWN` and no MAC, speed or carrier
  state. `system_information` is a manifest of feature flags.
- `/api/v2/machines/{canonical_id}/ports/` has `speed` and `use` fields but
  returned zero rows for every machine sampled.
- `/environment/` and `/testflinger-config/` returned `null` for the sampled
  machine.
- The lab resource has exactly one `ports` entry: `switch_make`, `switch_ip`,
  `port`. That is the provisioning uplink.

Nothing in C3 reports data-plane reachability.

## Decision

Separate "can be provisioned" from "can reach something", and only answer the
second from evidence.

- The lab-resource filter is `--provisioning-port`. It selects machines with a
  recorded switch port and claims nothing more.
- `--reaches TARGET` selects machines with a **passing connectivity check** for
  that target. Checks come from a local scan and are ingested from JSONL:

  ```json
  {"record": "connectivity", "canonical_id": "202612-39833",
   "target": "internet", "ok": true, "method": "curl",
   "latency_ms": 12.5, "as_of": "2026-12-04"}
  ```

- A check has a target name (site-defined: `internet`, `cluster-peers`,
  `gpu-fabric`), a boolean result, an optional method and latency, and a date.
  Failed checks are stored too, so "known not to reach" is distinguishable from
  "unknown".
- Repeated `--reaches` targets are ANDed: every target must have a passing
  check.
- Bandwidth is still not derived from a model name, and `--provisioning-port`
  is the only attachment claim the catalog makes.

## Consequences

- On a C3-only catalog, `--reaches` returns nothing: there is no evidence, and
  the query says so rather than guessing from a switch port.
- A machine with a switch port and a failing internet check is visibly a
  provisionable machine that cannot reach the internet.
- Reachability is point-in-time. Every check carries `as_of`, so a stale result
  is identifiable rather than silently believed.
- Per-NIC link state remains out of scope until a scan records it; the honest
  answer today is "unknown".
