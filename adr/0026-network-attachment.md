# 0026 - Network attachment and bandwidth are not in the report

- Status: Accepted

## Context

A count of network devices answers "how many PCI network functions are
present", which is not the same as "how many network cards are cabled to a
fabric". Someone selecting a machine for a two-NIC test needs the difference.

What the sources actually contain, checked against real reports:

- A submitted report's `NETWORK` device records carry vendor, product, PCI
  vendor/device IDs, bus and driver. In the samples inspected, `interface` was
  `UNKNOWN`, and there was no MAC, link speed, carrier state or switch
  reference.
- Multi-port cards appear once per port. A four-port Broadcom BCM5719 is four
  `NETWORK` records with the same product ID, so a device count can exceed the
  number of physical cards.
- `/api/v2/machines/{canonical_id}/ports/` exists and has speed and use fields,
  but returned zero rows for every machine sampled.
- The lab resource has exactly one `ports` entry per machine
  (`switch_make`, `switch_ip`, `port`): the provisioning uplink, not a per-NIC
  map. When absent, the machine has no recorded fabric attachment at all.

## Decision

Report what is known and refuse to imply the rest.

- `--attached` selects machines with a recorded switch port (the lab resource's
  fabric attachment). It says the machine is connected, not which card is.
- Device filters count PCI network functions. Documentation says so, because a
  two-card, four-port machine legitimately reports four.
- Bandwidth is not stored as a measured value. The model string carries the
  nominal capability (`ConnectX-6`, `25/10GE`) and is searchable as text, but
  the catalog does not turn a product name into a speed number.
- Per-NIC link state and speed are a local-scan fact. When the ledger gains
  those columns, they belong on `device_instance`, not on the model.

## Consequences

- `--nic 2 --attached` means "two or more network functions, and a recorded
  fabric port". It cannot promise both functions are cabled, and the query
  output does not pretend otherwise.
- A machine with no lab resource fails `--attached` even if its NICs are
  physically connected, which is the safe direction for a false negative.
- Selecting on real link speed requires scanning the machine (ethtool or
  equivalent) and feeding the ledger; the report cannot supply it.
