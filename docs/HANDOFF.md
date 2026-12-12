# Handoff: the state of Ezhuthu on 12 Dec 2026 (evening)

This is for any Claude session (local or cloud) picking up this project. It holds everything decided
and built so far that the code alone does not say. Read it before changing anything. Details of each
feature are in [FEATURES.md](FEATURES.md). The finale demo is in [finale_demo.md](finale_demo.md), and
the history of reviews is in [review_log.md](review_log.md).

## What Ezhuthu is
A voice exam app for **blind and low-vision Class 10 students in Tamil Nadu**. The student writes an
exam alone, by voice, in **Tamil or English**, with no human scribe. Sighted teachers make question papers,
run exams, mark them and download answer sheets.
- **Direction:** local-first, free, built for Tamil Nadu blind schools first.
- **Stack:** FastAPI (`app/`) and plain JavaScript (`static/`), with no frontend framework, no CDNs and no web fonts. It must work offline.
- **Voice input:** the **Wispr Flow app** types into the focused `#wispr-box`. Chrome speech (hold Esc) is the fallback. The Wispr API is not available to us.
- **Understanding:** the rules in `app/scribe_core.py` come first, tested on about 120k phrases. Groq (`app/engines.py`, model `qwen/qwen3.8-27b`) helps with unsure phrases and with the talk screening.
- **Voices:** fixed lines use pre-made natural audio, `data/tts/{ta,en}/*.m4a`, keyed by a hash of the exact text. Changing any fixed line's text means it falls back to the browser or server voice.

## Where things are
- **Repo:** `github.com/devasahithiyan/ezhuthu`. **`main` is the working branch.** `product` is kept identical to `main` (push `HEAD:main HEAD:product`).
- **Live site:** Vercel project `ezhuthu`, which deploys production from both `main` and `product`. URL: https://ezhuthu-devasahithiyans-projects.vercel.app
  - Env: `GROQ_API_KEY` is set (production), plus `EZHUTHU_TALK=1` and `EZHUTHU_RESULTS=1`.
  - Data on Vercel lives in an ephemeral `DATA_DIR`.
- **Locally:** `DATA_DIR=$HOME/ezhuthu-data uvicorn app.main:app --port 3000`, with the Groq key from `.env`.
- **Stale copy:** the owner's Desktop `ezhuthu/` folder is an old, separate copy (round 53). Never work in it or copy it over a clone.

## Finale
- **When and where:** Sunday 13 Dec 2026, Scaler campus, Electronic City. A 5-hour build sprint, then evaluation.
- **Round 1, by mentors:**
  - build depth 50%: logic, data and fallbacks beyond the APIs;
  - live reliability 20%: mentors use it off-script;
  - voice-first flow 15%;
  - user fit for voice 15%.
- **Round 2, by the jury (top 15):** problem and market, competitive edge and moat, technical depth, and risks, 25% each.
- **Special awards:** Best UX, Moonshot, Best Use of Voice.
- **Rule for changes now:** only tested changes go to `main` (it deploys live). Do one rehearsal on the new screens before presenting.

## How to change code safely (do all of this before every push)
1. `pytest -m "not e2e"` (unit; about 1,920 tests, about 3 min).
2. `EZHUTHU_SLOW=1 pytest -m slow` (about 10 min).
3. `pytest -m e2e`, twice (Playwright with real Chrome, `channel="chrome"`, about 8 min each). Don't run `playwright install`.
4. `node tests/lobby_unit.mjs` (exam-list logic).
5. `python tools/guard_diff.py <last-pushed-commit> WORKTREE`. Every changed intent result must be intended; list them.
6. `python tools/freeze_demo.py --check`: **0 output differences** is required.
   - FILE-hash lines for files you changed on purpose are expected.
   - Re-snapshot with `--write` **only with the owner's approval**. The owner has approved it each time so far, but ask.
7. Commit with a clear message, then push `HEAD:main HEAD:product`. Check the Vercel deploy is READY.

## Decisions the owner made (do not reverse without asking)
- **Teacher page:** stays open, with no PIN and no localhost limit.
- **No "Let in"/admit step:** students can check in and write any time. It was built, then dropped on request.
- **Three photos during timed exams:** on by default, a prototype.
  - The student is told once at the start.
  - The teacher sees the photos only on the answer paper while marking; never on the download.
  - No face screening.
  - A missing camera never blocks the exam.
- **Talk screening before submit:** rules plus Groq.
  - It asks about each flagged sentence; nothing is deleted without a yes.
  - It checks all written answers (blank, short, long; not multiple choice) and is skipped when time is up.
- **Downloaded answer sheet:** only the header (title, name, roll number, date, Total) and the questions, multiple-choice options, answers and marks. No audit, voice or "verified" text.
- **UI:**
  - Students: large, high-contrast, dark by default (WCAG AAA where possible). After any key and 5 s, the home page speaks the open exams.
  - Teachers: a calm, professional dashboard (WCAG AA), with rare actions under "More".
- **Working style:**
  - Sonnet builds, Opus plans and reviews, Haiku does mechanical checks.
  - Keep usage low.
  - Give short, plain status updates.
  - Push only after all tests pass.

## Built on 12 Dec (rounds 58–59), all live
- **Round 58:**
  - a sentence said right after Pause is no longer lost (a 423 now pauses and asks again);
  - "time is up" at 0:00;
  - weak yes replies ("ok", "sure") no longer submit;
  - formal Tamil navigation commands;
  - Tamil singular for 1;
  - the exam-list yes/no and "go back" fixes.
- **Status questions:** "Did I attend all the questions?" (and Tamil forms) are the status command.
- **Talk screening:** before submit (`POST /api/session/{sid}/screen`).
- **Student UI redesign and voice-first home.**
- **Teacher UI redesigns:**
  - round 1: design tokens and dark mode;
  - round 2: decluttered layout, a marking page with Full/Zero, comments, a sticky total, previous/next student and autosave, `final_marks()` as the single source of marks, and the clean print sheet.
- **Exam photos:** `app/secure.py`, `static/exam_photos.js`, `sheet_photos.js`, `teacher_secure.js`, and the camera check on `check.html`.
- **Check-in in Hindi script:** names Wispr Flow types in Hindi script (देवा) are read as Latin letters (`app/lobby.py`, `devanagari_to_latin`).
- **e2e test-name fix:** `unique()` always starts its suffix with a letter. Digit-only suffixes were read as roll numbers.

## Known gaps and risks
- Photos are tested only with Chrome's fake camera. Real permission prompts need the teacher to allow the camera once per laptop ("Test this computer").
- The rules alone miss some talk, for example "What is on my screen?". Groq catches it.
- Wispr Flow may guess Hindi. Set its languages to English and Tamil only, with auto-detect off.
- Changing lines (the student's own answers, new questions) use the browser voice. Chrome on a Mac may have no good Tamil voice.

## After the finale (agreed backlog)
- A natural cloud voice for changing lines: try Sarvam Bulbul, then Google/Azure; cache each line; keep the current voice as the fallback. Later, an offline AI4Bharat voice for schools.
- Bare Tamil edit verbs; removing echo fragments; a 5-mark answer dropped as an echo; colloquial phrases on blank questions.
- A two-tab overwrite revision check; waiting-room impersonation and same-name check-in; disk-write caps.
- English polite lead-ins; teacher items (unused starts pile up, Download opens print, backup restore).
- The talk-screening rules: catch "what is on my screen" without Groq. A "yes, and…" reply keeps only the yes.
