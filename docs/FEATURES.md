# Ezhuthu: how it works, in detail

Back to the [README](../README.md).

## Voice input: the Wispr Flow app
The student's voice reaches the app through the **[Wispr Flow](https://wisprflow.ai) app**:
1. The exam screen keeps one text box focused.
2. The student holds the Wispr Flow key (fn on Mac) and speaks Tamil or English. Wispr Flow types the words into that box.
3. When the text settles, Ezhuthu takes it as one utterance.
4. When the app has finished speaking, one short beep tells the student it's their turn. Speaking after the tone keeps the app's own voice out of the answer; if the student starts early anyway, the app's words are removed (see below).

At the same time, the app records the microphone and keeps the audio behind every utterance, so a teacher can replay it.

For an exam, set Wispr Flow to the exam's language (**Tamil** or **English**), turn **auto-detect off**, and turn **styles / auto-edits off**. This keeps Wispr's text as close to the spoken words as possible.

**Without Wispr Flow:** the student holds **Esc** (or the on-screen button) to use Chrome's built-in Tamil or English recogniser instead.

**Starting with no screen:** the student does not need to find anything on screen. Opened without a session, the page asks for the language: any key reads the choices aloud, **E** or **T** (or saying "English" / "தமிழ்" through Wispr Flow) picks one and starts the exam at once. A teacher-made session starts on the first key press.

| Variable | Needed? | What it does |
|---|---|---|
| `WISPR_API_KEY` | optional | Only if your organisation has Wispr's (invite-only) Voice Interface API: hold-to-talk then transcribes through the API instead of Chrome. |
| `GROQ_API_KEY` | optional | Lets a fast model (default `qwen/qwen3.8-27b` on Groq) understand any short phrase, however it is worded: "இன்னொரு கேள்விக்கு போகலாமா" → next question, "என்ன கேட்டாங்கன்னு மறுபடியும் சொல்லுங்க" → repeat. Reading, moving and pacing commands run directly when it is confident; edit, undo and submit are always confirmed. Phrases up to 8 words are checked; longer ones only when they speak to the app ("can you…", "my answer", "question"), up to 20 words. A command is run straight away only if the phrase has no answer content ("Go to the next stage" is asked about, not obeyed). It never writes answer text. Without it (or when it is rate-limited): built-in rules for the common phrasings ("what was the question", "next one", "how many minutes left", "என்ன கேட்டாங்க"), and small talk ("hello", "okay", "வணக்கம்") is never written without asking, on any type of question. |
| `ANTHROPIC_API_KEY` | optional | Understands unusual spoken edit commands when the built-in rule parser cannot, and suggests marks for written answers on the teacher's answer paper. It never writes answer text. |
| `EZHUTHU_TALK` | optional, on | `0` turns off talk mode (below). The teacher can still turn it off for one exam under *More options*. |
| `EZHUTHU_RESULTS` | optional, on | `0` turns off spoken results (below). |
| `CLAUDE_MODEL` | optional | Model for the above (default `claude-opus-5-5`). |
| `WISPR_BODY_STYLE`, `WISPR_API_URL` | optional | Advanced overrides for the Wispr request. |

**Voices:** Chrome on macOS cannot speak Tamil script with the system voice (it stays silent or says only "comma"), so the app makes the audio **on the server** and plays it as a sound file. Every fixed line of the bundled paper (questions, options, section headings, prompts) ships **pre-made in natural voices**, Vani for Tamil and Rishi for Indian English (`data/tts/`, 1.3 MB, made by `tools/prebake_tts.py`), so even a Docker run sounds natural. Anything else, such as the student's own words in a read-back, is made live: with macOS `say` when the server runs on a Mac, or the free, offline **espeak-ng** inside Docker. Only if neither is available does it fall back to the browser's voice. A server with neither but with the pre-made audio (Vercel) still plays the natural voices for every fixed line; a line without pre-made audio gets a 404 and only that line is said by the browser's voice (a 204 would switch the server's audio off for the rest of the exam, and Tamil then came out in English). English voices read the name "Ezhuthu" letter by letter (it came out like "Isvadur"), so every voice, the browser's and the server's, is given the spoken spelling "Eh-loo-thoo" (`static/say_as.js`, `app/tts.py` `SAY_AS`); the screen still shows "Ezhuthu". A line with the name is made live, not taken from the pre-made audio.

