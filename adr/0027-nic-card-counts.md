# 0027 - NIC counts are cards derived from PCI addresses

- Status: Accepted

## Context

A submitted report lists one record per PCI network function, not per card. A
four-port Broadcom BCM5719 is four records with the same product ID, so
`--nic 4` used to match a machine with a single card. That is the wrong answer
for "I need two cards".

The records do carry a sysfs `path`, which encodes the PCI address of the
function:

```text
/devices/pci0000:c0/0000:c0:02.0/0000:c1:00.0
                                  ^^^^^^^^^^ slot  ^ function
```

Ports of one card share the slot and differ only in the function digit, so the
topology is recoverable without another source:

```text
0000:c1:00.0 .1 .2 .3   one 4-port card
0002:61:00.0 .1 .2 .3   a second 4-port card
0003:81:00.0 .1         one 2-port card
```

## Decision

Count cards, and expose ports per card.

- `device_instance` stores `pci_slot` and `port_index`, parsed from the report's
  `path` at build time.
- A card is identified by `pci_slot`, falling back to `serial` for ledger rows
  that have one, and finally to the instance row. Ports are summed per card.
- `--nic N` means at least N **cards**.
- `--nic NxM` means at least N cards with at least M ports each.
- A model floor such as `--nic connectx6=2` counts **cards** of that model, not
  ports.
- Summary-only devices have no path. Each such instance counts as one card; a
  full report replaces the summary rows for that machine, so the exact topology
  is used wherever it is available.

## Consequences

- The HPE in the sample reports five cards (1, 4, 4, 2 and 2 ports) rather than
  thirteen network interfaces.
- `--nic 2x2` and `--nic 2x4` now answer card-and-port questions directly.
- A machine known only from a report summary may understate ports per card,
  because the summary collapses ports; it does not overstate cards.
- Wireless devices remain excluded from card counts; they are `network` with the
  `wireless` subsystem.
