# Review log

Each round, a fresh reviewer agent is asked to be hostile: to find what is wrong, judge from a blind student's point of view, and score against the hackathon rubric. I fix what it finds, then the next round re-checks.

## Round 1: score 66/100, not satisfied
**Blockers found:**
- The integrity claim could be forged from the browser.
- Answer words such as "நிலைமம்" (inertia) triggered commands.
- A missed microphone prompt could hang the first run silently.
- The Compose `env_file` syntax needs a recent Compose.
- No "Wispr key not set" message.

**Fixed:**
- **Integrity:**
  - The server now records every utterance itself, and audit events can only reference those records by id.
  - Undo is replayed on the server.
  - Each session has a key.
  - The exam clock runs on the server, with finish-once and size limits.
  - Malformed events no longer crash the sheet.
  - README and sheet wording changed from "proof" to "audit check".
- **Commands:**
  - A command must consist only of command words.
  - Yes/no are ignored in answer mode.
  - Spoken and formal ordinals up to 15 are understood.
  - Edit mode has an exit word (இல்லை / ரத்து), and undo is now பழையபடி.
  - "After this" uses a cursor.
  - Regression tests use the paper's own key terms.
- **Blind-first flow:**
  - Speaking "தொடங்கு" through Wispr starts the app.
  - The microphone is requested in the background, so it never blocks.
  - TTS has a watchdog timeout.
  - The 5-minute warning is only marked as given once it has been spoken.
  - There is no focus trap.
  - Esc holds the Chrome fallback in Wispr mode.
  - A denied microphone is announced.
  - Recording pauses while the app speaks.
  - A status command was added.
  - Resume returns to the last question.
- **Text:**
  - Decimals no longer split sentences.
  - The "அது வந்து" filler is only dropped at the start.
  - Zero-width-only input is ignored.
- **Papers:**
  - Tamil titles get distinct ids.
  - Marks must be 1 to 100.
- **Compose:** uses plain `environment:` with `${VAR:-}` defaults, which works on old and new Compose.

**Disputed:** none. "Cannot prove who is speaking" is real and is now stated in the README as a limit.

**Tests:** from 37 to 81.
