# QA report: class exams, check-in, practice, pause, demo, several exams at once

Cloud session, test only. Tested against `main` at 4206ef1. No app code was changed.

**Setup:** a venv with `requirements.txt`, `requirements-dev.txt` and `requirements-e2e.txt`. The server ran as
`DATA_DIR=/tmp/ezqa GROQ_API_KEY= ANTHROPIC_API_KEY= WISPR_API_KEY= TTS_ENGINE=browser uvicorn app.main:app --port 3200`.
`TTS_ENGINE=browser` sends every spoken line through `speechSynthesis`, so the e2e speech stub records it. The browser was
the pre-installed Chromium (`/opt/pw-browsers/chromium`), driven by Playwright with the speech stub from
`tests/e2e/conftest.py`. Utterances were typed into `#wispr-box` (exam page) or `#said` (exam list). Before each utterance
the script waited until the app was idle: `turns` had advanced, `busy` was false and the page was not speaking. The exam
list's own 1-second settle timer was also respected. Each bug below was reproduced at least twice. All scripts are in
`/tmp/qa/` on the test machine (not in the repo).

"Heard" means the exact line the app spoke, as captured by the speech stub.

---

## Confirmed bugs

### 1. CRITICAL: a sentence spoken just after the teacher presses Pause is lost, and the student is never told
**Steps (English and Tamil):** start a class exam with codes. On the student laptop, go to question 3 and dictate
"Acids turn blue litmus red." (it is saved). The teacher presses **Pause** (`POST /api/session/<id>/pause`). The tab
checks the clock every 5 s, so for up to 5 s it does not know about the pause. In that window the student says
"Bases turn red litmus blue." (Tamil: "காரம் சிவப்பு லிட்மசை நீலமாக்கும்."). Then the teacher presses **Resume**.

**Heard:** the "received" double beep, then *"Your teacher has paused the exam. The clock has stopped, so you lose no
time. Please wait until your teacher starts it again."* After Resume: *"The exam has started again. 30 minutes left.
You are on question 3."* Nothing at any point says that the last sentence was not written.

**Expected:** the student is told that the sentence was not written and to say it again, as already happens for a
sentence said *after* the tab knows about the pause (*"The exam is still paused, so that was not written…"*). Better
still, the sentence is kept and written on resume.

**What happened:** `/api/clean` answered 423. `record()` (`static/app.js:882`) does not handle 423, so the error rises
out of `onAnswer` → `handle` → `takeUtterance` (`static/app.js:679`) as an unhandled rejection
(`Error: /api/clean 423: the exam is paused by the teacher`). The sentence is not in the browser's answers, not in the
server's `session.json` and not in `utterances.jsonl`. It is lost for good, and the student believes it was saved.
The same path serves blank answers and choices. Reproduced in English and in Tamil.

### 2. MAJOR: a second check-in under the same name silently deletes the first laptop's check-in; that student finishes all five steps and then hears silence
**Steps:** publish an English exam with the class list `Meena, Arun`. Laptop A: press 1, say "Meena", "yes". A is now
at the sound check. Laptop B: press 1, say "Meena", "yes". A continues: "Hello testing", "yes", "start".

**Heard on A:** the sound check, the instructions and *"Your exam starts after the count…"* 3, 2, 1, all as normal.
The exam page then opens and says **nothing**. The screen shows `Could not start: /api/session/… 404 session not
found`. Only after a key press does A hear *"The exam could not start. Please call your teacher."*

**Expected:** the second check-in is refused, or the first laptop is told at once (at its next step) that this name was
taken on another laptop. A blind student should not walk through three more steps on a dead session.

**Cause:** `exam_join` (`app/main.py:1308`) treats every earlier check-in that has not started as "a reload of the
exam list" and deletes it (`shutil.rmtree`). It cannot tell a reload from a second laptop, or from a classmate whose
name was misheard. The lobby's `ready`/`started` calls then fail silently (`lobby_logic.js`, the `instructions()` and
`countdown()` catches, marked "the teacher's view only"). The README says "two laptops can't check in as one student
at the same moment"; in practice the second one wins and the first is not told.

### 3. MAJOR: "It is not me." counts as yes, so a student can check in as someone else
**Steps:** a Tamil exam with the list `Meena, Arun`. Say "மீனா", which is heard as *"நீங்கள் Meena தானா?…"*. Reply
"It is not me."

