# எழுத்து · Ezhuthu

**Blind students write their exams by voice, in Tamil or English, without a scribe.**

**Languages today: Tamil and English.** The goal is every regional language in India; the app is built so a language is added as a set of prompts, command words and a voice (see "Adding a language" below).

The app reads each question aloud in the exam's language. The student holds one key, speaks the answer, and hears back exactly what was written. They fix it by voice ("change the second sentence", "delete the last sentence") and confirm every change with yes or no. When they finish, the app produces a written answer sheet with an audit trail. The server records every utterance as it arrives and logs every change. A teacher can check that the sheet matches what was spoken during the session, and can replay the microphone audio behind each sentence.

Built for the Scaler × Wispr Flow "India Runs on Voice" hackathon, theme **Inclusive education**.

## Why
In India, a blind student writes exams through a human scribe, who reads the questions and writes down what the student says. The student cannot write, check or correct an answer on their own, and cannot even practise without someone free to help. Tamil Nadu's exam directorate planned in Feb 2026 to use college students and volunteers as scribes for board exams, and that drew objections that untrained scribes cause transcription errors ([DT Next](https://www.dtnext.in/news/tamilnadu/tamil-nadu-drop-circular-on-using-untrained-students-as-scribes-cpm)). Ezhuthu lets the student write alone, and gives the school evidence that the answers are the student's own.

## Run it (one command)
```bash
docker compose up --build
```
Open <http://localhost:3000> in **Chrome** and allow the microphone. No keys are needed.

### Voice input: the Wispr Flow app
The student's voice reaches the app through the **[Wispr Flow](https://wisprflow.ai) app**:
1. The exam screen keeps one text box focused.
2. The student holds the Wispr Flow key (fn on Mac) and speaks Tamil or English. Wispr Flow types the words into that box.
3. When the text settles, Ezhuthu takes it as one utterance.
4. When the app has finished speaking, one short beep tells the student it's their turn. Speaking after the tone keeps the app's own voice out of the answer; if the student starts early anyway, the app's words are removed (see below).

At the same time, the app records the microphone and keeps the audio behind every utterance, so a teacher can replay it.

For an exam, set Wispr Flow to the exam's language (**Tamil** or **English**), turn **auto-detect off**, and turn **styles / auto-edits off**. This keeps Wispr's text as close to the spoken words as possible.

**Without Wispr Flow:** on the teacher page choose **Chrome speech**. The student then holds space, and Chrome's built-in Tamil or English recogniser is used. In Wispr mode, holding **Esc** (or the on-screen button) gives the same fallback.

**Starting with no screen:** the student does not need to find anything on screen. Any key press starts the app, and so does simply saying "தொடங்கு" (or "start" in an English exam) through Wispr Flow.

| Variable | Needed? | What it does |
|---|---|---|
| `WISPR_API_KEY` | optional | Only if your organisation has Wispr's (invite-only) Voice Interface API: hold-to-talk then transcribes through the API instead of Chrome. |
| `GROQ_API_KEY` | optional | Lets a fast model (default `qwen/qwen3.8-27b` on Groq) understand any short phrase, however it is worded: "இன்னொரு கேள்விக்கு போகலாமா" → next question, "என்ன கேட்டாங்கன்னு மறுபடியும் சொல்லுங்க" → repeat. Reading, moving and pacing commands run directly when it is confident; edit, undo and submit are always confirmed. Phrases up to 8 words are checked; longer ones only when they speak to the app ("can you…", "my answer", "question"), up to 20 words. A command is run straight away only if the phrase has no answer content ("Go to the next stage" is asked about, not obeyed). It never writes answer text. Without it (or when it is rate-limited): built-in rules for the common phrasings ("what was the question", "next one", "how many minutes left", "என்ன கேட்டாங்க"), and small talk ("hello", "okay", "வணக்கம்") is never written without asking, on any type of question. |
| `ANTHROPIC_API_KEY` | optional | Understands unusual spoken edit commands when the built-in rule parser cannot. It never writes answer text. |
| `CLAUDE_MODEL` | optional | Model for the above (default `claude-opus-5-5`). |
| `WISPR_BODY_STYLE`, `WISPR_API_URL` | optional | Advanced overrides for the Wispr request. |
| `TEACHER_PIN` | optional | Protects the teacher page, exam setup and answer sheets. Without it (demo mode) the teacher side is open. Students always need their own session key. |