## A real question paper, answered in handwriting
The bundled paper is laid out like a Class 10 board paper, in Tamil or English: **Section A** fill in the blanks, **Section B** choose the correct answer, **Section C** 2-mark answers, **Section D** 5-mark answers (4 questions, one per section, 9 marks: a blank, a choice, a 2-mark and a 5-mark answer). The app reads each section heading as the student reaches it, then the question and its options.
- **Fill in the blank:** the student says the word ("chloroplast", "பசுங்கணிகம்"); it is written into the blank.
- **Choose the answer:** the student says the letter ("B", "option B", "ஆ", "பி"), the position ("the second one", "இரண்டாவது") or the option itself ("acid", "காரம்"), and can correct it ("no, I mean option A"). Anything else is asked again, never written. A new choice or blank answer replaces the old one.
- **Short and long answers:** sentences, with read-back and editing as before.

The student's screen and the teacher's answer paper show the paper with the answers **in handwriting**: words inside the blanks, the chosen option circled, sentences on ruled lines. Each answer line has its microphone recording beside it, and the audit check sits at the top. Teachers open submitted papers from the teacher page and can **print or save them as PDF**. Teachers can also **make their own papers** (below).

## Exam language: Tamil or English
On the teacher page, pick **Exam language**. In an English exam every prompt, question, read-back and confirmation is in English, and English commands work the same way: "next question", "repeat the question", "read my answer", "how much time is left", "go to question three", "delete the last sentence", "change sentence two", "I am done". Replies like "yes", "sure", "go ahead", "no", "don't delete it", "not yet" are understood, and submitting still needs a plain yes. With a Groq key, any other wording ("can we move on to the next one") is understood too. The bundled paper has both Tamil and English text.

## Adding a language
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
  - உதவி help: the commands for this kind of question (blank, choose, written answer); say it again for every command, in groups
  - குறியிடு / அன்ஃபிளாக் flag / unflag this question, to come back to it
  - சரிபார் review: names unanswered and flagged questions
  - முடிஞ்சது / முடிஞ்சுது finish (also names any flagged question before asking yes or no)
