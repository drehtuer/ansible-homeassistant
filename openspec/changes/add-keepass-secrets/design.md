# Design

## Context

`ansible-drehtuer` has the same layout, but its mirror was once written with
pykeepass, which left databases that KeePass on Windows could not open.

## Goals / Non-Goals

**Goals:**
- Losing the workstation loses no secret.
- The database always opens in KeePass on Windows.

**Non-Goals:**
- Reading single secrets from KeePass in playbooks: Ansible Vault does that.
- Changing secrets in KeePass and bringing them back into the repository.

## Decisions

### keepassxc-cli for every access

All reads and writes go through the KeePassXC program; secrets are passed on
stdin, not as arguments. Rejected: pykeepass, for the reason above.

### The vault password is read live

`vault_password_file` is a script that asks KeePass. `ansible-drehtuer` keeps
a copy in a git-ignored `vault/secret.txt`; here there is no second copy to
leak or to get out of step. The cost is that Ansible needs `keepassxc-cli`.

### Changes go through a copy

The mirror changes a local copy, reads it back, checks that the original was
not changed meanwhile, and replaces it with a rename. The folder is
synchronised by Nextcloud and reached over 9p from WSL, so writing in place
could expose a half-written file.

### Nothing is deleted from KeePass

Entries the repository no longer has are listed. A deletion is made by hand.

### A link of its own

`~/.keepass-ansible-homeassistant`, not `ansible-drehtuer`'s
`~/.keepass-ansible`: both Dev Containers can be used on one machine.

## Risks / Trade-offs

- [The database password is in a plain file, `~/.keepass-yogsothoth`] → The
  owner's choice, for unattended runs; the file should be readable by the
  owner only.
- [KeePass on Windows saves an old copy over a new one] → KeePass asks before
  overwriting a changed file; `invoke keepass-sync` restores the mirror. The
  vault password never changes after creation.