**Tamil voice:** Chrome on macOS cannot speak Tamil script with the system voice (it stays silent or says only "comma"), so the app makes the Tamil audio **on the server** and plays it as a sound file: with macOS `say` and the Tamil voice Vani when the server runs on a Mac, and with the free, offline **espeak-ng** Tamil voice inside Docker. Only if neither is available does it fall back to the browser's voice (and then to English prompts with a notice). English exams use an Indian English voice (Rishi, Veena or Aman on a Mac; espeak-ng English in Docker).

### A real question paper, answered in handwriting
The bundled paper is laid out like a Class 10 board paper, in Tamil or English: **Section A** fill in the blanks, **Section B** choose the correct answer, **Section C** 2-mark answers, **Section D** 5-mark answers (10 questions, 20 marks). The app reads each section heading as the student reaches it, then the question and its options.
- **Fill in the blank:** the student says the word ("chloroplast", "பசுங்கணிகம்"); it is written into the blank.
- **Choose the answer:** the student says the letter ("B", "option B", "ஆ", "பி"), the position ("the second one", "இரண்டாவது") or the option itself ("acid", "காரம்"), and can correct it ("no, I mean option A"). Anything else is asked again, never written. A new choice or blank answer replaces the old one.
- **Short and long answers:** sentences, with read-back and editing as before.

The student's screen and the teacher's answer paper show the paper with the answers **in handwriting**: words inside the blanks, the chosen option circled, sentences on ruled lines. Each answer line has its microphone recording beside it, and the audit check sits at the top. Teachers open submitted papers from the teacher page and can **print or save them as PDF**. Building new papers by dictation is **in development** (switched off unless `PAPER_BUILDER=1`).

### Exam language: Tamil or English
On the teacher page, pick **Exam language**. In an English exam every prompt, question, read-back and confirmation is in English, and English commands work the same way: "next question", "repeat the question", "read my answer", "how much time is left", "go to question three", "delete the last sentence", "change sentence two", "I am done". Replies like "yes", "sure", "go ahead", "no", "don't delete it", "not yet" are understood, and submitting still needs a plain yes. With a Groq key, any other wording ("can we move on to the next one") is understood too. The bundled paper has both Tamil and English text.

### Adding a language
A language needs: the spoken lines (`static/prompts_ta.js` holds Tamil and English side by side), command and yes/no words (`app/scribe_core.py`), a voice (`app/tts.py`), and question text in the paper (`text_<lang>`). Hindi, Telugu, Kannada, Malayalam and others are next.

Run tests (no keys, no network):
```bash
pip install -r requirements-dev.txt && python -m pytest
```

## What it does (all of this runs today)
**Student (voice only, one key)**
- **Hold the Wispr Flow key and speak** (fn on Mac, Ctrl + Windows key on Windows; the welcome names it). A double beep confirms each utterance was received, and a short beep after the app finishes says "your turn". In Chrome speech mode, hold space instead: one beep at the start, two at the end.
- The app reads the paper aloud: each question and its marks. "நேரம்" (time) tells the time left.
- **Answering:** anything that is not purely command words is answer text. A command must consist only of command words, and in answer mode a number only goes with "question N" or "spell N". Everyday words that are also commands (நிலை, படி, நேரம், உதவி) count as commands only when said on their own or with words like "என் பதிலை". So "நிலைமம் என்பது" (inertia is…), "முதல் நிலை" (first state), "தவறு இல்லை" or a one-word answer like "சரி" is saved as answer text. Short phrases made only of command-like words ("அடுத்த நிலை", "கடைசி படி") get "did you mean…?", and "no" writes them. It is cleaned only by removing fillers (உம், அது வந்து) and adding punctuation, then read back numbered ("வாக்கியம் 3: …").
- **Commands** (said on their own):
  - தொடங்கு start
  - மறுபடி repeat
  - படி read my answer
  - நிலை where am I (question, answers so far, time left)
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
  - பழையபடி (undo the last change)
  - இல்லை (leave edit mode)

  Edit commands that name a sentence can also be said straight away, without திருத்தம் first: "கடைசி வாக்கியத்தை நீக்கு", "அதை மாத்து". "இல்லை இல்லை, தவறு" offers to undo the last change.

  Ordinals can be formal or spoken (இரண்டாவது / ரெண்டாவது, மூன்றாவது / மூணாவது). "This" means the sentence the student last heard or changed. Every change is read out and applied only after ஆமாம் (yes); இல்லை or ரத்து cancels it.
