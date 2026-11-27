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

## Round 2: score 73/100, not satisfied (no rule blockers)
The reviewer verified 8 of the 19 round 1 fixes. It found the rest partial and listed 9 majors.

**Fixed:**
- **Recordings and wording:**
  - A recording must already exist on the server and back only one utterance.
  - Sentences with no recording are marked.
  - The sheet now says "received through the exam's input box" and counts recorded sentences.
- **Exam clock:** it starts on the first write in exam mode, so there is no bypass without a start event.
- **Focus:** in Wispr mode, focus is always reclaimed by the box (focusin plus a 0.5 s guard).
- **App's own speech:** if the student talks over the app, any run of 3+ of the app's words is stripped and the student is told. Warnings are only spoken when the student is quiet. Time-up first lets pending words in.
- **Vocabulary:**
  - ஆம், -ங்க polite forms, வேணாம்/ஓகே.
  - English words in Tamil script (நெக்ஸ்ட், ஹெல்ப், டைம், …).
  - எங்க, question filler words (எவ்வளவு, சொல்லு, செய்).
  - 2வது, மூன்றாவதை.
- **Symbols:** "V = IR" and "H2 + O2 → H2O" keep their symbols. எ.கா. no longer splits sentences.
- **"After this":** "this/அதுக்கு/அப்புறம்" is checked first. A bare ஒன்னு is no longer read as sentence 1.
- **Reads:** need the session key or `TEACHER_PIN`. Exam setup, the session list and paper creation need the PIN when one is set.
- **Chrome speech:** `stop()` has a timeout, and a double press is ignored instead of being reported as "mic denied".
- **Minors:**
  - Edit mode accepts time, status, next and similar.
  - Undo says what it will undo.
  - Cursor reset after delete.
  - Save-error wording no longer says "on this screen".
  - Time-up is spoken only once.
  - Speech after submitting gets one "exam is over" message.
  - The welcome names the physical key (fn on Mac, Ctrl+Win on Windows).
  - Recordings-off is spoken once.
- **Body limit:** now also covers chunked bodies. Event size is limited too.

**Not changed:** the undo stack after reload is still limited to the current tab, which is documented. `/api/setup` is open for practice sessions, so anyone can try the demo.

**Tests:** from 81 to 107.
