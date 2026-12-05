# 0021 - Query flags name the fact, not the comparison

- Status: Accepted

## Context

The first query surface used comparison qualifiers in flag names:
`--threads-gte`, `--memory-gte`, `--nvme-gte`, `--rotational-gte`. They are
accurate but unpleasant to type and read, and they expose an implementation
detail (the comparison operator) as part of the noun.

Every one of these filters has a single natural meaning for a person shopping
for a machine: *at least* this many threads, *at least* this much memory.
There is no use case for "at most", and adding a qualifier for a case that does
not exist makes the common case worse.

## Decision

Query flags are bare nouns:

```console
$ rackhound find --threads 32 --memory 64GiB --nvme 2 --rotational 4
```

- `--threads`, `--cores`, `--memory`, `--nvme`, `--rotational` all mean "at
  least".
- The help text says so, so the semantics are visible where the flag is
  discovered.
- The underlying API parameters keep their server names (`memory_gte` and
  friends); only the human surface is renamed.
- `--limit`, `--order`, `--category`, `--arch`, `--media`, `--text` are
  unchanged.

## Consequences

- The command reads as a sentence about the machine rather than a query
  predicate.
- A flag name can never be ambiguous about direction, because there is only one
  direction.
- Scripts written against the old names fail with a usage error, which is the
  correct outcome for an unpublished tool.
