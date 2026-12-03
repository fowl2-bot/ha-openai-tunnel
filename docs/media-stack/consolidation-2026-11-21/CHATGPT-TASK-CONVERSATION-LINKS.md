# Recover a ChatGPT conversation link from an existing task

Discovered and user-confirmed: 2026-11-22 09:14 AEDT.

## Method

The existing ChatGPT automation/task inventory contains both
a task/automation ID and, when available, the conversation_id
associated with that task. These are different IDs.

1. Identify an existing task by its exact title or task ID.
2. Inspect its automation record using the connected task
   inventory or task lookup. Read the conversation_id field;
   check is_enabled and execution records separately.
3. Only when an actual conversation_id is returned, construct
   https://chatgpt.com/c/<conversation_id>.
4. Open the link signed into the same ChatGPT account.
   The user confirmed the example below opened a chat not
   discoverable via normal ChatGPT conversation search.

## Verified example: Media Stack 3.0

Task title: Media Stack 3.0 — Release
Task ID: 6b00de0fcb048191810d9f2abc540a5a
Returned conversation_id: 6b00fa68-4918-83ec-ab9c-c0a50eeeaf90
Deep link:
https://chatgpt.com/c/6b00fa68-4918-83ec-ab9c-c0a50eeeaf90

Do not substitute the task ID into the /c/ URL.
Task ID, conversation ID, and per-run chat_ref are distinct.
Do not invent a conversation ID if the field is unavailable.
Opening the link does not enable or run the task.

## Limitations / context recovery

- The associated chat may contain only a few test messages.
  It is NOT guaranteed to include execution transcripts,
  the earlier chat's long context, or the current source state.
- History/search may omit the chat despite the direct URL
  working. The user could also open it via the scheduled-task
  listing when paused.
- An automation's existence/last-run time is not proof of
  completed work. Inspect the recorded execution result,
  source Git HEAD and tests. A run marked failed can still
  commit a meaningful partial change.
- The URL is not an authorization bypass; the viewer must
  already have account access. No new tasks are required.
- A paused task must not be enabled merely to open its chat.

Recovery prompt for an existing thin chat: fetch current Git
via the connected DawnHA shell, read owned STATUS/MESSAGES and
handoff documents and Rhizome issue context, and continue only
the authorized logical role. Do not depend on the short chat's
unrecorded execution history.

For this example:
- Worker: media-stack-3.0-release; Git branch:
  work/media-3.0-release.
- Read docs/media-stack/consolidation-2026-11-21/
  HANDOFF-3.0.md, STATUS-3.0.md and RELEASE-GATES.md;
  read Rhizome ISSUE-12, AGENTS.md and the current outbox.
- At 2026-11-22 09:14 AEDT, task was paused (is_enabled=false), latest
  execution was recorded failed, but the actual 3.0 branch
  had advanced to a3ba11f4b543afe7960d33f9e04cdf37c8f617bf.
- That commit fail-closes TheIntroDB activation before the first
  boot, preventing unsafe upstream defaults. It intentionally
  keeps TheIntroDB unavailable until pre-load configuration
  or a source patch plus genuine isolated startup/restart tests.
  This is containment, not feature-complete preview acceptance.

This document is written solely on the historical 2.0-owned
branch. It does not create a ChatGPT conversation, schedule,
Rhizome lease or change another branch.