- **Exam mode:** timer with compensatory time, a 5-minute warning, and auto-submit when time is up. The clock runs on the server, so it cannot be changed from the browser. **Practice mode** has no timer.
- **Speaks the way students talk:** formal and spoken forms (ஆமாம் / ஆம் / ஆமாங்க / சரிங்க / ஓகே, இல்லை / வேணாம், மறுபடியும் சொல்லு, நேரம் எவ்வளவு, நெக்ஸ்ட் கொஸ்டின்) all work. Formulas keep their symbols ("V = IR"), and decimals and abbreviations (9.8, எ.கா.) stay inside the sentence.
- **One clear "your turn" tone:** a short beep plays once, only after the app has finished everything it has to say for that step. The "still working" tick is a different, shorter sound and plays only while a request is waiting and the app is silent. The app's lines are queued so they never cut each other off.
- **Talking over the app is handled:** if the student holds the Wispr key while the app is still talking, Wispr types the end of what the app said, then the student's words. A leading run of 4 or more words that exactly matches the end of what the app just said is removed and read out, so the student can repeat it if it was their own. A student restating the question is not affected, because that is not the end of the app's speech.
- **Rewrite a whole answer:** "I want to change my answer", "clear my answer", "பதிலை மாத்தணும்", "முழு பதிலையும் நீக்குங்க" deletes the whole answer to the current question after a yes (it says how many sentences), so the student can say it again. "Undo" brings it back, and the audit log records it.
- **Requests to the app are never written in:** longer sentences addressed to the app ("Can you summarize my entire answer so far?") are understood as commands (read my answer); remarks like "I will repeat the answer again" are never written silently.
- **Small talk is never written silently:** with a Groq key, greetings and remarks ("வணக்கம்", "ஆமாம் சரி", "தொடங்கு" mid-exam) are read back with "shall I write it into your answer?" and written only on yes. Mis-heard commands are judged by how they sound ("முதற்கல்வியைப் படிங்க" = read question 1).
- **Natural yes/no replies, read the Tamil way:** the opening words decide. Tamil puts negation last, so any negative form there means no: "இல்ல வேண்டாம்", "இல்லீங்க", "நீக்காதீங்க" (don't delete), "நீக்க வேண்டாம்", "சரியில்லை", "நான் இன்னும் முடிக்கல" (I haven't finished). Yes needs a yes word ("ஆமா நீக்குங்க", "ஆமா சரியா இருக்கு", "சரி பண்ணுங்க") or the action's own verb ("நீக்குங்க", "நீக்கி விடுங்க"). "விடுங்க" after a verb means "go ahead"; on its own ("அப்படியே விடுங்க") it means "leave it". **Submitting the exam needs an explicit yes word** ("ஆமா", "ஆமா சமர்ப்பிக்கலாம்"); "சமர்ப்பி" alone, "சரி ஒரு நிமிஷம்", or a yes followed by anything other than the submit verb asks again. A short reply with a negative anywhere ("ஆமா ஆனா நீக்க வேண்டாம்") is no. A real answer sentence said after the yes/no ("இல்லை, இதயம் இடது பக்கம் அமைந்துள்ளது") is still written; remarks about the exam ("இல்லை இன்னும் எழுதணும்", "அப்படியே இருக்கட்டும்") are never written into the answer.
- **Never loses a sentence, never adds junk:** if the student keeps dictating a real answer sentence (or gives a clear command) while a yes/no question is waiting, the change is skipped, they are told so, and the sentence is written. Anything else that is not a clear yes or no is read back and the question is asked again.
- **Unsure? It asks:** a short phrase that contains a command word but is not a clear command ("நேரம் பார்க்கணும்") is not guessed. The app asks "did you mean the time?": yes runs the command, no writes it into the answer.
- **Never silent:** a request that stalls for 15 s is reported as a connection problem. If the page cannot start at all, the first key press or word gets a spoken "call your teacher". A yes/no question that was waiting when the page reloaded is asked again.
- **Nothing is lost:** a missed yes/no question is repeated. Answers are copied to the browser's storage before every save and restored if the tab reloads. If time runs out, an exam is submitted as it stands. If the tab was closed, this happens the next time the teacher opens the session list or the answer sheet (the exam must have been saved at least once).
- **Screen readers:** focus is never trapped. If the student Tabs away, the next words Wispr types are still sent to the exam box.
- **Fast replies:** about 1 second from releasing the Wispr key to hearing the app. Speech is made in short pieces, played as soon as each is ready; every question and common prompt is made in the background when the page opens and kept on disk, so moving between questions starts instantly.
- **Brief or full read-back:** by default every sentence is read back in full (the safest check of what Wispr heard). "சுருக்கமா" (briefly) switches to short confirmations ("வாக்கியம் 2 சேர்ந்தது"); "முழுசா" (fully) switches back; "படி" always reads the whole answer. A teacher can set the default on the setup page.
- **Resume:** if the tab is closed or reloaded, the session continues where it stopped, because answers are saved after every change.

