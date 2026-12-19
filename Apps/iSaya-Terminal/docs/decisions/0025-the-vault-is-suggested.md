# 0025: The session vault is suggested, not silent

Status: accepted
Date: 2026-12-19
Changes: iSaya-ecosystem 0006 (the vault question defaults to yes)

## Context
Claude Code deletes command-line sessions after 30 days unless told otherwise. The vault keeps them, but it was off unless a person
answered yes in the installer, and later only a settings file could turn it on.

## Decision
- The installer still asks, and Enter means yes.
- While the vault is off, the Terminal asks once, because an install without a person at the keyboard could not. Settings turns it on and
  off (decision 0026); off stops new copies and touches nothing in the vault.
- Button and installer use the same folder rules and the same write (`isaya.vault_answer`, `isaya.set_vault`).
- It is never on without an answer: no terminal to ask means off.

## Reasons and alternatives
- On without asking: the vault holds whole conversations, also those Claude Code would have deleted, and takes as much space again as
  Claude's own history. That is a person's choice.
