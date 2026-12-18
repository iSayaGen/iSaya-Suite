# 0012: Token totals are all tokens, ever, each reply counted once

Status: accepted
Date: 2026-11-26

## Context
The Token usage popup added up every transcript line. Claude Code writes one reply as several lines that repeat its
usage, and the same history also sits in forked sessions, so totals were several times too high. At the same time helper
agents were never read, sessions Claude had deleted dropped out, and a skill's cost stopped at the next message. The
question the popup should answer is: how many tokens has a project, a session or a skill ever used?

## Decision
- **All tokens:** new input + cache writes + cached re-reads + output. The popup shows the split, as re-reads are much
  cheaper than the rest. Advisor calls (a second model reading the conversation, listed apart in a reply's usage) count too.
- **Once per reply,** by message id, over every source. Context that is sent again is part of the new reply's own
  numbers, so it counts every time; only repeated records of one reply are dropped. A reply repeated under a resumed or
  forked session's id belongs to the session that stopped first.
- **Sources:** Claude's transcripts including helper agents, and the vault's raw copies (read-only), so deleted sessions
  stay counted. Sessions on the Forget list are never counted.
- **Helpers** count for their parent session and project, and for the skill the parent had running when they started.
- **Skills are an estimate,** because a transcript records a skill's start, not its end: a skill runs until the next typed
  prompt; a skill named in `usage_build_skills` (`local.json`) runs until another of those starts or the session ends.
  Skills running at once split the tokens.
- **Projects** are decided as in the Projects panel, without registering anything.
- **Cache:** what was found in each file is kept in `usage-cache.json` in the cache folder, so unchanged files are not
  read again. The day range, the build-skill list, the Forget list and the fork rule are applied when the totals are
  asked for, so changing them needs no re-reading. What counts as a typed prompt, a skill start or one reply is decided
  while reading: changing that needs a new cache version.

## Reasons and alternatives
- Counting only new input and output was rejected: it hides most of what is actually sent.
- Storing daily totals was rejected: it cannot drop duplicates that appear later, or apply a changed skill rule.
- Letting every skill run to the end of the session was rejected: a one-shot skill would collect everything after it.

## Consequences
- Totals are far higher than before, mostly cached re-reads.
- The first count reads every transcript once (in the background at server start).
- With the vault off, a deleted transcript stays counted only as long as the cache file is kept.