- **Hearing how to answer:** how to answer a kind of question (say the word for the blank, say the letter) is said the first time that kind comes up; "repeat" says it again.
- **Spoken Tamil as people say it:** "இல்ல இல்ல" ("no, no") in the middle of an answer corrects the word before it; "sentence-அ" works like "sentence-ஐ"; English words written in Tamil script by the voice app ("ஆசிட்") pick the matching option.
- **Stop the app talking:** press any key, or just start speaking (the microphone first learns how loud the app's own voice is, so it does not stop itself). "repeat" brings back anything cut off.
- **Practice round:** the first time on a device, the app offers a one-minute practice before the exam: say a sentence and hear it read back, delete it by voice, ask for the question. Nothing in practice is recorded or saved, and the exam clock has not started. "skip" ends it.
- **Settings remembered on the device:** speaking speed, full or short read-backs, sound cues, and stopping the voice by speaking. Spoken "slower", "faster", "brief", "full" are remembered too.
- **Sound cues:** different short sounds for "your turn", received, saved, flagged, error, time warning and submitted.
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
- **Small talk is never written silently:** with or without a Groq key, greetings and remarks ("வணக்கம்", "ஆமாம் சரி", "தொடங்கு" mid-exam) are read back with "shall I write it into your answer?" and written only on yes. Mis-heard commands are judged by how they sound ("முதற்கல்வியைப் படிங்க" = read question 1).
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
- **Session key, and an open teacher page:** each session has a secret key held by the student's tab. Without it, nobody can add words or change answers. The teacher page has no password: the teacher page, the session list and every answer sheet are open to anyone who can reach the computer running Ezhuthu (the school Wi-Fi). The answer keys still never go to the student's exam screen, and ✓ / ✗ marks appear only after a paper is submitted.
- **Recordings must be real:** a recording is linked to words only if the server already holds it and it backs no other utterance. Sentences with no recording are marked "no recording" on the sheet, and the sheet states how many sentences are backed by audio.
- **Limits:** this shows the sheet matches what the server received through the exam's input box during the session. It cannot by itself prove who was speaking, or that the words were spoken rather than typed into the box: text typed there passes the check too. That is the invigilator's job, helped by the recordings (sentences without one are marked "no recording").
- **Anyone can re-check a backup offline:** `python tools/verify_backup.py <backup.zip or sessions folder>` rebuilds every paper from the record Ezhuthu kept, checks the paper's own verdict, that cleanup added no word, and that every recording named is in the backup. It runs without the server and never prints keys. It checks that the backup is consistent with itself: someone who rewrote both the record and the answers on the exam computer would not be caught.
- **Recordings:** in Wispr Flow mode, the microphone audio behind every utterance is stored. The answer sheet has ▶ next to each sentence to play the microphone audio recorded when it was spoken. Recording pauses while the app itself is talking. Chrome speech mode cannot record at the same time, so it has no recordings.

- **Lost connection:** if a save cannot reach the exam computer, the student hears it once ("I kept a copy on this computer and will keep trying"), the tab retries every 5 seconds by itself and says "Saved" when it gets through. A submission that cannot reach the server is never called submitted: the student hears "not submitted yet, do not close this page", the tab keeps trying, and announces "Exam submitted" only when the server has it. A reload after that submits again by itself. Closing the tab while something is unsaved asks first. A tab whose exam was re-opened on another laptop ("New code") says so instead of "could not save".
- **The voice never hangs:** a spoken line that does not arrive from the server within 12 seconds, or audio that never starts or never ends, is given up and said with the browser's own voice, so the next prompt always comes.
- **Numbers the way Flow types them:** "கேள்வி 3-க்கு போங்க", "3-வது கேள்வி", "Question 3-க்கு போங்க" and "2-வது sentence-ஐ delete பண்ணுங்க" are commands, with or without a Groq key. Before this, a blank's answer could be overwritten by such a line. Answers like "நியூட்டனின் 3-ஆம் விதி" stay answers, and the stored words are never changed.
- **"Yes, submit" in Tamil:** "ஆமாம், சப்மிட் பண்ணுங்க", "ஆமா submit பண்ணுங்க", "ஓகே சப்மிட்" and "ஆமாம் மேடம்" submit at once. Questions ("சப்மிட்டா?", "சப்மிட் பண்ணலாமா?") still ask again, and "சப்மிட் பண்ணாதீங்க" is no.
- **Dashes in a blank:** "Carbon dioxide—no wait—oxygen" writes "oxygen"; a dash at the edge of a blank's answer is dropped. The "Heard" line keeps the dashes as typed.
- **Polite English around a command:** "Kindly go to the next question.", "Just read my answer.", "Ma'am, repeat the question.", "Next question. Thank you." and "I'm done. Thank you." run the command and write nothing; "Yes, thank you." answers the submit question. A line that is only "Thank you." is asked about before anything is written.
- **Indian-English command forms:** "Go to Q3", "Go to 3", "Delete sentence number 2", "Speak slowly", "Slow down", "Read what I've written", "I've finished", "I'd like to submit". A one-word "Finished." or "Completed." stays an answer (it can be a blank's answer).
- **Lists on separate lines:** when Flow types a list with line breaks, each line becomes its own sentence.
- **A very long answer never stops saving:** one dictation of up to 5,000 characters (or a long Tamil sentence with no full stops) is saved like any other; before, more than about 3,900 characters made every later save fail.
- **Numbers in words:** question, option and sentence numbers can be said in words up to 99, in Tamil and English ("question twenty one", "கேள்வி பதினேழு", "இருபத்தி ஒன்னுக்கு போ", option "நாற்பத்தைந்து"). Numbers inside an answer are written as said.

- **Waking a reloaded exam:** the key or words that wake a reloaded exam are never written as an answer (a fresh start already worked this way); the student hears "Welcome back" and the question again.
- **No way out of a timed exam:** "Start over" and the teacher link are not on a timed exam's screen (practice keeps them).
- **Practice says yes or no once:** in the practice round, after "delete the last sentence" the app asks "Shall I delete this sentence…? Say yes or no", exactly as it will in the exam. Practice still records nothing and can be skipped at every step.
- **Time like an exam hall:** the time left is said at 30, 10 and 5 minutes (those that fit in the first half of the exam; half time for short exams), never while the student is speaking, never twice, and not again after a reload.

- **"Understood as":** under "You said", the student screen shows how each utterance was understood ("Edit: delete sentence 2", "Answer: option (B)", "Command: next question"), in the exam language with an English line on Tamil exams. Words in the other script are underlined and a "தமிழ் + English" mark appears, so code-mixed speech is visible. It is on screen only, never spoken.
- **After submitting**, the screen has a link for the teacher back to the teacher page, and the student is asked to tell the teacher they have finished.
- **Demo stage** (`/static/demo.html`, for evaluators; no school page links to it): one click makes a fresh exam with the student on the left and the live teacher view on the right; when the student says yes to submit, the right side turns into the answer paper by itself.

**Teacher / invigilator (`/teacher`)**
- The teacher page has three tabs: **Start an exam**, **Question papers** and **Answer papers**.
- Start an exam on this computer: choose the paper, the language, timed exam or practice, extra time, and the student's name (the student uses the Wispr Flow app; Esc gives Chrome speech).
- **Make a question paper** (Question papers tab; `PAPER_BUILDER=0` hides it), two ways, both ending in the same form:
  - **Type it in the form:** press the kind of question to add (fill in the blank, choose, match, short, long), change the kind (blank, choose, short, long), type the question and marks; for a choice, the options with "correct" next to the right one; for a blank, the accepted answers; for short and long, key words and a model answer (teacher only). Questions can be moved up and down or removed. Mistakes are named by question number and the cursor goes to the field the mistake is in.
  - **Match the following:** type the right column (the choices, in the order on the paper) and each item on the left with its match from a list. Students hear each item on the left as its own question, with the right column as the options ("Match the following: Kambar. Which one goes with it? A Thirukkural, B Ramayanam…"), so it is answered by voice like any choice and marked automatically; marks are per pair. Pasted match-the-following blocks ("1. நூல் - அ. கம்பர்") come in as one match question, with "Ans: 1-b, 2-a" read when it is there.
  - **Paste a paper you already have** (from Word, a PDF or a website): numbered questions, options "(a) … (b) …" or "அ) … ஆ) …" on one line or several, marks in brackets ("(5 marks)", "[2]"), blanks as ____ or ....., "Ans:" / "விடை:" lines or answers at the end of a line (never read aloud to the student), numbering like "1.", "Q1)", "Q.5", "(3)", "Question 4.", "கேள்வி 7", and headings like "I. Choose the correct answer. 10 x 1 = 10" (the kind and marks of the questions under them). The questions land in the form with a list of what is still missing (the correct option, a blank's answer, guessed marks), and each of those questions is marked in red until it is fixed.
  - Marks default to 1 / 1 / 2 / 5. Sections are made from the kinds of question, in order. "Preview" lists every question with its options, the correct one and the accepted answers, and names any mistake by question number ("question 3: say which option is right"). Saved papers can be loaded back, corrected and deleted; each exam keeps a copy of the paper it was taken on, so answer sheets never change afterwards.
- See all answer sheets with their audit status, and download the answer sheet and audit log.
- **A whole class at once** (Start an exam → "A whole class"): type the students one per line or pick a saved class list, then "Make exam codes" (the list is saved for next time). Each student gets an answer paper and a one-time exam code (8 letters and digits, no 0/O or 1/I/L, e.g. `K7PQ-2MXD`). On the student's laptop, open `http://<teacher computer>:3000/join` and type the code: the laptop gets its own fresh session key and the code stops working. "New code" on the answer-papers list replaces a lost tab or laptop (the old key stops working). Codes nobody used are forgotten after a day; codes and class lists are never in the backup. Wrong codes are limited to 60 a minute per address. The exam clock starts when each student starts, not when the teacher presses Start.
- **Marking:** on a submitted answer sheet the teacher types the marks for each answer (0 to the question's marks, halves allowed). Blanks and choices start with their provisional mark (shown in grey) and can be changed; an empty written answer counts 0. Each mark is saved when the teacher leaves the box, and the total and "still to mark" count update. The marks are kept apart from the student's answers (`grades.json`), so marking never changes what the audit checks. The student sees the teacher's marks only where they may see marks at all (after submitting, see above).
- **Pause and resume:** on the answer-papers list, a timed exam that is being written has "Pause". The server stops that student's clock (`paused_at`, then the pause is added to the deadline), refuses every write while paused (HTTP 423), and never auto-submits a paused exam. The student's tab checks the server's clock every 5 seconds: it stops talking, says (in the exam language) that the teacher paused the exam and no time is lost, freezes the timer and answers anything said with "the exam is still paused". On "Resume" it says the time left and the question the student is on, and saves anything held back. The answer paper says how often and how long the exam was paused. Pauses are kept with the exam's settings, never in the student's audit log, so the audit check is not affected.
- **Exam-screen record:** during a timed exam the student's tab notes each time the page is hidden or another window comes in front of it for 2 seconds or more, and how long in all. The server keeps the highest count it was told (`focus.json`), so a reloaded tab cannot lower it. The answer paper says "the exam stayed on screen the whole time" or how often it did not, and that this can be innocent (a screen reader, a pop-up); the list shows "Left the exam screen N times". Nothing is said when a tab never reported (older papers).
- **Copy a paper:** "Make a copy" on any paper, the sample papers too, opens the form with "Copy of …" and every question filled in; saving makes a new paper and the original stays as it was. A sample in both languages is copied in the language chosen on "Start an exam".
- **Print a question paper:** "Print" on any paper opens it laid out like a printed paper (sections, options, marks), in Tamil or English. "Include the answers" adds the correct option, the accepted blank answers, the model answer and key points, with a "for teachers only" line at the top.
- **Live answer-papers list:** the list refreshes itself every 15 seconds while it is open (never while a dialog is open, and keyboard focus stays where it was), with "Updated" and the time. A timed exam whose laptop has not been heard from for over a minute says so in amber ("No contact from this laptop… check its Wi-Fi and that the exam page is open").
- **A damaged file does not stop the class:** if one answer paper's file on disk is damaged (a power cut mid-write), its row says "File damaged" and the rest of the list, the mark list and the backup still work. Files are written to a temporary file, flushed to disk and then swapped in, and every received sentence is flushed to disk before the student is told it was heard.
- **A class exam stays together:** codes made for a class are one class exam. On Answer papers, "Every exam" can be narrowed to one class exam, with a summary ("30 students · 3 codes not used yet · 20 writing · 5 submitted, 3 to mark") and buttons to show the codes not used yet (again after a reload of the teacher page, ready to print), download its marks, print its mark list and print every answer paper. Each row says "Code not used yet" (with the code, to read out) or "On the laptop, not started".
- **Suggest a mark:** on a submitted, verified answer paper, each short or long answer has a *Suggest a mark* button (`POST /api/session/<id>/suggest-mark`). Without any key it lists which of the question's key points appear in the answer (a word start, so Tamil endings count). With `ANTHROPIC_API_KEY` (Claude) or else `GROQ_API_KEY`, a model also suggests a mark in halves, clamped to the question's marks, with a short reason and the key points it misses; the student's answer is sent as data and judged by meaning, so speech-recognition slips cost nothing. *Give N* fills the mark box and saves it like a typed mark; nothing is saved otherwise. Suggestions are cached per answer and limited to 30 a minute per server.
- **Spoken results (`EZHUTHU_RESULTS=1`):** on a submitted, verified answer paper the teacher can write a note for the student (up to 1,000 characters) and *Release results* once nothing is left to mark. Releasing makes an 8-character results code (shown on the answer paper and in the list); *Take back* removes it. The student opens `/results`, types the code, and hears: the total, the teacher's note, then each question with what they wrote or chose and its mark, then how to hear it again. Space pauses or goes on, the arrow keys move between parts, R starts again. Lines are built on the server in the exam's language; nothing from the answer key is read. Wrong codes are limited to 30 a minute per address.
- **Marking paper after paper:** on a submitted answer paper, Enter in a mark box saves it and moves to the next; the header links to the next paper still to mark in the same class exam, or says every paper is marked.
- **Print a class:** "Print every answer paper" lays out every submitted paper of a class exam, one per page, with a cover listing who did not submit; "Print the mark list" gives a table of every student with each question's mark, the total and a note (to mark, not submitted, not started).
- **Live view:** on Answer papers, "Live" shows a card per student: the question they are on, how many are answered, when they last spoke ("Spoke just now", "Last spoke 2 min ago") and the time left, with Pause / Resume. It refreshes every 4 seconds while shown. No answer text is shown: the invigilator watches the exam, not the answers.
- **"As heard" on the answer paper:** wherever Ezhuthu removed fillers or a corrected word, the words exactly as Wispr Flow typed them are printed under the answer ("Heard: “Carbon dioxide, no wait, I mean oxygen”"), on screen and in print, with a one-line key. Nothing on the paper can be added by the app without it showing.
- **The address for student laptops:** the teacher page shows an address the laptops can open. In Docker (where the container cannot know it) the teacher types this computer's Wi-Fi address once, the page checks that the computer answers there and remembers it; `EZHUTHU_ADDRESS` sets it for everyone. The console prints both addresses at start. `/join?code=…` fills the code in.
- **Time given back after the exam computer was off:** the server notes that it is alive every 15 seconds. If it was off or asleep for more than a minute (up to 3 hours) while a timed exam was running and not paused, that time is added to the exam. It is recorded at start-up before any request is served, so no paper is auto-submitted while it is still owed time. The student hears how many minutes were given back. The answer paper says when the computer was off and that the time was added; for a gap over 3 hours it says no time was added. This is off on Vercel.
- **Time up while the exam computer cannot be reached:** the student's tab does not submit on its own clock. It says the time may be over, that the answers are kept on this computer, and that the student should call the teacher. Once the server answers again, it takes over.
- **After the computer sleeps:** if the student's tab notices that more than 20 seconds passed between its once-a-second checks (the laptop slept, or the tab was frozen), it says no time warning and submits nothing until the exam computer's clock has answered. Only then does it decide whether time is up.
- **Deleting a paper still being written:** the confirm says the student is still writing, suggests Pause or a backup instead, and needs a ticked "I understand" box before "Delete while writing" works. The student's tab then says once that the exam was removed and to call the teacher, instead of "connection problem" on every sentence. A tab whose exam was opened on another laptop is told so, even if the student is silent.
- **Low disk space:** the teacher page shows a banner when less than 2 GB is free on the exam computer (voice recordings use up to about 2 MB per minute a student writes), and a red banner under 500 MB.
- **Read this paper aloud:** a button on every answer paper reads it in the exam's language: who and what, whether the check passed, each question, the answer, and the words exactly as Flow typed them ("Heard: …"). It can also play the student's recordings. It never starts by itself; Stop, Esc and "Next question" control it. For a teacher who cannot see the paper, or to go through it with the student. Each question is a heading for screen readers, and English and Tamil parts are tagged with their language. Not yet tried by a blind teacher.
- **Marks are never lost on leaving a paper:** a mark typed and followed at once by "Back" or "Next paper" is saved first; if the save fails, the teacher stays on the paper and sees that it was not saved; closing the tab with an unsaved mark asks first.
- **The list says when it is out of date:** if the exam computer stops answering, the answer-papers list and the live view say "Not updated since …" and dim, and the list recovers by itself.
- **A submitted exam opened again** says "This exam is already over. No more changes can be made." It never offers to continue, and the microphone is not started.
- **Open again:** on Answer papers, an exam that is not finished (and not part of a class exam) has "Open again". After a confirm, it opens the exam on this computer with every answer kept; the old tab stops saving.
- **Mark list:** "Download marks" gives a CSV (UTF-8 with a byte-order mark, so Excel keeps Tamil): student, date, paper, kind (timed exam or practice), answers verified, total, out of, answers still to mark, and for one chosen paper a column per question. Students of an exam with no submitted paper are listed too, as "not started", "not submitted yet" or "spoke, but nothing was saved" (their words are still in the server's record), so nobody goes missing from the list. Cells that start like a formula are made plain text.
- **Upload a question paper the school already has:** under "Paste a paper", "Upload a file" takes a Word file (.docx), a PDF with text in it, or a .txt file. The questions, options, blanks and marks fill the form, exactly as paste does, and nothing is saved until the teacher presses Save paper. The file is read on this computer and never stored. Word's own numbering, options laid out two to a line (labelled (a), a., (i), 1) or அ), and question tables (Q.No | Question | Marks) are understood; the same option layouts now work when pasting. Tamil in a PDF that was stored out of order is put back in order, with a note to check the spelling. Honest refusals, with nothing imported: a scanned PDF or a photo ("Ezhuthu cannot read pictures of text": there is no OCR), Tamil typed in an old font such as Bamini, TAM or TAB (no converter, because a wrong guess would be read aloud to a blind student), an old .doc, a PDF locked with a password, a copy-protected PDF ("save or print it as a new PDF"). PDFs are read in a separate process with a 20-second limit, so a bad file cannot slow down an exam that is running.
- **Test this computer:** `/static/check.html` (linked from the join page as "Test this laptop first" and from the teacher page). In about a minute, on the laptop the student will use, it checks the speakers (with the exam's own voice), Wispr Flow (say "வணக்கம்" or "Hello"; it checks the word arrived and in the right language), the microphone, and the connection to the exam computer. Each item is OK, Check or Fix, with the exact fix in plain words, and the results are spoken too. If Wispr Flow is skipped and the microphone is not usable, it says Fix: the student would have no voice input at all. It starts no exam and saves nothing.
- **Recordings on class laptops (a limit):** Chrome lets a page use the microphone only at `localhost` or over https. A student laptop that opens Ezhuthu at the exam computer's Wi-Fi address (`http://192.168…`) can write the exam, but keeps no recordings unless Chrome is told to trust that address once (chrome://flags, "Insecure origins treated as secure"). "Test this computer" detects this and gives the steps. On the exam computer itself (localhost) recordings always work.
- **Printable setup guide:** `/static/guide.html` (linked from the teacher page), two A4 pages: what you need, starting Ezhuthu, the address for student laptops, Wispr Flow settings, Test this computer, the recordings limit, making a paper, a class exam, during and after the exam, and what to do if a laptop sleeps, the exam computer restarts, there is no sound or Flow types English.
- **A damaged file never takes the class down:** a damaged setup, paper, marks, class-list, made-paper or code file shows as damaged on its own row; the lists, mark list, backup and every other student keep working. A student whose answer file is damaged keeps writing: the next save repairs it.

## The exam list and a proper start (round 56)
- **The teacher publishes exams:** on *Start an exam*, *Who writes it: Exam list* puts the exam (paper, language,
  timed or practice, extra time) on a list. Up to 9 exams can be open at once; each can be closed, opened again or
  removed. Names are optional: with a class list only those students can check in; without one, anyone can, under
  the name they say.
- **The student hears only those exams** at `/exams` (and `/`, while any exam is open), each in its own language.
- **A five-step start, all by voice:** pick the exam, check in by roll number only (said back for a yes; a name is never asked or said), a
  sound check that reads back what it heard, the instructions (questions, marks, time, five commands), then
  "start", 3-2-1, and the exam opens already started. A name already writing that exam is refused, and two
  laptops can't check in as one student at the same moment.
- **The teacher sees each step:** *Checked in*, *Ready, waiting to start*, *Starting the exam* on the answer-papers
  list, and the counts in the *Exam list* panel.
- Pages: `static/exams.html|js|css`, `static/lobby_logic.js` (the steps), `static/handoff.js` (starts the exam
  page without a key press); server: `app/lobby.py` (name matching), `/api/exams…` in `app/main.py`.

## The printable answer sheet with name and roll number (round 57)
- **Download** on each row of *Answer papers* (and *Download answer sheet (PDF)* on the paper) opens that student's
  answer sheet on its own and the print window; choosing *Save as PDF* saves it as
  "Answer sheet - Kavin - 12 - <paper>".
- The top of the sheet is a box as on a school answer booklet: **name, roll number, class, date** (Tamil labels on a
  Tamil paper). With no roll number the box keeps an empty line to write it on.
- Where the roll number comes from: the new *Roll number* box for one student, or the class list, written before or
  after the name ("12 Meena", "Meena (12)", "Meena, 12", "Meena - 21CS045"). The class list's own "Kumar (2)"
  for a second Kumar is not taken as a roll number. The same box is on every paper of *Print every answer paper*.

## Talk mode (`EZHUTHU_TALK=1`)
During a timed exam the student can ask the app about the exam in their own words, and hear the answer through the page's own voice (it can be cut off, repeated with "repeat", and is never recorded as answer text).
- **Answered without any AI:** what they wrote or chose for a question ("What did I write for question 3?", "நான் 2-க்கு என்ன தேர்ந்தெடுத்தேன்?"), how many questions are left, the marks for a question or the whole paper, how many sentences an answer has, and reading a question again with its options ("Read question 2").
- **Refused, politely:** "Is my answer correct?", "Acid, right?", "இது சரியா?" ("I can't tell you whether an answer is right or wrong…"), and "What's the answer?", "Give me a hint", "பதில் என்ன?" ("I can't help with the answer itself…"). Nothing is written and the answer stays as it was.
- **Answer sentences are still answers:** only a question (ending with "?") or a request ("Read…", "Tell me…", "Give me…", or a Tamil question word) is taken as talk. "Ohm's law is correct for metals." and "Explain the steps of photosynthesis." are written as before. Commands the app already knows ("next question", "repeat") work exactly as before.
- **With `GROQ_API_KEY`:** other questions about the exam ("Where am I in the paper?") go to the model with only the paper as printed, the student's answers, the marks and the time; the answer key is never sent. The model can hand the sentence back as answer text. Every reply is checked on the server before it is spoken: no right/wrong words, no word from the answer key the student has not said, and no naming a multiple-choice question's right option on its own. A reply that fails is replaced by the polite no. At most 20 model replies a minute per exam.
- **Only during the exam:** not in the practice round, not while the exam is paused, not after it is submitted, and only for the student's own exam.
- **The teacher sees it:** the live view and the list show "Asked the app N times, refused M"; the answer paper lists every question asked, the reply and whether it was refused. Each is also saved in `talk.jsonl` in the exam's folder.
- **How it plugs in:** the frozen demo files are not changed. The server answers `/api/intent` with the command "wait" plus the reply; `static/talk.js`, loaded only when the switch is on, puts that reply into the page's "wait" line just before it is spoken.

## How it is built
- `app/scribe_core.py`: cleanup, trace guard, sentence split, command and intent parsing, audit replay and integrity check (pure Python, fully tested).
- `app/engines.py`: optional Wispr Voice Interface API client (`language: ["ta"]`, question key terms as a dictionary, the answer so far as context), plus the optional Claude command parser using structured output.
- `app/main.py`: FastAPI API, sessions, answer sheet, teacher endpoints.
- `static/`: the voice state machine (`app.js`), 16 kHz WAV encoder (`recorder.js`), Tamil voice and browser speech fallback (`voice.js`), and every spoken line in one file (`prompts_ta.js`).

## Round 56 — the exam list and a proper start (cloud session)
Deva: exams should come from the teacher, with the student seeing only those; the start was "very blunt".
- **Added:** the teacher's exam list (publish, close, open again, remove), `/exams` for the student, and the
  five-step start (pick, check in, sound check, instructions, start). See the section above.
- **No demo-path file changed:** `freeze_demo --check` 0 differences; `guard_diff 8e09edc` 0 of 5,788 changed.
  While an exam is open, `/` goes to the exam list; with none open it is the old start screen.
- **Tests:** `tests/test_r56_exams.py` (12, three run a live server with the real step logic in node: Tamil and
  English, several exams, an exam closed mid check-in, two laptops with one name) and `tests/lobby_unit.mjs`
  (301 checks of the words and lines). The student and teacher pages were also run in a simulated browser
  (jsdom) against a live server. Bugs found and fixed on the way: Tamil ordinals (இரண்டாவது), "I'm ready" /
  "let's start", a Tamil command in the instructions the exam did not understand, a check-in answer for a name
  not on the list, a doubled full stop in the read-back, the Windows key hint.
- **Not run here:** a real browser (the cloud machine cannot download one), real voices and Wispr Flow. The new
  lobby lines are in `tools/prebake_lines.mjs`; until `python3 tools/prebake_tts.py` runs on the Mac and
  `data/tts` is committed, the Tamil lobby on Vercel uses the browser's voice.

## Round 57 — the printable answer sheet with name and roll number (cloud session)
Deva: "a teacher should be able to download the printable answer sheet of the student, and the answer sheet should have
the name of the student along with the roll number."
- **Added:** `/print/answer-paper/{id}` (one sheet, named for the student; `?download=1` opens the print window),
  *Download* on each answer-papers row, the name box on every answer paper, the *Roll number* box for one student,
  and `lobby.split_roll` for roll numbers in class lists.
- **No demo-path file changed:** `freeze_demo --check` 0 differences; `guard_diff 22a5df3` 0 of 5,788 changed.
- **Tests:** `tests/test_r57_answer_sheet.py` (36: roll number forms in English and Tamil, one student, a class with
  repeated names, the exam list, a Tamil sheet kept whole, file names, papers not started). The teacher list was also
  run in a simulated browser. A real print to PDF was not run here (no browser on the cloud machine).
