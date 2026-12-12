# எழுத்து · Ezhuthu

**Blind students write their exams by voice, in Tamil or English, without a scribe.**

The app reads a real question paper aloud: fill in the blanks, choose the answer, 2-mark and 5-mark answers. The student holds one key, speaks, hears back exactly what was written, and fixes it by voice. Every change is confirmed with yes or no. The teacher gets the paper filled in, **in handwriting**, with provisional marks for the objective questions, an audit trail the server checks, and the microphone recording behind every answer.

**▶ Live demo: <https://ezhuthu-devasahithiyans-projects.vercel.app>** (Chrome; press **E** for English or **T** for Tamil) · teacher page: <https://ezhuthu-devasahithiyans-projects.vercel.app/teacher>
<sub>The live demo is for trying it out: exams there are temporary and public, and read-backs of your own words use the browser's voice (questions and prompts use the natural voices). For real use, run it yourself with Docker below.</sub>

Built for the Scaler × Wispr Flow "India Runs on Voice" hackathon, theme **Inclusive education**. Languages today: **Tamil and English**; the goal is every Indian language (a language is a set of prompts, command words and a voice).

## Why
In India a blind student writes exams through a human scribe, who reads the questions and writes down what the student says. The student cannot write, check or correct an answer alone, and cannot even practise without someone free to help. In Feb 2026 Tamil Nadu's exam directorate planned to use college students and volunteers as scribes for board exams, which drew objections that untrained scribes cause transcription errors ([DT Next](https://www.dtnext.in/news/tamilnadu/tamil-nadu-drop-circular-on-using-untrained-students-as-scribes-cpm)). Ezhuthu lets the student write alone, and gives the school evidence that the answers are the student's own.

## Run it (one command, no keys)
```bash
docker compose up --build
```
Open <http://localhost:3000> in **Chrome**, allow the microphone, and press **E** (English) or **T** (Tamil). The exam starts by itself. Voice input is the **[Wispr Flow](https://wisprflow.ai) app**: hold its key (fn on a Mac), speak, let go. Set Wispr Flow to the exam's language with auto-detect and styles off. **Use headphones** if you can: with speakers, Wispr can also hear the app reading the question (the app removes its own words, and tells you when it did). No Wispr Flow? Hold **Esc** to use Chrome's own speech recognition. Teachers: <http://localhost:3000/teacher> (no password; anyone who can reach this computer can open it).

Setting up an exam for a class? Open the printable teacher guide (one or two A4 pages): [`static/guide.html`](static/guide.html), or `/static/guide.html` on the running server.

## Try it in 30 seconds
| Say | What happens |
|---|---|
| "oxygen" / "ஆக்சிஜன்" | fills the blank, read back: "Blank filled with: oxygen" |
| "carbon dioxide, no wait, I mean oxygen" | keeps only the corrected word |
| "B", "option B", "ஆ", "the second one", "acid" | picks the option; "no, I mean A" changes it |
| a sentence | written and read back: "I heard. Sentence 1: …" |
| "delete the last sentence" → "yes" | every change is read out and confirmed |
| "Oxygen. Next question." | writes "Oxygen", then moves on |
| "what was the question", "how much time is left", "என்ன கேட்டாங்க" | repeats the question, says the time |
| "I want to change my answer" | deletes this answer after a yes, so you can say it again ("undo" brings it back) |
| "I am done" | names any unanswered question, then submits on a plain "yes" |

All commands: say "help" / "உதவி", or see [docs/FEATURES.md](docs/FEATURES.md).

