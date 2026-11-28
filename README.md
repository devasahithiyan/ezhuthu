# எழுத்து · Ezhuthu

**Blind students write their exams by voice, in Tamil or English, without a scribe.**

The app reads a real question paper aloud: fill in the blanks, choose the answer, 2-mark and 5-mark answers. The student holds one key, speaks, hears back exactly what was written, and fixes it by voice. Every change is confirmed with yes or no. The teacher gets the paper filled in, **in handwriting**, with provisional marks for the objective questions, an audit trail the server checks, and the microphone recording behind every answer.

Built for the Scaler × Wispr Flow "India Runs on Voice" hackathon, theme **Inclusive education**. Languages today: **Tamil and English**; the goal is every Indian language (a language is a set of prompts, command words and a voice).

## Why
In India a blind student writes exams through a human scribe, who reads the questions and writes down what the student says. The student cannot write, check or correct an answer alone, and cannot even practise without someone free to help. In Feb 2026 Tamil Nadu's exam directorate planned to use college students and volunteers as scribes for board exams, which drew objections that untrained scribes cause transcription errors ([DT Next](https://www.dtnext.in/news/tamilnadu/tamil-nadu-drop-circular-on-using-untrained-students-as-scribes-cpm)). Ezhuthu lets the student write alone, and gives the school evidence that the answers are the student's own.

## Run it (one command, no keys)
```bash
docker compose up --build
```
Open <http://localhost:3000> in **Chrome**, allow the microphone, and press **E** (English) or **T** (Tamil). The exam starts by itself. Voice input is the **[Wispr Flow](https://wisprflow.ai) app**: hold its key (fn on a Mac), speak, let go. Set Wispr Flow to the exam's language with auto-detect and styles off. No Wispr Flow? Hold **Esc** to use Chrome's own speech recognition. Teachers: <http://localhost:3000/teacher>.

## Try it in 30 seconds
| Say | What happens |
|---|---|
| "chloroplast" / "பசுங்கணிகம்" | fills the blank, read back: "Blank filled with: chloroplast" |
| "B", "option B", "ஆ", "the second one", "acid" | picks the option; "no, I mean A" changes it |
| a sentence | written and read back: "I heard. Sentence 1: …" |
| "delete the last sentence" → "yes" | every change is read out and confirmed |
| "Ohm. Next question." | writes "Ohm", then moves on |
| "what was the question", "how much time is left", "என்ன கேட்டாங்க" | repeats the question, says the time |
| "I want to change my answer" | deletes this answer after a yes, so you can say it again ("undo" brings it back) |
| "I am done" | names any unanswered question, then submits on a plain "yes" |

All commands: say "help" / "உதவி", or see [docs/FEATURES.md](docs/FEATURES.md).

## What is checked, and how
- **710 automated tests** (`pytest`, no keys, no network): cleanup never adds a word, commands vs answers in both languages, Tamil yes/no (negation comes last), the audit replay, the exam clock.
- **24 rounds of hostile review** from a blind student's point of view, each re-verifying the last round's fixes ([docs/review_log.md](docs/review_log.md)).
- **Integrity:** the server records every utterance as it arrives and replays the audit log on every save; an answer sheet that does not match what the server received says "Audit check FAILED".
- **Optional AI:** with a free `GROQ_API_KEY`, any wording is understood ("can we move on?"); it never writes answer text, never submits, and answer content is never obeyed as a command. Without it, built-in rules cover the common phrasings. See `.env.example` for all optional keys, and set `TEACHER_PIN` for real use (without it, answer sheets are open to anyone on the network).

## Honest current state
- **Not approved by any exam board.** Boards decide which devices are allowed. Today this is a working tool for practice and school-level tests, built so a board could audit it.
- **Tamil speech recognition is not perfect.** One independent study reports about 30% word error for leading Tamil engines, so the app reads back every answer and makes correction easy. Our own measured numbers will be published here once recorded: `tools/accuracy/wispr_accuracy.py` measures word error rate and command understanding on real speech through Wispr Flow (20 lines per language, about 5 minutes).
- **Not yet tested with a blind student.** The demo was run by a sighted builder with eyes closed.
- **Prompts may not sound natural.** The Tamil prompts were written by the team and need review by more native speakers and teachers.

## Next
- Offline mode with open-source AI4Bharat IndicConformer, for exam halls with no internet.
- More Indian languages (Hindi, Telugu, Kannada, Malayalam, Bengali, Marathi…); Tamil and English are done.
- A locked kiosk mode for exam centres.
- A pilot with a Tamil Nadu school for the visually impaired.

## Built with Wispr Flow
- **In the product:** the Wispr Flow app is the student's voice input. The student holds the Wispr key, Wispr types the Tamil or English words, and Ezhuthu turns them into answers, commands and confirmations.
- **On the teacher side (in development):** teachers will dictate their own question papers with the Wispr Flow app.
- **While building:** requirements, prompts to the AI coding tool, this README and the pitch deck were dictated with Wispr Flow.
