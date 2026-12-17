# Context sources in Hermes Agent

Read this in place of the *Agent sessions*, *Meetings* and *Slack* sections of the skill when the
session is Hermes Agent (its tools include `session_search` and `skill_view`). Every other part of
the skill applies unchanged: reading the rough prompt, checking the premise, writing, delivering,
and the boundaries.

Hermes works in its own sandbox. The coding-agent transcript stores, the Meetily database and Slack
are not part of it. Do not run `sessions.py` or the Meetily script there, do not look for a Slack
tool, and do not ask for any of them to be connected. A fact that only one of those would hold goes
under *Couldn't find*, with the source named, so the user can supply it.

## Where to look, in order

Each stage gives the next one better words to search.

1. **This conversation**, and any file or link attached to it. It often says what "this" means.
2. **Past Hermes sessions**, with `session_search`. This is the usual place a vague phrase turns
   into a file, a repository, or a decision.
3. **Memory**, with the memory search tool the session has (for example `mem0_search`).
4. **Anything the prompt names**: a repository file, a planning issue, a doc, a URL. Open the thing
   itself.

Search each of stages 2 and 3 once for every open reference, even when the conversation seems to
settle it. Stop when every reference is resolved or each source has been tried for it.

### Past Hermes sessions

- **Search the specific words**: a product, repository, file or test name, an id, a phrase from the
  error. Common words match everything.
- **Search several spellings.** The user types fast and dictates. Put the variants in one query
  with `OR`, or run one query per spelling.
- **Raise `limit` to 5–10** when the topic likely spans several sessions, then pick the right one.
- **Read around a hit before using it.** A result is a lead. Pass its `session_id` with the same
  `query` to see the matching messages, then `session_id` with `around_message_id` to read the
  turns around one.
- **Read how the newest session on the topic ended**: `sort: "newest"`. Its last answer is the
  current state of the work, and the evidence for "Check the premise".
- **The rough prompt matches itself.** Leave the current session out of what you cite.

### Memory

A memory entry is a short extracted note with no transcript behind it. Use it to learn a name, a
preference or a past decision, then confirm it in a session or in the thing it describes before it
goes into the prompt as fact. If it cannot be confirmed, list it under *Assumed*.

### Things the prompt names

Use the file and web tools the session has, read-only. Where this session cannot see a repository
or a tracker, hand the lookup to the role or profile that can, under the session's own delegation
rules, and wait for its answer. If nothing can reach it, list it under *Couldn't find*.

## What changes in the finished prompt

- **Pointers.** For a Hermes session, give its `link` value exactly as `session_search` returned
  it, with the date. For memory, say "from memory" and what confirmed it.
- **The reader.** The default reader is still a fresh agent session that has only the prompt. When
  the user says the prompt is for a Hermes role or a delegated task, name the repository and path
  as that role sees them, and say which tools the task may use.
- **Filled in.** The table's source column reads "Hermes session, <date>", "memory", or the file or
  issue that was opened.