**Heard:** *"வணக்கம், Meena. இப்போது ஒரு சிறிய ஒலிச் சோதனை…"*. The student is checked in on Meena's answer paper.

**Cause:** `YES` in `static/lobby_logic.js:16` contains "it is" and only checks how the reply starts. The same
function also gives `"ஆமா இல்ல"` → yes and `"Correct, no wait"` → yes. In the exam itself (FEATURES.md) a short reply
with a negative anywhere is a no, and Tamil negation comes last. The check-in does not follow those rules. If the
wrong student then starts, the real Meena hears *"Meena has already started this exam. Please call your teacher."*

### 4. MAJOR: at the instructions step, "go back", "yes, one minute" and "சரி, ஒரு நிமிஷம் இருங்க" start the timed exam
**Steps:** check in to any exam and reach step 4 (the instructions, which end "When you are ready, say start"). Say
"go back" (or "Go back to the list", "go to the list", "yes, one minute", "Ready? Not yet.", "சரி கொஞ்சம் இருங்க",
"ஆமா ஒரு நிமிஷம் இருங்க").

**Heard:** *"Your exam starts after the count…"* "3." "2." "1.", and the timed exam opens. Tamil:
*"எண்ணி முடித்ததும் உங்கள் தேர்வு தொடங்கும்…" "மூன்று." "இரண்டு."*

**Cause:** `case "ready"` (`static/lobby_logic.js:388`) checks `isStart` before `isBack`. `START` (`:18`) contains the
bare words "go", "yes", "சரி" and "ஆமா", and only looks at how the reply starts. So "go back" never reaches the
"back" handling the code has for this step, and "OK, wait a minute" in Tamil starts the clock. Checked with node
against the real `isStart`/`isBack`, and in the browser for "go back" and the Tamil phrase.

### 5. MAJOR: in a class list with two students of the same name, the first one can never check in by voice; both hear that they are not on the list
**Steps:** a class list `12 Meena, Kumar, Kumar, …`. The server stores it as `Kumar`, `Kumar (2)`. On `/exams`, say
any of: "Kumar", "Kumar 1", "குமார்".

**Heard:** *"I could not find Kumar on the class list. Please say your name or roll number again."* (Tamil exam:
*"குமார் என்ற பெயர் வகுப்புப் பட்டியலில் இல்லை…"*). After the third try: *"If it still does not work, please call your
teacher."*

Only the exact words "Kumar 2" reach the second Kumar (*"Are you Kumar (2)? Say yes or no."*). Nothing tells either
student that "2" is needed. **Nothing at all reaches the first Kumar:** `_name_part()` turns both entries into "Kumar"
(two exact matches), and the sound-key scores tie, so `match_roster` (`app/lobby.py:136`) returns None. "Kumar 1"
finds no number and falls back to the same tie. The first Kumar cannot start the exam from the exam list. The teacher
has to use class codes instead.

**Expected:** "There are two students called Kumar. Please say your roll number" (or "your full name"), never "not on
the class list". The same wrong message is given for any two names that sound alike: `Karthik`/`Karthick` (said
"கார்த்திக்"), `Divya`/`Dhivya` (said "திவ்யா").

### 6. MAJOR: roll numbers that share digits (21CS045, 21CS046…) never match
**Steps:** a class list `21CS045 Vel, 21CS046 Ravi`. Say "21CS046" or "21 CS 046".

**Heard:** *"I could not find 21CS046 on the class list…"*

**Cause:** `match_roster` (`app/lobby.py:105-111`) takes only the *first* number in what was said ("21") and looks for
it in each entry. Every student of a college-style list has "21", so there are several hits and it returns None. In a
whole class of 21CSxxx roll numbers, nobody can check in by roll number. Also unmatched: a roll number said in words
("twelve", "பன்னிரண்டு", "one two"), and "Meena twelve". This matters most when names clash, because the roll number
is what the student is asked to say.

### 7. MAJOR: two exams with the same paper are read out identically, so a student cannot tell which is theirs
**Steps:** publish the sample paper twice in English, for two classes (class names "10A" and "10B").

**Heard:** *"Eh-loo-thoo. 2 exams are ready for you. Press 1: Class 10 Science — model exam. 4 questions, 9 marks, 20
minutes. Press 2: Class 10 Science — model exam. 4 questions, 9 marks, 20 minutes. …"*

