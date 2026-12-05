# 0024 - Device filters accept a count or a model pattern

- Status: Accepted

## Context

A test often needs a *specific* piece of hardware, not any device of a class:
a ConnectX-7 for one queue pair limit, a BlueField-2 for a DPU workflow. A
count of NICs cannot express that, and matching exact model strings is brittle
because the inventory spells them `ConnectX-7`, `MT2894 Family [ConnectX-6 Lx]`
and `BlueField-2`, while people type `connectx7` or `bluefield2`.

## Decision

One flag per device class, accepting either a count floor or a model pattern.

```console
$ rackhound find --cpu 32 --memory 64 --nic connectx7 --nic bluefield2
$ rackhound find --nic 4 --nic connectx6=2
```

- A **numeric** value is a class count, as before: `--nic 2`, `--gpu 1`.
  Repeating numeric values takes the largest. For NICs the count is physical
  cards (ADR-0027); `--nic NxM` additionally requires M ports per card.
- Any **other** value is a model pattern. A pattern may carry a floor,
  `model=N`, meaning at least N units of that model. `--nic 4 --nic
  connectx6=2` therefore reads "four wired NICs, at least two of them
  ConnectX-6". Units are summed across instances of the model, so one instance
  with `count=2` satisfies it.
- Repeated patterns are **ANDed**: each must be satisfied by the machine, not
  necessarily by the same physical card.
- Matching runs on a normalised key stored with each device model: lowercased,
  with spaces and common separators (`- _ . / ( ) [ ] , : + *`) removed. Thus
  `connectx7`, `ConnectX-7` and `connect-x-7` all match; a plain substring is
  enough, so `a100` matches `NVIDIA A100 80GB`.
- Patterns are constrained by class: `--nic` searches wired network devices,
  `--gpu` searches GPU-class accelerators and video devices, `--nvme` and
  `--rotational` search storage. `--device` searches every class.
- `--cpu` is an alias for `--threads`. A bare number for `--memory` means GiB
  (`--memory 64` is 64 GiB); units are honoured when given.
- Matching uses vendor and model only. Serial numbers never participate, so a
  query cannot be used to probe for a specific unit's serial.

## Consequences

- "Find me a machine with 32 threads, 64 GiB and both a ConnectX-7 and a
  BlueField-2" is one command, and the result is explainable: each repeated
  flag is one required device.
- A pattern that matches a vendor string also matches its models (`mellanox`),
  which is useful for a vendor-wide search.
- Because the key strips punctuation, a pattern cannot distinguish `X-7` from
  `X7`; that ambiguity is deliberate, since the sources spell the same part
  both ways.
- Device classes not listed above are still reachable with `--device`, so the
  surface does not need a flag per class.
