# 0018 - Commit provenance and git identity

- Status: Accepted

## Context

Some of this code is written by an AI model working under a human's direction.
Two different claims are being made in a commit, and they have different
strengths:

- `Signed-off-by` is a Developer Certificate of Origin claim that also has a
  cryptographic backing, because commit signing verifies *who* authored it.
- `Assisted-by` is plain-text provenance. Nothing can verify it, and a hook
  cannot know which model wrote the diff.

Conflating the two would produce either a false cryptographic claim or a
fabricated attribution.

## Decision

- Every commit is SSH-signed (`gpg.format=ssh`, `commit.gpgsign=true`,
  `user.signingkey` in repository-local configuration, verified against the
  host's `gpg.ssh.allowedSignersFile`).
- Every commit carries exactly one `Signed-off-by` matching the author's
  `user.email`. The sign-off is the **final** trailer.
- A commit written with model assistance carries an `Assisted-by` trailer
  naming the model, **above** the sign-off:

  ```text
  Assisted-by: <model name>
  Signed-off-by: Billy Olsen <billy.olsen@canonical.com>
  ```

- The model name is the bare model name: a qualifier such as a provider prefix
  and a quantization or variant suffix are stripped (`provider/Model-Variant`
  becomes `Model`).
- A commit with work from two models carries one `Assisted-by` per model, above
  the sign-off. There is no blanket trailer over a mixed diff.
- The `commit-msg` hook validates shape only. It rejects a malformed or
  misplaced trailer and a sign-off that does not match `user.email`; it accepts
  a missing `Assisted-by`, because only the author can know it.
- The repository never overrides `user.email` and never uses `--author` for its
  own commits, because an email mismatch makes a genuine signature verify
  against the wrong principal.

## Consequences

- `git log --show-signature` proves authorship; the trailer documents tooling.
- A clone gets the validation by pointing `core.hooksPath` at `hooks/`; the
  key trust itself remains host configuration.
- Attribution is per commit, so a model change mid-branch is visible in history
  rather than averaged away.