**Audit trail (what a school can check)**
- **Cleanup never adds words:** a mechanical check (`trace_check`) confirms every word in the cleaned text appears, in order, in what the voice input delivered. Cleanup that would add a word is rejected.
- **The server keeps its own record:** every utterance is cleaned and recorded by the server (`utterances.jsonl`, with server time and the recording behind it). The browser's audit log can only refer to those records by id. On every save, the server replays the log from its own records and checks that it reproduces the answers exactly (`verify_session`). Answers edited outside the voice flow, or words the server never received, fail the check, and the sheet says so.
- **Session key and teacher PIN:** each session has a secret key held by the student's tab. Without it, nobody can add words or change answers. **Set `TEACHER_PIN` for real use:** then answer sheets and the session list need the student's key or the PIN. Without a PIN (the demo default of `docker compose up`) the teacher page, the session list and every answer sheet are open to anyone who can reach the server, so use a PIN on any shared network.
- **Recordings must be real:** a recording is linked to words only if the server already holds it and it backs no other utterance. Sentences with no recording are marked "no recording" on the sheet, and the sheet states how many sentences are backed by audio.
- **Limits:** this shows the sheet matches what the server received through the exam's input box during the session. It cannot by itself prove who was speaking, or that the words were spoken rather than typed into the box: text typed there passes the check too. That is the invigilator's job, helped by the recordings (sentences without one are marked "no recording").
- **Recordings:** in Wispr Flow mode, the microphone audio behind every utterance is stored. The answer sheet has ▶ next to each sentence to play the microphone audio recorded when it was spoken. Recording pauses while the app itself is talking. Chrome speech mode cannot record at the same time, so it has no recordings.

**Teacher / invigilator (`/teacher`)**
- Start an exam on the device: choose the paper, exam or practice mode, voice input (Wispr Flow app or Chrome speech), extra time, and the student's name.
- **Build a paper by dictation:** one question per line, `question | marks | key terms`, dictated with Wispr Flow. Key terms are passed to speech recognition when the optional Wispr Voice API is used.
- See all answer sheets with their audit status, and download the answer sheet and audit log.

## How it is built
- `app/scribe_core.py`: cleanup, trace guard, sentence split, command and intent parsing, audit replay and integrity check (pure Python, fully tested).
- `app/engines.py`: optional Wispr Voice Interface API client (`language: ["ta"]`, question key terms as a dictionary, the answer so far as context), plus the optional Claude command parser using structured output.
- `app/main.py`: FastAPI API, sessions, answer sheet, teacher endpoints.
- `static/`: the voice state machine (`app.js`), 16 kHz WAV encoder (`recorder.js`), Tamil voice and browser speech fallback (`voice.js`), and every spoken line in one file (`prompts_ta.js`).

## Honest current state
- **Not approved by any exam board.** Boards decide which devices are allowed. Today this is a working tool for practice and school-level tests, built so a board could audit it.
- **Tamil speech recognition is not perfect.** One independent study reports about 30% word error for leading Tamil engines, so the app reads back every answer and makes correction easy. Our own measured error rate on test recordings will be published here once recorded.
- **Not yet tested with a blind student.** The demo was run by a sighted builder with eyes closed.
- **Prompts may not sound natural.** The Tamil prompts were written by the team and need review by more native speakers and teachers.

## Next
- Offline mode with open-source AI4Bharat IndicConformer, for exam halls with no internet.
- More Indian languages (Hindi, Telugu, Kannada, Malayalam, Bengali, Marathi…); Tamil and English are done.
- A locked kiosk mode for exam centres.
- A pilot with a Tamil Nadu school for the visually impaired.

## Built with Wispr Flow
- **In the product:** the Wispr Flow app is the student's voice input. The student holds the Wispr key, Wispr types the Tamil or English words, and Ezhuthu turns them into answers, commands and confirmations.
- **On the teacher side:** teachers dictate question papers with the Wispr Flow app.
- **While building:** requirements, prompts to the AI coding tool, this README and the pitch deck were dictated with Wispr Flow.
