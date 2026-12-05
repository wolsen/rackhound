# 0011 - Devices are a model plus instances; media is not bus

- Status: Accepted

## Context

The questions that motivated the tool are censuses and filters: which NVMe
models exist in the fleet, how many drives of each model, which machines have a
spinning disk, which GPUs are in a chassis. Those group by *model* and count
*instances*.

Capacity, serial and rotational media also have a source story that forced the
distinction: C3's submitted report contains a device array whose `DISK` class
carries vendor, product, bus, interface, driver and path, but **no capacity, no
per-drive serial and no rotational flag**. Those facts come only from a local
scan. A schema that assumed one source would have to be wrong about one of them.

Finally, `bus` and `media` are different facts. A `scsi` bus with NVMe media is
common, and folding them together mislabels drives.

## Decision

Split devices into a normalized model and per-machine instances.

- `device_model(normalized_key UNIQUE, category, subsystem, bus, media, vendor,
  model, form_factor)` is shared by every machine that has the device.
- `device_instance(machine_id, device_model_id, count, size_bytes, rotational,
  serial, firmware, identifier, subsystem_identifier, source, bundle_id,
  as_of)` records the per-machine fact.
- `media ∈ {nvme, ssd, rotational, hybrid, persistent-memory, unknown}` and
  `rotational` is a separate boolean, both independent of `bus`.
- C3's classes are mapped, not copied: `USB` is excluded from storage censuses,
  `RAID` is a container class that must never be counted as a drive, and the
  empty category is stored as `unknown`.
- `PROCESSING ACCELERATOR` and `VIDEO` are classified by vendor: NVIDIA, AMD/ATI
  and Arc are `gpu`; BMC and Matrox display controllers are `display`; other
  processing accelerators (ZIP, crypto) are `accelerator`. A GPU census must
  therefore match `subsystem = 'gpu'`, not the whole accelerator category.
- `wireless` devices are `network` with the `wireless` subsystem, so a wired NIC
  count is `network` minus `wireless`.
- A full report supersedes the summary's device rows for the same machine: they
  describe the same submission, but only the full one carries disks and stable
  PCI identities.
- An instance may exist without a model-level fact (a scan that only knows
  "2 unknown NVMe drives"); the model is then `unknown`, not a fabricated
  vendor.

## Consequences

- "Which NVMe models are in the server fleet?" is a join and a group-by, and it
  works identically for GPUs and NICs.
- A drive with an unknown serial is still counted, so totals do not lie.
- The report and the scan can disagree on vendor/product for the same machine;
  both rows are kept, which is the drift signal.