## Features today
**For the student (all by voice, nothing to see)**
- **One key to start:** press E (English) or T (Tamil), or say "English" / "தமிழ்"; the exam starts by itself.
- **A real question paper, read aloud:** section headings, the question, its options and marks. One question per section in the bundled Class 10 Science paper: fill in the blank, choose the answer, a 2-mark and a 5-mark answer.
- **Every answer is read back** ("I heard. Sentence 1: …"); "brief" switches to short confirmations, "full" back.
- **Fix anything by voice:** change or delete a sentence, add after it, undo, rewrite the whole answer ("I want to change my answer"); every change is read out and confirmed with yes or no.
- **Speaks the way students talk:** corrections ("no wait, I mean oxygen", "base, no, acid"), answer + command in one breath ("Oxygen. Next question."), spoken Tamil forms (ஆக்சிஜன்தான், polite -ங்க), Tamil yes/no read the Tamil way (negation comes last: "நீக்காதீங்க" = don't delete).
- **Never lost:** where am I, what was the question, how much time is left, read my answer, slower / faster, help.
- **Come back later:** "flag this question", then "review" names every unanswered and flagged question; "I am done" names them too before asking yes or no.
- **Stop the app talking at any time:** press any key, say "stop", or just start speaking; "repeat" brings back what was cut off.
- **A one-minute practice round** the first time, before the exam: nothing in it is recorded and the clock has not started.
- **Settings remembered on the device:** speed, short or full read-backs, sound cues; distinct sounds for saved, flagged, error, time warning and submitted.
- **Small talk is never written in** ("hello", "okay", "வணக்கம்") without asking; submitting needs a plain "yes", and "I am done" first names any unanswered question.
- **Exam mode:** server-timed clock with compensatory extra time, a time warning and auto-submit; practice mode has no timer. Closing or reloading the tab resumes where it stopped.
- **Natural Tamil and Indian-English voices**, and a large, high-contrast screen for low-vision students.

- **A proper start, by voice:** at `/exams` the student hears only the exams the teacher published, picks one by
  number, checks in by name or roll number, does a sound check, hears the instructions, then says "start".

**For the teacher / invigilator**
- Start an exam in Tamil or English, practice or timed, with extra time and the student's name.
- **The answer paper in handwriting:** words in the blanks, chosen options circled, sentences on ruled lines; **provisional marks** for blanks and choices (✓ / ✗ / "? check"); written answers left for the teacher.
- **▶ the student's own voice** behind every answer, recorded when it was spoken.
- **Audit check:** the server keeps its own record of every word and replays the log; any sheet that does not match says "Audit check FAILED".
- **Mark the written answers on the sheet:** type the marks for each answer (halves allowed; blanks and choices start with their provisional mark, which the teacher can change). The total updates as you go, and the answer-papers list shows each paper's marks and how many answers are still to mark.
- **A class mark list** to download as a spreadsheet (CSV for Excel, LibreOffice or Google Sheets, Tamil names kept): totals for every paper, or one column per question for one paper.
- **Download each student's answer sheet as a PDF**, with the name and roll number at the top; print or save the paper as PDF; a list of all papers with status and objective score, a search by student, delete, and a one-click backup (ZIP) of every paper.
- **A whole class at once:** save a class list (one student per line), then start the exam for everyone; each student gets a one-time exam code. On each laptop the invigilator opens `/join` and types the code; a lost tab or broken laptop gets a new code for the same answer paper. (The other laptops reach this computer over the school Wi-Fi: `docker compose up` already listens on the network; the teacher page shows the address.)
- **An exam list:** publish exams for students to pick by voice (each in its own language, with or without a class
  list), close or remove them, and watch each student go from checked in to ready to writing.
- **A teacher page made for teachers:** three tabs (Start an exam, Question papers, Answer papers), plain words, no password and nothing to set up.
- **Make a question paper two ways:** type it in a simple form, or paste a paper you already have (from Word or a PDF; numbered questions, options and marks are picked up, and each question that still needs something is marked). Fill-in-the-blank, choose-the-answer, match-the-following, short and long questions with their marks, answers and key words, in Tamil or English. "Preview" lists every question as students will get it before saving; papers can be edited or deleted later, and exams already taken keep the version they were taken on.

- **Pause an exam:** a student is unwell, the power goes, a fire drill: "Pause" on the answer-papers list stops that student's clock. The student hears that the exam is paused and that no time is lost; nothing can be written until "Resume", when they hear the time left and which question they are on. The answer paper says how long it was paused.
- **Exam-screen record:** during a timed exam the answer paper says whether another window or tab came in front of the exam, how often and for how long (moments under 2 seconds are ignored). It is worded as information for the teacher, not an accusation.
- **Copy any paper to change it,** including the sample paper, and **print a question paper** for the invigilator, with or without the answers.

**For whoever runs it**
- One command, no keys: `docker compose up`. Optional free Groq key to understand any wording.
- A diagnostic log (no answer text unless debugging) and an accuracy tool for real speech (`tools/accuracy/`).

## For evaluators: the demo stage
Open `/static/demo.html` for a one-click demo: press "New Tamil exam" or "New English exam", and the student pane (voice only) and the teacher pane appear side by side. When the student says yes to submitting, the teacher pane turns into the answer paper by itself. It is not linked from any school page.

## What we will add
- **More Indian languages:** Hindi, Telugu, Kannada, Malayalam, Bengali, Marathi. A language is a set of prompts, command words and a voice.
- **More subjects and papers:** Maths (spoken formulas), Social Science, languages; past board papers.
- **Offline mode** with open-source speech recognition (AI4Bharat IndicConformer) for exam halls without internet.
- **A locked kiosk mode** for exam centres, so the device can only run the exam.
- **Measured accuracy and a pilot:** published word error rates on real student speech, and a pilot with a Tamil Nadu school for the visually impaired, before any exam-board review.

## What is checked, and how
- **Talk mode (on by default; `EZHUTHU_TALK=0` turns it off):** during the exam the student can ask the app things in their own words: "What did I write for question 2?", "How many questions are left?", "Read question 3", "How many marks is question 4?", and in Tamil "நான் என்ன எழுதினேன்?". It answers aloud from the paper, the student's own answers and the clock. "Is it correct?" and "What's the answer?" get a polite no, and it never helps with an answer. With a Groq key it also answers other questions about the exam, and every model reply is checked on the server before it is spoken. The teacher sees how many times the student asked, and the answer paper lists each question and reply.
- **Spoken results (on by default; `EZHUTHU_RESULTS=0` turns it off):** once the teacher has marked a paper, they can add a note and release it. The student types the short results code at `/results` and hears the total, the note, and each question with their own answer and mark. Space pauses, the arrow keys move, R starts again.
- **Suggest a mark (AI, for the teacher):** on a submitted answer paper, each written answer has a *Suggest a mark* button. It shows which of the question's key points the answer gives (no AI needed), and with a Groq or Anthropic key a suggested mark in halves with a one-line reason, judged by meaning so speech-recognition slips cost nothing. It is only a suggestion: nothing is saved until the teacher gives the mark, and the student's words are never changed.
- **Anyone can re-check the backup, offline:** `python tools/verify_backup.py backup.zip` rebuilds every answer paper from Ezhuthu's own record and checks that cleanup added no word, without the server. `python tools/preflight.py` checks a computer is ready before an exam (server, voice, free space, files on this Mac).
- **1775 automated tests** (`pytest`, no keys, no network): cleanup never adds a word, commands vs answers in both languages, Tamil yes/no (negation comes last), the audit replay, the exam clock, pausing it.
- **End-to-end tests in a real browser** (115 of them, in `tests/e2e`): the real student page in headless Chrome against the real server, speaking through the same box Wispr Flow types into. A timed exam from start to marking and the mark list, pause and resume, a reload mid-exam, a submit made while offline, a whole class joining with codes, the teacher's view of a class exam, the practice round, a Tamil exam, the whole Tamil demo, time given back after the exam computer was off, reopening an exam, a laptop waking from sleep, deleting a paper still being written, the low-space warning, building, copying and printing a paper, the backup, marks kept when leaving a paper, reading a paper aloud, re-checking a backup offline, polite and Indian-English commands, a very long dictation, and the English fallback demo on the demo stage, "Test this computer", and uploading a Word or PDF question paper. Run them with `pip install -r requirements-e2e.txt` and `pytest -m e2e` (Google Chrome must be installed; without Playwright they are skipped).
- **36 rounds of hostile review** from a blind student's point of view, each re-verifying the last round's fixes ([docs/review_log.md](docs/review_log.md)).
- **Answer keys stay off the exam screen:** the student's exam page never receives correct options, accepted answers or model answers. The teacher page has no password, so anyone on the school Wi-Fi who opens it can see papers and answer sheets; run Ezhuthu on a network only staff and exam laptops use.
- **Integrity:** the server records every utterance as it arrives and replays the audit log on every save; an answer sheet that does not match what the server received says "Audit check FAILED".
- **Optional AI:** with a free `GROQ_API_KEY`, any wording is understood ("can we move on?"); it never writes answer text, never submits, and answer content is never obeyed as a command. Without it, built-in rules cover the common phrasings. See `.env.example` for all optional keys.

## Honest current state
- **Code-mixed speech is expected.** Students speak Tamil with English words ("ரெண்டாவது sentence-ஐ delete பண்ணுங்க"). The student screen shows "You said" with the other-script words underlined, then "Understood as" (for example "Edit: delete sentence 2"). These two lines are for sighted helpers and are never spoken.
- **Not approved by any exam board.** Boards decide which devices are allowed. Today this is a working tool for practice and school-level tests, built so a board could audit it.
- **Tamil speech recognition is not perfect.** We quote no error rate yet, so the app reads back every answer and makes correction easy. Measured numbers will be published here once recorded: `tools/accuracy/wispr_accuracy.py` measures word error rate and command understanding on real speech through Wispr Flow (20 lines per language, about 5 minutes).
- **Not yet tested with a blind student.** The demo was run by a sighted builder with eyes closed.
- **Prompts may not sound natural.** The Tamil prompts were written by the team and need review by more native speakers and teachers.

## Built with Wispr Flow
- **In the product:** the Wispr Flow app is the student's voice input. The student holds the Wispr key, Wispr types the Tamil or English words, and Ezhuthu turns them into answers, commands and confirmations.
- **While building:** requirements, prompts to the AI coding tool, this README and the pitch deck were dictated with Wispr Flow.