The class name is never read (`L.item`, `static/lobby_logic.js:84`; `/api/exams` does not send `class_name`). A
student who picks the wrong one hears *"I could not find Meena on the class list"*, not "this exam is for another
class, say back". Running two or three class exams on one server (this report's item 5) makes this likely.

### 8. MINOR: without a class list, anything said at "Who are you?" becomes a name
Exam with no class list, step 2. "Sorry, what?" → *"Are you Sorry, what? Say yes or no."* "Repeat please" → *"Are you
Repeat?"* "Wait a minute" → *"Are you Wait a minute?"* With a class list, "Repeat" → *"I could not find Repeat on the
class list."* The prompt is never repeated at this step (`case "name"` in `lobby_logic.js` does not check
`isRepeat`). Saying "no" recovers, so this is minor.

### 9. MINOR: two students of the same name in an exam with no class list
The second Asha hears *"Asha has already started this exam. Please call your teacher."* Saying "Asha Ramesh" works, but
nothing suggests it. In the mark list and the answer-paper file names the two are told apart only by their totals.

### 10. MINOR: the mark list (CSV) problems seen with several class exams
Seen in `/api/marks.csv` (all) and `?sitting=`:
- There is no roll-number column. The student cell holds the class-list line as typed ("12 Bala", "7 Arun"), although
  the setup keeps `student_name` and `roll` apart and the answer sheet shows them apart (round 57).
- The CSV of all papers has no class or exam column. Two students called "Asha" in different class exams show as two
  identical-looking rows. "Kumar" and "Kumar (2)" do not say which physical student is which.
- Rows for papers not submitted show the raw mode "exam" in the *Kind* column; submitted rows say "Timed exam"
  (`app/main.py:1636` against `:1631`).
- The answer-sheet file name is "Answer sheet - Asha - Class 10 Science — model exam" for both Ashas, so saving the
  second PDF overwrites the first.

### 11. MINOR: going back to the list after checking in leaves a phantom student in that exam
**Steps:** an exam with no class list. Check in as "Gopal" and reach the instructions. Say "back". A plain "back"
works here, but "go back" starts the exam (bug 4). The list is read again.

**Result:** the session made at check-in stays. The teacher's exam-list panel counts `ready: 1`, and the exam's mark
list has `Gopal,,Class 10 Science — model exam,exam,not started`, for a student who chose another exam. `back()` in
`static/lobby_logic.js` forgets the session without telling the server.

### Not possible (a gap, not a bug): reopening a submitted exam
The task asked to reopen a submitted exam from the teacher side. That is not possible. `POST /api/session/<id>/new-code`
answers 409 "this exam was already submitted". "Open again" is shown only for exams that are not finished and not part
of a class exam (`static/teacher.js:1015`). A student who says "yes" to submitting by mistake cannot continue. The
reopened page correctly says the exam is over (existing test `test_reopen_finished.py`). If this is intended, it should
be written down for teachers. If it is not, it is a missing feature.

### Not verified (needs real voices)
- In a Tamil exam the confirm reads an English-letters name inside a Tamil sentence (*"நீங்கள் Meena தானா?"*). In an
  English exam a Tamil-script name is read by the English voice (*"Are you மீனாட்சி?"*). Whether Vani and Rishi say
  these names properly can only be checked on the Mac with real voices.
- The practice confirm reads *"…நடக்கிறது.?"* / *"…in the leaves.?"* (a full stop followed by "?"). This is harmless
  with the stub; check that a real voice does not say "dot".

---

## What worked

**1. Whole-class exam with codes (`/join`), English and Tamil**
- `class-start` made one paper and one code per student. A list `Asha, Kumar, Kumar, மீனா` became `Kumar (2)`, with a
  Tamil name kept.
- The `/join` page answered a wrong code (*"no exam with that code, or it was used already…"*), text that is not a code
  (*"that is not an exam code…"*) and a used code (refused). A lower-case code with spaces worked. Each page names the
  student (*"Exam of Kumar (2). Opening…"*).
- **The same student on two laptops (codes):** after answering Q1 and Q2, the teacher's **New code** was used on a second
  laptop. It heard *"Welcome back. Your answers are safe…"* and resumed at Q2 with both answers. The old laptop's next
  sentence was refused with *"This exam was opened on another computer, so this page can no longer save. Please call
  your teacher."* (said twice, which is harmless).

