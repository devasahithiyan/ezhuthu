# எழுத்து · Ezhuthu

**Blind students write their exams by voice, in Tamil, without a scribe.**

The app reads each question aloud in Tamil. The student holds one key, speaks the answer, and hears back exactly what was written. They fix it by voice ("change the second sentence", "delete the last sentence") and confirm every change with yes or no. When they finish, the app produces a written answer sheet that a teacher can trust. Every word on it is traced to the student's own speech, every change is logged, and the teacher can replay the student's voice behind each sentence.

Built for the Scaler × Wispr Flow "India Runs on Voice" hackathon, theme **Inclusive education**.

## Why
In India, a blind student writes exams through a human scribe, who reads the questions and writes down what the student says. The student cannot write, check or correct an answer on their own, and cannot even practise without someone free to help. Tamil Nadu's exam directorate planned in Feb 2026 to use college students and volunteers as scribes for board exams, and that drew objections that untrained scribes cause transcription errors ([DT Next](https://www.dtnext.in/news/tamilnadu/tamil-nadu-drop-circular-on-using-untrained-students-as-scribes-cpm)). Ezhuthu lets the student write alone, and gives the school evidence that the answers are the student's own.

## Run it (one command)
```bash
docker compose up --build
```
Open <http://localhost:3000> in **Chrome** and allow the microphone. No keys are needed. Without keys, speech recognition uses Chrome's built-in Tamil recogniser, and the screen says so.

To use Wispr Flow speech recognition and keep recordings, copy `.env.example` to `.env` and set `WISPR_API_KEY`.

| Variable | Needed? | What it does |
|---|---|---|
| `WISPR_API_KEY` | optional | Tamil speech-to-text through the Wispr Flow Voice Interface API; every recording is kept as evidence. |
| `ANTHROPIC_API_KEY` | optional | Understands unusual spoken edit commands when the built-in rule parser cannot. It never writes answer text. |
| `CLAUDE_MODEL` | optional | Model for the above (default `claude-opus-5-5`). |
| `WISPR_BODY_STYLE`, `WISPR_API_URL` | optional | Advanced overrides for the Wispr request. |

**Tamil voice:** Prompts are spoken with the device's Tamil voice. On macOS, add one in System Settings → Accessibility → Spoken Content → System voice → Manage voices → Tamil. On Android, install Google Tamil text-to-speech. Without a Tamil voice, the app speaks English and shows a notice.

Run tests (no keys, no network):
```bash
pip install -r requirements-dev.txt && python -m pytest
```

## What it does (all of this runs today)
**Student (voice only, one key)**
- **Hold space** (or the big button) to speak and release to stop. A beep marks the start and a double beep the end.
- The app reads the paper aloud: the question, its marks, and the time left.
- **Answering:** anything longer than a few words is answer text. It is cleaned only by removing fillers (உம், அது வந்து) and adding punctuation, then read back numbered ("வாக்கியம் 3: …").
- **Commands** (said on their own):
  - தொடங்கு start
  - மறுபடி repeat
  - படி read my answer
  - எழுத்துக்கூட்டு 2 spell sentence 2, letter by letter
  - அடுத்த / முந்தைய கேள்வி next / previous
  - கேள்வி 3 go to question 3
  - நேரம் time left
  - மெதுவா / வேகமா slower / faster
  - உதவி help
  - முடிஞ்சது finish
- **Editing:** say திருத்தம் (edit), then one of:
  - இரண்டாவது வாக்கியத்தை மாற்று (replace sentence 2)
  - கடைசி வாக்கியத்தை நீக்கு (delete the last sentence)
  - இதற்குப் பிறகு சேர் (add after this)
  - ரத்து (undo)

  Every change is read out and applied only after ஆமாம் (yes).
- **Exam mode:** timer with compensatory time, a 5-minute warning, and auto-submit when time is up. **Practice mode** has no timer.
- **Resume:** if the tab is closed or reloaded, the session continues where it stopped, because answers are saved after every change.

**Trust layer (why a school can accept it)**
- **Never adds content:** a mechanical check (`trace_check`) confirms every word in the answer appears, in order, in the student's own transcript. Cleanup that would add a word is rejected.
- **Audit log:** every dictation, replace, insert, delete and undo is logged. On every save, the server replays the log and checks that it reproduces the answers exactly (`verify_session`).
- **Recordings (Wispr mode):** every utterance is stored. The answer sheet has ▶ next to each sentence to play the student's own voice behind it.

**Teacher / invigilator (`/teacher`)**
- Start an exam on the device: choose the paper, exam or practice mode, extra time, and the student's name.
- **Build a paper by dictation:** one question per line, `question | marks | key terms`, dictated with Wispr Flow. Key terms also guide speech recognition.
- See all answer sheets with their integrity status, and download the answer sheet and audit log.

## How it is built
- `app/scribe_core.py`: cleanup, trace guard, sentence split, command and intent parsing, audit replay and integrity check (pure Python, fully tested).
- `app/engines.py`: Wispr Flow REST speech-to-text (`language: ["ta"]`, question key terms as a dictionary, the answer so far as context), plus the optional Claude command parser using structured output.
- `app/main.py`: FastAPI API, sessions, answer sheet, teacher endpoints.
- `static/`: the voice state machine (`app.js`), 16 kHz WAV encoder (`recorder.js`), Tamil voice and browser speech fallback (`voice.js`), and every spoken line in one file (`prompts_ta.js`).

## Honest current state
- **Not approved by any exam board.** Boards decide which devices are allowed. Today this is a working tool for practice and school-level tests, built so a board could audit it.
- **Tamil speech recognition is not perfect.** One independent study reports about 30% word error for leading Tamil engines, so the app reads back every answer and makes correction easy. Our own measured error rate on test recordings will be published here once recorded.
- **Not yet tested with a blind student.** The demo was run by a sighted builder with eyes closed.
- **Prompts may not sound natural.** The Tamil prompts were written by the team and need review by more native speakers and teachers.

## Next
- Offline mode with open-source AI4Bharat IndicConformer, for exam halls with no internet.
- More Indian languages.
- A locked kiosk mode for exam centres.
- A pilot with a Tamil Nadu school for the visually impaired.

## Built with Wispr Flow
- **In the product:** speech recognition runs on the Wispr Flow Voice Interface API.
- **On the teacher side:** teachers dictate question papers with the Wispr Flow app.
- **While building:** requirements, prompts to the AI coding tool, this README and the pitch deck were dictated with Wispr Flow.
