# Git hooks

`commit-msg` validates the conventions in
`adr/0018-commit-provenance.md`: a conventional-commit subject, exactly one
`Signed-off-by` matching `user.email`, and any `Assisted-by` trailer above it.

Version-controlled hooks are not copied by `git clone`, so enable them once per
checkout:

```console
$ git config --local core.hooksPath hooks
```

The hook is advisory about *presence*: it cannot know which model wrote the
diff, so a commit with no `Assisted-by` passes. The agent that wrote the code
adds the trailer.

## Signing

Commits are SSH-signed against `user.signingkey` (`~/.ssh/id_rsa.pub` on the
author's machine). `git log --show-signature` verifies only if the host lists
that key for the author's email in `gpg.ssh.allowedSignersFile`:

```text
billy.olsen@canonical.com ssh-rsa AAAA...==
```

Host configuration, not repository configuration. On a new machine:

```console
$ git config --global gpg.ssh.allowedSignersFile ~/.config/git/allowed_signers
$ git config --local gpg.format ssh
$ git config --local user.signingkey ~/.ssh/id_rsa.pub
$ git config --local commit.gpgsign true
```