**1. Exam list (`/exams`), five-step start, English and Tamil**
- The list, check-in, confirm, sound check, instructions, "start" and countdown ran through to the exam page, which began
  by itself (handoff) with the welcome and question 1. Tamil throughout: ஒன்று, என் பெயர் மீனா, இல்லை, ஆமாங்க, ஆமா
  சரியா இருக்கு, என்ன (repeats the instructions), தொடங்கு.
- Matching that worked: "Meena"/"மீனா"/"My name is Meena"/"12"/"Roll number 12"/"ரோல் நம்பர் 12" → `12 Meena`;
  "Meenakshi"/"meenatchi" → `மீனாட்சி`; "Selvi" → `செல்வி`; "Arun" vs "Aruna" (and அருண் vs அருணா) kept apart; "Senthil"
  → `Senthil Kumar`; "Laxmi"/"லக்ஷ்மி" → `Lakshmi`; "இல்ல, நான் அருண்" moved straight to *"நீங்கள் Arun Kumar தானா?"*.
- A started name is refused on a second laptop (*"Asha has already started this exam…"*).
- Extra time: an exam list with 15 extra minutes gives 35 minutes; a class exam with +10 says *"Time: 30 minutes"*; a
  practice exam has no time.

**2. Practice round and practice mode**
- **Before an exam** (first time on a laptop), English and Tamil: offer → yes → sentence read back → "delete the last
  sentence" / "கடைசி வாக்கியத்தை நீக்கு" → yes/no question → yes → "what was the question" / "என்ன கேட்டாங்க" → *"Well done,
  practice is over…"*. Then the exam with all answers empty. Nothing from practice reached the server (no events, no
  answers).
- **Practice on its own** (`/?practice=1`, E or T): skip, a blank, *"This paper has no time limit."* /
  *"இந்தத் தேர்வுக்கு நேரக் கட்டுப்பாடு இல்லை."*, finish and submit.

**3. Pause and extra time**
- Pause and resume gave the time back exactly (1797 s left before and after). A sentence said after the tab knew about
  the pause was refused out loud and not written (correct). Resume says the time left and the question number. The
  only problem is the window in bug 1.

**4. Demo stage (`/static/demo.html`)**
- **English (fallback script):** "Carbon dioxide, no wait, I mean oxygen" → oxygen; "What was the question?"; "Base, no,
  acid" → A; dictation; delete the last sentence → yes; read my answer; time left; I am done → yes. The teacher pane
  turned into the answer paper by itself, verified.
- **Tamil:** "கார்பன் டை ஆக்சைடு, இல்ல இல்ல, ஆக்சிஜன்தான்" → ஆக்சிஜன்தான் (marked ✓ 1/1); என்ன கேட்டாங்க; ஆ then
  "இல்ல, அ" → அ; dictation; "நீக்காதீங்க" → nothing changed; read; time; முடிஞ்சது → ஆமா. The answer paper appeared with
  *"Answers verified"* and the "கேட்டது" line. A demo still works while exams are on the list (it opens with
  `?session=`).

**5. Three class exams at once, nine students, interleaved**
- Class exam A: English with codes (Asha, 12 Bala, Kumar, Kumar (2)). Exam B: Tamil exam list with a class list
  (மீனா, Selvi, 7 Arun). Exam C: English exam list with no class list (a second Asha, Dev). Every check-in step and
  every exam utterance was sent to all nine laptops before waiting for any of them, so the server handled them at the
  same time.
- **No answer crossed between students.** Each student's unique marker word, blank word and choice appear only in that
  student's `session.json`, on their own `/print/answer-paper/<id>`, and on their own page of
  `/print/answer-papers?sitting=…`. Every paper says *"Answers verified"*.
- **Marks:** with Q3 = 1.5 and Q4 = 4 given by the teacher, every total was right (7.5 where blank and choice were
  right, 6.5 with one, 5.5 with none). Each sitting's CSV lists exactly its own students, with the right Q1–Q4 columns.
  Tamil names and the Tamil paper title are kept in the CSV.

**Not covered here:** real voices, real Wispr Flow and real microphones (stubbed). The teacher page's own UI for
publishing and class start (the API was used; another agent covers the teacher page). The 404s in the console were
`/favicon.ico` only.
