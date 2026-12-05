# 0022 - The build reports progress and an estimate

- Status: Accepted

## Context

A build makes thousands of paginated requests and, in `slim` mode, downloads one
report per machine. While it runs it is otherwise silent, so an operator cannot
tell a slow phase from a hung request, and cannot decide whether to wait.

The build runs in two places with different output needs: a terminal during
development and a CI or snap build log where carriage-return redrawing is
meaningless.

## Decision

The build reports phase, counts, rate and an estimated time to completion.

- Progress goes to **stderr**, so stdout stays usable for data.
- Phases are named by intent, not by the endpoint behind them: discovering
  machines, reading machine details, locating machines, reading report
  summaries, building the catalog, reading full reports, reading relationships
  and ports, importing local ledgers.
- The discovery phase takes its total from the server's `count` as soon as the
  first page arrives, capped by `--max-machines`. Without that, the longest
  phase is the one that cannot estimate itself. Later phases use the number of
  machines selected.
- The selection counter advances per returned row, not per unique machine,
  because the server's count includes the duplicate rows the view produces
  through its joins.
- A step counter (`[3/7]`) shows where the phase sits in the overall plan.
- On a terminal the line is redrawn in place. When stderr is not a terminal the
  same line is emitted at a fixed interval, so it survives a build log.
- `--progress auto|plain|none` selects the behaviour; `auto` picks by TTY.
- The estimate is per phase and derived from the observed rate, so it corrects
  itself as the build proceeds. It never hides an error: phase completion and
  failures are printed as whole lines.
- The final summary is a single line of counts, followed by the catalog path and
  size.

## Consequences

- A long build is diagnosable: a stalled phase is visible, and the ETA converges
  rather than being a guess made at the start.
- Snap build logs contain a readable trace instead of ANSI escapes.
- The reporter is a small module with no dependency on the terminal library, so
  it works in the small install footprint ADR-0016 requires.
