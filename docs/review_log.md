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

## Round 3: score 78/100, not satisfied (no blockers)
Most round 2 fixes were verified. Four majors remained.

**Fixed:**
- **Commands eating answers:** in answer mode, a number only goes with "question N" or "spell N". So "முதல் நிலை", "இரண்டாம் படி" and "1 டன்" are answers. டன், correct and back were removed from the command words.
- **Echo handling redesigned:**
  - Only the app's fixed prompts are compared, never read-backs of the student's own answer.
  - Only a leading run of 4+ words is removed.
  - It applies whenever the app spoke since the last utterance, so it also catches words typed just after the app stopped.
  - The student hears exactly which words were removed.
- **Keyboard trap removed:** focus is free. Typing or a paste that starts outside the box is redirected into it before it lands.
- **Confirm:** anything other than yes/no repeats the question, then asks for yes or no.
- **Minors:**
  - In payload mode "இல்லை" can be the new sentence; only ரத்து/வேண்டாம் cancel.
  - Answers are backed up to the browser's storage before every save and restored on reload.
  - Network errors are worded as connection problems.
  - The teacher PIN goes in a cookie, not the URL, and access logs are off.
  - Welcome-time audio does not start the clock, and the client syncs to the server clock.
  - Exams past time are finalised when the teacher list or sheet is opened.
  - Session creation is rate-limited.
  - Missing keys are logged at startup.
  - A pending change at time-up is announced as not applied.

**Tests:** from 107 to 117.

## Round 4: score 80/100, not satisfied (no blockers)
Most round 3 fixes were verified. Three majors remained.

**Fixed:**
- **Echo removal can no longer delete a restated question:**
  - It only runs if the student's words began while the app was speaking or within 1.5 s after.
  - The question text is never compared, only the fixed instruction line.
  - The app's lines are now queued so they never cut each other off, and the "your turn" tone plays after the last line only.
- **Stalled requests:**
  - Every request has a 15 s timeout, reported as a connection problem.
  - A soft "working" tick plays every 3 s while waiting.
- **Near-miss commands:**
  - Added கேள்வியை / எண் / பேசுங்க / ஒரு நிமிஷம் (wait) / முடிக்கணும் and Tanglish edit words (டெலீட், லைன்).
  - "கேள்வியை … படிங்க" means repeat the question, and "கேள்வி" alone does too.
  - A short phrase with a command word that is not a clean command now asks "shall I write it into your answer?".
- **Minors:**
  - The undo prompt includes the old text of a changed sentence.
  - The student hears the key and help even if they started by speaking.
  - The browser copy is cleared after submit.
  - The rate limit is per address, and a teacher with the PIN is exempt.
  - The PIN is accepted only by header or cookie and is never put in links.
  - The answer sheet text is rewritten when an exam is auto-finalised.
  - README wording on closed tabs corrected.

**Known and not changed:**
- An invigilator's own keystrokes would be typed into the box. This is inherent to typing-based input; the recordings exist so a teacher can check.
- An exam whose first save never reached the server has no sheet.

**Tests:** from 117 to 125.

## Round 5: score 79/100, not satisfied (no blockers)
The reviewer showed the "your turn" tone still sounded after every line, and the working tick sounded during speech. These are the two most important cues for a blind student.

**Fixed:**
- **"Your turn" tone:**
  - It is debounced: one tone, 700 ms after the app goes quiet and the whole step is handled (not busy, nothing queued).
  - Measured in the browser: exactly one tone per turn.
- **Working tick:**
  - It is a different, shorter sound.
  - It plays only while a request is in flight and the app is silent.
- **Echo removal:**
  - It now applies whenever the app spoke since the last utterance.
  - It removes a leading run that exactly matches the end of the app's speech, which is what Wispr captures when the key is held early.
  - A restated question is never a suffix of the app's speech, so it is kept. Unit-checked on all three cases.
- **"Did you mean…?":** near-commands ask "did you mean the time?". Yes runs the command; no writes it as answer text.
- **Robustness:**
  - The input box is wired before TTS voices load, and text typed during boot is processed.
  - Boot failure is spoken.
  - A pending yes/no confirm is kept across a reload and asked again.
  - The time warning gives the real minutes left (5, or half of a short exam) and is not repeated after a reload.
  - The time-up rescue path is guarded.
  - The fetch timeout covers the body.
- **Minors:**
  - "முடி" (hair) is no longer a command.
  - The rate limit is 120 per minute per address, for labs behind NAT.
  - The teacher's PIN cookie is removed when a teacher starts an exam on the student's device.

**Tests:** 125, plus browser timing checks.

## Round 6: score 79/100, not satisfied (no blockers)
All round 5 fixes were verified, including one tone per turn and no tick during speech. Two new majors were found.

**Fixed:**
- **Reload during a confirm:**
  - The pending change stores its question, and a reload restores it.
  - The app now says "we are on question N" before re-asking.
  - Navigation saves the current question.
  - A pending undo is dropped after a reload, because undo history is per tab.
  - A null pending is handled.
  - Undo on an empty history no longer crashes.
  - Browser-verified: a delete pending on Q1 is re-asked after a reload and deletes Q1's sentence, not Q2's, and the audit still passes.
- **Direct edit commands in answer mode:**
  - "கடைசி வாக்கியத்தை நீக்கு", "அதை மாத்து" and "ரெண்டாவது லைன் டெலீட்" go straight into the edit flow, still confirmed.
  - The rule is strict: the utterance is short, the verb is its own word, and it names a sentence, line or this/that/last.
  - Answers like "சர்க்கரை சேர்த்து கலக்கவும்" stay answers (tested).
- **Minors:**
  - "எத்தனை நிமிடம் இருக்கு" now means time.
  - "இல்லை இல்லை தவறு" and "நான் சொன்னது தவறு" mean undo, and the undo is confirmed with a description.
  - The working tick ignores background saves and never plays within 3 s of the turn tone.
  - Echo matching treats "Wispr/whisper" as விஸ்பர்.
  - The turn tone now also plays in Chrome-speech mode.
  - Warning suppression after a reload uses the same threshold as the warning.
  - README tone claim corrected.

**Tests:** from 125 to 139.

## Round 7: score 79/100, not satisfied (one regression major)
All round 6 fixes were verified, but the new direct-edit feature took over real answers. "இரண்டாவது வேறுபாடு காரம் லிட்மஸை மாற்றும்" and "இந்த சேர்மம் நீரில் கரையும்" were treated as edits and lost.

**Fixed:**
- **Direct edits are now command-shaped only:**
  - Every word must be an imperative edit verb (நீக்கு, மாத்து, சேர், டெலீட் …), a target (sentence, line, this, that, last, after), a number or a filler.
  - Anything else is answer text. Utterances with an edit verb that are not clean commands ask "did you mean edit?".
  - All seven sentences the reviewer reported are now regression tests and stay answers. Browser-verified on Q5.
- **Minors:**
  - A bare "தவறு" in answer mode is a true/false answer, so the app asks "did you mean undo?" instead of undoing.
  - Leading fillers ("ம் ஆமா") no longer block commands.
  - Formal -வும் forms are understood (சமர்ப்பிக்கவும், முடிக்கவும், படிக்கவும்).
  - "எத்தனை நிமிடம் மீதி" now means time.
  - Echo matching ignores spaces and joining consonants, so Wispr's different word splits still match.
  - English wording "low tone" changed to "short beep".
  - Words that wake a reloaded page are dropped before a restored yes/no question is asked.

**Tests:** from 139 to 150.

## Round 8: score 82/100 (best so far), not satisfied (one major)
All round 7 fixes were verified. A hunt across about 160 phrases found that every long answer sentence is saved. The reviewer found two problems:
- A sentence dictated while a "did you mean…?" question was waiting was silently dropped.
- "Did you mean…?" fired too often on natural answers.

**Fixed:**
- **No dictation is ever dropped during a yes/no question:**
  - Any reply of 2+ words that is not yes/no cancels the question. For "did you mean", the held words are written first.
  - The new words are then handled as normal answer text, or as a clear command such as "அடுத்த கேள்வி".
  - Only a single mumbled word or cough repeats the question.
  - Browser-verified: no word was lost in the reviewer's water-cycle scenario.
- **"Did you mean…?" is much rarer:** only for phrases of up to 3 words, with at most one unknown word, no number, and not ending like a sentence. "முதல் நிலை ஒளி வினை", "நீர் மீண்டும் கடலுக்குச் செல்கிறது" and "சுழற்சி முடிந்தது" are just written.
- **Everyday command words:** நிலை, படி, நேரம், உதவி and similar count as commands in answer mode only when said alone or with words like "என் பதிலை". "இந்த நிலை", "அடுத்த நிலை", "கடைசி படி", "உதவி இல்லை" are answers.
- **True/false:** "தவறு" means undo only as an explicit self-correction ("நான் சொன்னது தவறு", "இல்லை இல்லை தவறு"). "தவறு இல்லை" and "சரி தவறு" are answers.
- **Minors:**
  - Echo removal no longer compares read-backs of the student's own words.
  - In payload mode only explicit cancel words cancel.
  - "இன்னும் ஒரு நிமிடம்" means wait.
  - README claims corrected.

**Tests:** from 150 to 186. Every phrase the reviewer reported is now a regression test.

## Round 9: score 78/100, not satisfied (two regressions from round 8)
Round 8's "never drop dictation" rule went too far. Natural two-word confirmations were treated as new dictation:
- "ஆமா நீக்குங்க", "ஆமா சரியா இருக்கு", "ஆமா சமர்ப்பிக்கலாம்" skipped the change and added junk.
- Excluding read-backs from echo removal let "நான் கேட்டது வாக்கியம் 4 …" into answers.

**Fixed:**
- **A dedicated yes/no reply reader (`confirm_reply`):**
  - The first real word decides.
  - A polite form of the action ("நீக்குங்க", "மாத்திடுங்க") counts as yes.
  - Only a reply with no yes/no word counts as moving on. Moving on is announced ("I did not make that change"), and the words are written.
  - A single unclear word is read back before the question is repeated.
  - All the reviewer's phrases are now tests. Browser-verified: delete, replace and submit all work with natural replies.
- **Echo removal for read-backs:**
  - Read-backs are back in the comparison.
  - After a read-back, a match counts as echo only if it contains the app's frame words (நான் கேட்டது, வாக்கியம், நீக்கவா …).
  - Browser-verified: the frame echo is removed, and a student restating their own sentence is kept.
- **Minors:**
  - Time-up writes any held "did you mean" words instead of dropping them.
  - "இல்ல இல்ல அது தப்பு", "ஐயோ தப்பா சொல்லிட்டேன்" and "மன்னிக்கவும் அது தவறு" mean undo.
  - Future-tense fragments ("மெதுவாக நகரும்") no longer trigger "did you mean".
  - README corrected.

**Tests:** from 186 to 211.

## Round 10: score 74/100, BLOCKER found
The round 9 reply reader counted any word starting with the action's stem as yes. So negative verbs meant yes:
- "நீக்காதீங்க" (don't delete) deleted the sentence.
- "நான் இன்னும் முடிக்கல" (I haven't finished) submitted the exam, which cannot be undone.

It also dropped the rest of a reply ("இல்லை <sentence>"), and wrote "don't" replies like "நீக்க வேண்டாம்" into the answer.

**Fixed: `confirm_reply` rebuilt around Tamil negation:**
- The opening run of non-content words decides.
- Any negative form there means NO: இல்லை, வேண்டாம், and endings such as -ாதீங்க, -ாதே, -ாது, -யல, -க்கல, -வில்லை, -ல்லை. Tamil puts negation at the end, so "சரி இல்ல" = not right.
- Yes needs a yes word, or a positive form of the very action being asked about.
- **Submitting needs a plain explicit yes.** "சமர்ப்பி" alone, or a yes followed by more words, asks again.
- Words after the yes or no are returned and handled, so they are never lost.
- 40+ phrases from rounds 9 and 10 are now table tests.
- Browser-verified: no submit on "நான் இன்னும் முடிக்கல", no delete on "நீக்காதீங்க", nothing written for "நீக்க வேண்டாம்", and "இல்லை <sentence>" keeps the sentence.

**Minors:**
- A 2-3 word echo is removed when it carries a question frame ("இதை நீக்கவா").
- At time-up, a pending replace or insert whose words were already spoken is applied.
- Single-consonant noises ("ச்") are ignored.
- .env.example wording corrected.

**Tests:** from 211 to 231.

## Round 11: score 80/100, no blockers (two majors)
The negation-last rule and the explicit yes for submitting were verified, with no accidental submit in about 60 replies. Two majors remained:
- Remarks around a yes/no were written into the answer ("இல்லை இன்னும் எழுதணும்", "அப்படியே இருக்கட்டும்", "இல்லை அந்த வாக்கியம் சரிதான்").
- "Yes but no" ("ஆமா ஆனா நீக்க வேண்டாம்") deleted the sentence.

**Fixed:**
- **`looks_like_dictation`:** words spoken around a yes/no are written only if they are real answer text: 3+ content words, not talk about the exam, ending like a sentence. Remarks are never written, and the student hears "nothing changed".
- **Negatives anywhere:** a short reply with a negative anywhere, including after ஆனா (but), means no. A corrected edit command after a no ("இல்ல, மூணாவது வாக்கியத்தை நீக்குங்க") is carried out.
- **"Moving on":** only a real answer sentence or a clean command counts. Anything else is read back and the question is repeated.
- **More words understood:** -லை/-கலை negatives, இருக்கட்டும், விடுங்க, கூடாது, keep, yet, romanised aama/illa/seri, சேருங்க, நீக்கணும், and "முடிஞ்சது" as yes to submit.
- **Browser-verified:** the reviewer's walkthrough gives no deletes, no junk and no submit, while a real sentence after "இல்லை" is kept.

**Tests:** from 231 to 256.

## Round 12: score 82/100 (equal best), no blockers (one major)
The round 11 fixes were verified: about 35 submit replies with no accidental submit, and a final sheet with no junk. One major remained: "விடுங்க" had been added as "leave it", so the very common "ஆமா நீக்கி விடுங்க" (yes, go ahead and delete) was read as no.

**Fixed:**
- **விடு is read by context:** right after a verb ("நீக்கி விடுங்க", "மாத்தி விடுங்க", "சேர்த்து விடுங்க") it is the completive "go ahead", so yes. On its own or after அப்படியே/அதை/சரி, it means "leave it", so no. Table-tested both ways, including the one-word "நீக்கிவிடுங்க".
- **Minors:**
  - Case-marked numbers for navigation ("கேள்வி மூணுக்கு போ", "கேள்வி நம்பர் மூணு").
  - More delete phrasings: "கடைசி வாக்கியம் வேண்டாம்" (= delete it), எடுத்துடுங்க, அழிச்சிடுங்க, கடைசியா/கடைசியில்.
  - Polite negatives (இல்லீங்க, வேணாங்க).
  - "சரி ஆனா அடுத்ததை …" asks again.
  - An edit-like held phrase is not written when the student moves on; they are told.
  - Cough transcriptions ("லொக் லொக்") are ignored.
  - README submit wording corrected.
- Browser-verified.

**Tests:** from 256 to 277.

## Round 13 — 77/100, not satisfied (0 blockers, 5 majors)
Reviewer simulated a blind student in both languages against the live API, plus integrity tampering and a no-key Docker run.
- **Fixed:** without a Groq key (what judges get from `docker compose up`) common phrasings were written into answers: added exact-phrase rules ("what was the question", "next one", "move on", "how many minutes left", "என்ன கேட்டாங்க", "முடிச்சாச்சு"…) and a rule-based small-talk check ("hello", "okay", "let me think", "வணக்கம்") that asks before writing.
- **Fixed:** Groq ran navigation on answer content ("Go to the next stage." → next question, words lost). It now runs a command straight away only if the phrase has no content words; otherwise "did you mean…?".
- **Fixed:** undo after changing a choice/blank left an empty answer. One undo now restores the previous answer (two audit events, one step) and says it aloud.
- **Fixed:** self-corrections were written into blanks ("no wait, I mean chloroplasts"). The server keeps only the corrected words for a blank (never adds words; the full utterance and recording stay in its record).
- **Fixed:** "Be." (Wispr's spelling of B) regressed; added "the last one", "D for dog", "இ ன்னு நினைக்கிறேன்".
- **Minors fixed:** "wait" during a yes/no no longer drops the pending change; "absolutely", "of course", "yes I'm done", "கண்டிப்பா" submit; hints after a blank/choice ("say 'next question'", or "say 'I am done'" on the last); "edit" on a blank/choice says to just say the new answer; grammar ("1 sentence"); README Groq claim corrected; `q: true` rejected by the replay.
- Also this round (from the user's own test): one-key language choice (E/T or say "English"/"தமிழ்") that starts the exam directly; new large high-contrast student screen; Groq-recognised sentence edits go straight to the edit.

## Round 14 — 74/100, not satisfied (0 blockers, 6 majors)
Stricter reviewer; several majors were side effects of round-13 fixes.
- **Fixed:** small talk ("okay", "சரி") was written into blanks, replacing a right answer (a round-13 override for blanks). Removed: small talk is asked about on every question type.
- **Fixed:** a hedge after a blank answer lost the answer ("chloroplast, actually I am not sure" → "am not sure"); a command after a correction cue ("…no wait, what was the question") was written. The earlier answer is kept.
- **Fixed:** "take me to question five" (Groq goto, content-word guard) became "did you mean a command?" → "no question null". A goto with a number now runs; "did you mean" carries the number; `goto` has a spoken name.
- **Fixed:** "repeat" / "what?" / "say that again" during a yes/no dropped the pending change and falsely said "I am adding what you said". It now repeats the yes/no question; the false sentence is gone.
- **Fixed:** everyday variants with no AI key ("let's go to the next question", "what's the time", "one second", "that's it", "I made a mistake", "பின்னாடி போங்க", "எட்டுக்கு போங்க", "கேள்வி புரியல", "வணக்கம் சார்"): contractions, polite endings, number + go-word, more phrases; a command may have up to 5 meaningful words plus fillers.
- **Fixed:** the language chooser ignored Enter/Space on a focused button (screen-reader activation).
- **Minors fixed:** "option A please"; "what are the options" re-reads the question; "I think it's chloroplast"; "Thamizh"/"Tamizh"; "start" mid-exam says the exam has started; README now says plainly that without TEACHER_PIN sheets are open, and that typed text passes the integrity check (recordings are the evidence).

## Round 15 — 76/100, not satisfied (0 blockers, 3 majors)
Verified from round 14: small talk asked on every question type; repeat/what/one second during a yes/no re-asks it; the relaxed command length turned no tested answer into a command; integrity tampering still fails.
- **Fixed (new approach):** hesitations corrupted blanks ("Ohm, wait a minute." → "minute"; "Ohm. Sorry, can you repeat the question?" → the question). Word lists kept losing, so a blank's answer is now the LAST part of the utterance that carries content: the utterance is split at pauses and correction words, and parts that are hedges, small talk, requests or commands are skipped.
- **Fixed:** with no key, questions to the app were written ("What time is it?", "Could you repeat that?", "Can we go back"). More phrases, and any short question-shaped utterance with no answer content is asked about, never written.
- **Fixed:** "go to the last/final question" was written as text. It now goes to the final question (rules and Groq); "go to a question" with no number asks which one.
- **Minors fixed:** a Groq "goto N" runs at once only for short phrases (a long answer that names a question is asked about); modifier keys on the language chooser no longer start reading the choices.

## Round 16 — 77/100, not satisfied (0 blockers, 2 majors)
Verified from round 15: hesitations on blanks, no-key questions to the app, last/final question, Groq goto only for short phrases, integrity.
- **Fixed:** a closing remark replaced the blank's answer ("Chloroplast. That's the answer." → "That's the answer.", "பசுங்கணிகம். அதுதான் பதில்."), a regression from round 15. Rule now: after a correction word, the last part with content; otherwise the FIRST part with content; closing remarks ("that's right", "அதுதான் பதில்", "is the answer") are trimmed; commas no longer split an answer ("carbon dioxide, water and sunlight").
- **Fixed:** "answer + command" lost the answer ("Ohm. Next question." → moved on without writing Ohm). The server now returns the answer part separately; the app writes and reads it back, then runs the command.
- **Added:** "I am done" names the questions that still have no answer before asking to submit, so a lost answer can still be noticed.
- **Minors fixed:** more no-key questions to the app ("Did you get that?", "How many marks?", "எந்த கேள்வி இது?", "சரியா?"); "go to a question" with no number asks which one.

## Round 17 — 79/100, no blockers, no majors (not satisfied: score < 85)
Verified from round 16: closing remarks no longer replace blanks; commas keep an answer whole; answer + command for word answers; the finish summary names unanswered questions; no-key questions to the app; integrity.
- **Fixed:** a number answer before a command was lost and read as a question number ("Four. Next question." → next with n=4, nothing written; "Four. Go to question seven." → question 4). The answer/command split is now checked first and accepts numbers and letters as answers.
- **Fixed:** unpunctuated answer + command ("Ohm next question", "பசுங்கணிகம் அடுத்த கேள்வி") — split only when the tail names a question or is a known phrase, so "…it comes back again" stays an answer.
- **Fixed:** "It is repeated, again." / "…evaporation, slower." lost words: a one-word command only splits after a full stop, never after a comma; "Undo" is never split off.
- **Fixed:** "அது வந்து பசுங்கணிகம்" kept "வந்து"; trailing trimming cut real answers ("Metre per second", "Switched on", "Group one") — only closing-remark words are trimmed now; "The right answer is…", "It is not volt. It is ohm.", "not volt, it's ohm", "Ohm. No problem." read correctly.
- **Fixed:** "Yes. Next question." / "No. Next question." in a yes/no dropped the command; it now runs after the reply.

## Round 18 — 79/100, no blockers, no majors (not satisfied: score < 85)
Verified from round 17: number answers before commands, unpunctuated answer + command, one-word commands only after a full stop, no lost words, blank read-backs, commands after yes/no.
- **Fixed (regression from 17):** "not" as a correction word turned emphasis into the wrong answer ("Chloroplast. Not mitochondria." → mitochondria; "hundred, not ninety" → ninety). Now a "not …" clause is dropped when something else is left; "It is not volt. It is ohm." → ohm; "Not applicable" stays.
- **Fixed:** Tamil "பசுங்கணிகம், மைட்டோகாண்ட்ரியா இல்ல" (X, not Y) wrote both; now X.
- **Fixed:** "A. Next question." lost the choice A ("A" read as the article).
- **Fixed:** "Yes, next question" to "did you mean next?" moved twice; "Yes, delete it" / "Yes, undo it" started a second confirmation. A yes that repeats the command is just a yes (a different command after yes still runs).
- **Fixed:** "I don't know. Next question." wrote "I don't know" without asking; it is now small talk (asked first). "Mean free path" kept whole.

## Round 19 — 79/100, no blockers, no majors
Verified round 18. Said parser work alone would no longer move the score and named the product-level gaps: a real blind-user session, measured accuracy, a demo video (these need a human), natural voices in Docker, auto-marking, a one-screen README. Code fixes: lead-ins before a letter/number answer ("The answer is A. Next question."), "B, not C" on choices, hedges containing "not" ("Ohm, I'm not sure."), small talk before a command ("I don't know. Next question." just moves on).

## Round 20 — 82/100, no blockers, no majors (not satisfied: score < 85; the rest needs a human)
Since round 19: provisional auto-marking of blanks and choices (answer paper, text sheet, teacher table); natural-voice pre-made audio for every fixed line (Docker no longer espeak-only, verified on a fresh clone); README cut to one screen; teacher page redesigned; student "submitted" summary; chooser shown at once and phone-friendly. All verified by the reviewer.
- **Fixed:** the auto-marker gave confident wrong ticks ("not chloroplast", "two hundred", "mitochondria or chloroplast", "பசுங்கணிகம் அல்ல" all ✓). Now: a negation means not correct; a number answer must be that whole number; an extra candidate gives "? check" for the teacher instead of a tick.
- **Fixed:** "not acid" on a choice picked acid (now asks again); Tamil "அமிலம் இல்ல, காரம்" picks காரம்; a lone Tamil negation in a blank ("பசுங்கணிகம் இல்ல") is kept as said; "let me think" dropped from blanks; outdated texts in tts.py and the teacher page.

## Round 21 — 81/100 (0 blockers, 1 major)
Verified round 20: negations in blanks, extra candidates → "? check", choice negations, Tamil blank negation, display on sheet/text/teacher table; ~170 choice inputs matched between answering and marking; README claims true.
- **Fixed (major):** a correct number answer with extra words was marked ✗ ("100 degrees centigrade", "நூறு டிகிரி செல்சியஸ் ஆகும்"). Now ✓ when the extra words are units/fillers, "? check" when there are other words, ✗ only when a different number is said ("two hundred", "110", "hundred and ten").
- **Fixed:** "Option B is not correct, A is correct" picked B; options said by number ("option one", "number two", "ஒன்று") when no option is itself a number; an option whose own words contain a negation ("இவை எதுவும் இல்லை"); "அமிலம்தான்" (தான் joined); "இல்லீங்க" counts as a negation in marking.

## Round 22 — 82/100 (0 blockers, 1 major)
Verified round 21 (number marking, "X is not correct", options by number, options containing a negation, அமிலம்தான், இல்லீங்க); full end-to-end exams in both languages passed integrity; README claims true.
- **Fixed (major):** correct Tamil blank answers with a joined suffix were confidently marked ✗ ("ஓம்தான்", "ஓம்ங்க", "ஓம்ஸ்", "நூறுதான்"). Joined spoken suffixes (தான், ங்க, ஸ்) are now stripped before marking (never from negations or units).
- **Fixed:** a close spelling of an accepted word ("க்ளோரோபிளாஸ்ட்", "குளோரோப்ளாஸ்ட்") gives "? check" instead of ✗.
- **Fixed:** rejections picked the rejected option ("definitely not base", "base is wrong", "காரம் தப்பு", "not the first one", "2 is wrong"): a rejection now names no answer unless a separate part follows ("not acid, base", "base is wrong, acid"); "இல்லைங்க" and "அமிலம், காரம் இல்லை" (acid, not base) handled.
- **Fixed:** with Groq, the expected Tamil answer "ஓம்" was taken as small talk (it means "yes" in Sri Lankan Tamil): a blank's own expected words and key terms are always answers.

## Round 23 — 82/100 (0 blockers, 0 majors)
Verified round 22: Tamil joined suffixes (no real word shortened into an accepted one), close-spelling "? check" never ticks, choice rejections (~80 inputs: pick at answering = re-pick on the sheet), both full exams pass integrity.
- **Fixed (regression from 22):** the blank expected-words shortcut swallowed an unpunctuated command ("ஓம் அடுத்தது", "ohm next", "hundred finish exam" written as the answer). An answer followed by a command is now split (answer written, command run); the shortcut only applies when there is no near-command.
- **Fixed:** "chloroplast how much time left" left "how much" in the answer; "? check" fired on different words with a shared start ("chloroplasm", "குளோரோபில்"): a close spelling must now also share the ending; corrections between option words ("base no acid", "2 no 4", "not sure but acid"); option texts get the same suffix handling as spoken words.

## Round 24 — 80/100 (0 blockers, 1 major)
Verified round 23 (blank answer + one-word command, close spellings, corrections between options, option suffixes, choice + command); all 60 accuracy reference lines behave as written; every demo-script line produces what the script says, with and without the key; both full exams pass integrity.
- **Fixed (major, regression from the previous commit):** move-on phrases were split and their first words written as the answer ("Shall we move on?" → "Shall we" replaced a correct "ohm"; "Let us move on.", "நாம அடுத்த கேள்விக்கு போகலாமா?"). Words like shall/us/நாம are now known as talk to the app, and the phrases are in the table.
- **Fixed:** unpunctuated Tamil option + command ("நிலைமம் அடுத்த கேள்வி") now writes the option and moves on (the longest trailing command wins).
- **Fixed:** the accuracy tool could overstate: lines with no matching utterance now count as fully wrong instead of being dropped, and an answer the app asked about is reported as "asked first", not "written".
- **Fixed:** the handwritten paper repeated the printed unit after a blank ("100 degrees degrees Celsius"); the blank now shows only what is not already printed (the recorded answer is unchanged). Demo script: English part ends with "I am done"; the teacher-score line no longer promises a specific number.

## Round 25 — 82/100 (0 blockers, 0 majors)
Verified round 24 (shall/us/நாம answers stay answers, unpunctuated Tamil option + command, honest accuracy report, blank fill on the paper). Regression sweep: 254 checks without the key and 127 with it, including 60 new everyday answer sentences full of command-like words (next, again, time, help, நாம், அடுத்த, மீண்டும், நேரம்…): 0 run as a command, 0 truncated, 0 words changed. Both full exams pass integrity with 6/6.
- **Fixed:** a number option with a correction in one breath ("ஐந்து இல்லை நான்கு அடுத்த கேள்வி", "three no four next question") picked the rejected number. A command part may not start with a rejection word, and a number never rides on "next" (it belongs to the answer; "go to question 4" still works).
- **Fixed:** a one-word ending after a full stop ("The cycle starts again. Repeat.", "நீர் ஆவியாகிறது. மீண்டும்.") was run as a command; only unambiguous words (next, help, time, status…) split off now.
- **Fixed:** with the key, Groq sometimes called a real answer sentence small talk ("Read the meter to find the current."); five or more words with answer content are written without asking. Accuracy tool headline now says it measures Wispr's transcription, and reports how many answers the app wrote straight away.

## Round 26 — student experience sprint (2 blockers, 5 majors)
Reviewed the new interrupt, sound cues, flag/review, practice round, remembered settings and the wider echo filter. Practice was confirmed to write nothing to the server and not start the clock.
- **Fixed (blocker):** the wider echo filter cut a student's own opening words when they restated the question ("The process of photosynthesis in plants uses…" was saved as "uses…"). Words that all come from the paper's own question or option text are now always kept; an echo of the app reading carries its frame ("blank", "1 mark", "Say the word…") and is still removed.
- **Fixed (blocker):** Tamil yes/no never matched in the practice offer (JavaScript's `\b` does not work after Tamil letters), so "ஆமாம்" looped forever. Word ends are now spelled out, polite forms (சரிங்க) count, and after two unclear replies the exam starts.
- **Fixed (major):** settings carried from one student to the next on a shared laptop. They now belong to the student the teacher named; read-back mode is the teacher's choice for each exam again.
- **Fixed (major):** "flag question 3" flagged the current question.
- **Fixed (major):** an interrupted line was lost without a trace. A distinct "stopped" sound plays, "repeat" right after brings back what was cut off, and a cut-off time warning is said again after the student's step.
- **Fixed (major):** voice barge-in learned the speaker level while audio was still loading. It now learns only while sound is playing, keeps learning, and needs about half a second of clearly louder sound.
- **Fixed (major):** clicking Settings before the exam began started the exam (and its clock).
- **Fixed:** "remove the flag" / "குறியை நீக்கு"; ப்ளாக் ("black") dropped as a flag word; "national flag" is never offered as a flag command; "சரி பார்க்கணும்" during a yes/no is no longer read as yes; review knows which question you are on; flag and stop sounds no longer resemble the time warning; stored speed is clamped; practice acknowledges "what was the question".
- **New:** the first JavaScript tests (echo filter, Tamil yes/no), run through node by pytest.

## Round 27 — product foundations review (3 blockers, majors in voice safety)
Reviewed tonight's school features (per-student settings, backup ZIP, search, delete) and the voice changes.
- **Fixed (blocker):** with no `TEACHER_PIN`, anyone on the school network could download every child's recordings (`/api/export.zip` answered with no PIN). The first teacher now creates a PIN (6+ digits, salted hash in the data folder); until then the teacher side is locked. `DEMO_OPEN=1` keeps the old open behaviour for public demos.
- **Fixed (blocker):** unlimited PIN guesses. Five wrong tries now lock the PIN for five minutes, and a PIN needs at least 6 digits.
- **Fixed (blocker):** the backup ZIP was built in memory (measured 647 MB peak for 600 papers; a school's recordings could crash the laptop). It is now written to a temporary file, recordings are stored without recompression, and the file is removed after download.
- **Also:** search and the paper count now run on the server, so a long list is not loaded into the browser.
- **Fixed (major):** "stop" was heard as "finish" or "wait" by the AI path. It is now its own command: it only silences the app, and never touches the answer or submits.
- **Fixed (major):** a one-word "flag" on a fill-in-the-blank is the student's answer, not a command, unless they say "this question" / "இந்த கேள்வி".
- **Fixed (major):** Tab, arrow keys, NVDA's Insert and modifier keys started the exam (and its clock) while a screen-reader user was only looking around. Only other keys start it now; keys inside Settings never do.
- **Fixed (major):** "repeat the question" right after an interruption replayed the cut-off line instead of the question.
- **Fixed:** a time warning cut off during a yes/no question waits until the question is answered; "flag question 9" on a 4-question paper says there is no question 9; "சரி, பார்" with punctuation is never a yes; "யெஸ்" counts as yes.
- **Teacher page:** a table caption and labelled Delete buttons for screen readers, status messages announced, plain-word statuses.

## Round 28 — re-verification (cheaper reviewer), 2 majors
Re-verified round 27: locked until a PIN exists, streamed backup without keys, delete with path checks, stop / flag / சரி பார் parsing, the client fixes (5 of 6 PASS). The lockout FAILED: it was per address, and a client on the same machine could claim a new address for every guess (X-Forwarded-For).
- **Fixed:** 20 wrong PINs from anywhere also lock the PIN for 5 minutes, so a 6-digit PIN would take years to guess; the server no longer trusts forwarded addresses (`--no-proxy-headers`); old addresses are forgotten.
- **Fixed (major):** a PIN with a space, # or % worked in the page but not on answer sheets (the cookie was never decoded), and each try counted as a wrong PIN. A PIN with Tamil characters broke every request. PINs are now 6 to 12 digits (0-9), checked on the page and the server, and the cookie is decoded.
- **Fixed:** two teachers creating the first PIN at once: the second is refused instead of silently replacing it; a failed or cut-off backup no longer leaves its temporary file behind.
- **Fixed:** "flag 0" flagged the current question; "நிறுத்து" during a yes/no now cancels like English "stop"; a time warning cut off by "stop" is kept and said later, but never after the exam is submitted.
- **New:** a "Change teacher PIN" button on the teacher page (asks for the current PIN).
- **Left:** "flag the last question" flags the current one; one student on the exam laptop can still lock teachers out for 5 minutes with wrong PINs (the cost of the lockout).

## Round 29 — paper builder review (1 blocker, 8 majors)
A reviewer dictated papers the way teachers would ("Question 1: Fill in the blank, one mark: …", no colons, full stops, Tamil spoken forms, several questions in one breath) and checked what the student hears.
- **Fixed (blocker, older than the builder):** the student's browser received the answer key (correct options, accepted blank answers), so a sighted classmate could read it. The browser now gets the paper without answers or model answers; the server looks a blank's expected words up itself and marks from its own copy.
- **Fixed (major):** silent mis-parses. "Answer: 4" on options 3, 4, 5, 6 marked option D (now the option "4"); a "Question 1:" prefix swallowed the kind and the answer; "Blank. one mark." with full stops was a 2-mark short question; two questions on one line merged and the second became a blank's accepted answer; "1.5 marks" became 5; kind words inside a question ("Name the long river…", "Write a short note on:") were taken as headers; "and water" became an option; ஆப்ஷன்ஸ் / ஆன்சர் were not understood (Python's `\w` stops at Tamil vowel signs).
- **Now:** headers are recognised only at the start of a line, with a colon, full stop, comma or the marks after them; a second "Kind, N marks:" after a full stop starts a new question; "Options are …" / "The answer is …" work after a full stop; anything unclear is an error naming the question and what to say, never a guess ("say a colon after Answer", "marks must be a whole number").
- **Fixed:** section announcements said "N questions, M marks each" when marks differed (now the total); kinds that alternate keep the teacher's order (a new section each time the kind changes); papers are written atomically; the backup ZIP includes the papers made here; model answers ("Model answer: …") are kept for the teacher only; the builder asks for a title and catches minutes that are not digits, and moves focus to the checked list.
- **Left:** a question that itself contains "answer:" followed by text is split at that word.

## Round 30 — re-verification (cheaper reviewer), 2 blockers
Re-verified round 29 with about 100 dictations: headers, prefixes, option text over letters, decimal marks, Tamil spoken field words, "Options are …", the backup and atomic writes all PASS. Two answer leaks remained.
- **Fixed (blocker):** the student's own answer sheet showed ✓ / ✗ and the objective total while the exam was still open, so a student could guess, save and look. Provisional marks are now shown only to the teacher, or after the exam is submitted; the text answer sheet download waits for submission too.
- **Fixed (blocker):** "oxygen next" was split into answer + command only when "oxygen" was the right answer, so the reply told a student whether a guess was right. Any short answer followed by a clear command is now split the same way.
- **Fixed (major):** a number before a second question ("Answer: 1869. Long, 5 marks: …") hid the second question; Tamil marks words were not checked (Python's `\b` again), so "பதினொன்று மார்க்" silently became 2 marks; "Question 1, blank, 1 mark." and "Question one." prefixes; the Tamil full-stop style ("சுருக்கமாக. இரண்டு மதிப்பெண்.") now starts a new question; a paper whose kinds alternate more than 8 times now saves (one section per kind) instead of being refused.
- **Fixed:** "Answer: 3" with options 6, 7, 8, 9 is an error, not the third option.

## Round 31 — re-verification (cheaper reviewer), 1 blocker, 4 majors
Re-verified round 30 against a live server with a PIN: no answer keys in the session or paper, no ✓ / ✗ before submitting, the text sheet locked, teacher routes locked, about 120 right/wrong guess pairs with identical replies (no AI key), the first-PIN race and the lockout all PASS.
- **Fixed (blocker):** practice sessions need no PIN, so anyone could start one on a teacher's exam paper, save made-up answers as "finished" and read the marks, one session at a time, before the exam. Students now see provisional marks only when the audit check passed, and only for an exam session (set up by a teacher) or a bundled sample paper; the teacher always sees them.
- **Fixed (major):** with a Groq key, a right blank answer was settled by the rules and a wrong one went to the AI, which could call it small talk ("did you mean to write this?"). The server no longer looks at the expected answer at all, and a short reply on a blank is written the same way whatever it is.
- **Fixed (major):** the paper builder merged questions silently: "Define atom. 3 marks: …", "… Long, 5 marks: …" without a full stop, "Answer: 1869. 2 marks: …", "Answer: blue. Answer in one word.", "Blank." after a short question. These are now errors that say where the question runs on. "Question 2:" / "கேள்வி 2:" in mid-line, "கேள்வி எண் 1", "முதல் கேள்வி", "first question", "and long, 5 marks:" / "மற்றும் விரிவாக …" and "… blue 2. Blank …" now start a new question as the teacher meant.
- **Fixed (minor):** mixed options where the answer could be a letter or an option ("x, y, a, b", "Answer: a") are an error; two blanks in one question are an error; a bare "Short:" is an error. Options that are all letters or numbers still mean the option itself.
- **Left:** one person can still lock teachers out for 5 minutes with wrong PINs; the first person to open the teacher page sets the PIN (set `TEACHER_PIN` in `.env` to avoid this); "answer:" inside a question's own text.

## Round 32 — the typed form, pasted papers, marking and whole-class start (cheaper reviewer), 1 blocker, 5 majors
Held: no CSV injection, correct totals with half marks, grades / new codes / the mark list locked without the PIN, one join per code even with 8 laptops at once, codes and class lists kept out of the backup, question text escaped on the sheet, model answers never sent to students.
- **Fixed (blocker):** a Tamil Nadu state-board paper pasted from Word came out wrong: 13 questions instead of 11, 12 of them "blanks", section headings glued to questions, "(i) (ii)" and "1) 2)" options lost, match-the-following pairs split into questions, true/false read as blanks. Any "I. / II. / பகுதி" line is now a heading; options in any of these styles are found on one line or several; "(True / False)" becomes a two-option choice; match-the-following stays one question with a note; the notes start with "N questions were found: check that your paper has N too" and flag two blanks in one question and "answer any five" headings.
- **Fixed (major):** two students with the same name got one paper between them (now "Kumar (2)"); join codes never expired (now a day); odd types in the form API crashed or were saved as nonsense (now refused); "Add an option" focused option A instead of the new one; the list of what a pasted paper still needs could be cut off by the focus move (focus now goes to the list, and each item is a button that takes the teacher to its question; removing or moving a question is announced).
- **Fixed (minor):** only wrong codes count towards the join limit (a class behind one address can all join); similar class names no longer overwrite each other; form errors are readable instead of "[object Object]"; marks must be numbers (not "1" or true); the join page says whose exam it is before opening it; the codes table gets focus after starting a class; deleting a paper removes its unused code.
- **Left:** match-the-following is not a question type yet; the teacher page shows this computer's network address to anyone who opens it (it is on the school network anyway).

## Round 33 — re-verification of round 32 and the morning features (cheaper reviewer), 0 blockers, 4 majors
Held: the state-board paste, "Kumar (2)", join codes expiring after a day and dying after "New code", about 40 odd-typed form requests refused without a crash, HTML escaped on the sheet, the CSV formula guard and Tamil in the CSV, grade checks (strings, true, over the marks, quarters, unknown questions), and grading never changing the audit result.
- **New:** match-the-following is a question type. In the form, the teacher types the right column and picks each left item's match; pasted "1. நூல் - அ. கம்பர்" blocks come in as one match question ("Ans: 1-b, 2-a" is read). Students hear each left item as its own choice question with the right column as options, under a "Match the following" section, so it is answered by voice and marked like any choice; marks are per pair.
- **Fixed (major):** the teacher's "key words for marking" of short and long questions were sent to the student's browser. No key words reach the student now.
- **Fixed (major):** an answer at the end of a pasted line ("Capital of India? Ans: Delhi", "(இ) மும்பை விடை: ஆ") stayed in the question and would be read aloud. It is now taken out as the answer (marks after it stay with the question), and "Ans: b" on options 3, 4, 5 marks option B.
- **Fixed (major):** numbering styles "1 What…", "2:", "(3)", "Question 4.", "Q.5", "Q. No. 6)", "கேள்வி 7" dropped or merged questions; they are now separate questions.
- **Fixed (major):** a paste of more than 40 questions was refused whole; papers can now have 60 questions, and a longer paste keeps the first 60 with a note.
- **Fixed (minor):** errors in the form put the cursor on the field the mistake is in (the missing match, the correct option, the blank's answer, the marks); the join page reads Tamil as Tamil, cannot be sent twice by a double Enter, and never says "[object Object]"; the teacher page sections are numbered in reading order (1 start, 2 make a paper, 3 answer papers).
- **Left:** a 60-question paper is long to dictate the answers for; the "Download mark list" link gives no spoken reason when the PIN cookie has expired; marking has no message when the network drops.

## Round 34 — the student's side of papers teachers build (cheaper reviewer), 2 blockers, 2 majors
Driven through the same endpoints the student page uses, on English and Tamil teacher papers with every kind of question, 6-pair matches and 60 questions. Held: answers land on the right question ("B", "option B", "ஆ", "பி", the option's words, "the sixth one"); "Tokyo. Next question."; "next" after the last pair of a match; section announcements; provisional marks per pair; the audit check passed on an 18-question teacher paper; replacing or deleting a paper after the exam changed nothing for that exam; no answer keys reach the student.
- **Fixed (blocker):** a question longer than 400 characters (a reading passage, a long English question) made every voice command fail with "connection problem", so the student could not answer, move on or finish. Question text of any length is accepted (only the first 400 characters go to the optional AI).
- **Fixed (blocker):** a sixth option (allowed in the form, and in every 6-pair match) was read aloud as "undefined", could not be chosen by its letter, and printed as "(6)". Options now go A to F / அ to ஊ everywhere: spoken, chosen ("F", "option F", "ஊ", "ef"), on screen and on the sheets.
- **Fixed (major):** on a question whose options are "yes / no" (or "ஆம் / இல்லை"), "Yes, next question." went on without writing the answer, silently. An option said before a command is now written first.
- **Fixed (major):** a blank whose only accepted answer is a voice command ("next", "stop", "help", "time") could never be answered. The form now refuses it and says why (add another accepted answer, or make it a choose question).
- **Fixed (minor):** the teacher's own match instruction ("Match the scientists with their inventions") is now heard once, with the first pair.
- **Also fixed this round:** the teacher at the computer that runs Ezhuthu can no longer be locked out by someone else's wrong PINs (that computer keeps its own 5 tries); "Download mark list" now asks for the PIN when needed and says if the download failed; a mark that could not be saved (no connection, PIN needed) is now announced; an un-numbered paste no longer turns its heading into a question.
- **Left:** option words that are also commands ("next", "stop") are picked by letter only; a match is still asked pair by pair, with the right column read again for each pair; "Yes. Done." on a yes/no question asks to submit without writing the answer.

## Round 35 — a whole exam day, crash safety, round 34 re-checked (cheaper reviewer), 0 blockers, 1 major
Ran a class of 8 through the API: PIN, class list with a duplicate name, a form paper with a match, codes, joining, answering, a laptop "breaking" mid-exam, marking, the CSV and the backup, and a server kill and restart. Held: each student got their own paper and sheet; "New code" kept every answer and the audit passed; the clock carried on after the restart, and sessions, tokens and grades survived it; two tabs marking one sheet merged correctly; totals with half marks and match pairs were right; question text of 1,700 characters, the sixth option (on both sheets and the CSV) and command-word blanks held; the local PIN exemption cannot be faked with X-Forwarded-For, X-Real-IP, Forwarded or Host headers (the Docker image runs uvicorn with `--no-proxy-headers`).
- **Fixed (major):** round 34's yes/no fix only covered "Yes, next question." with a full stop. "yes next", "Yes, finish", "ஆம் அடுத்தது" and "இல்லை அடுத்தது" still moved on without writing the answer. An option said first, then any command, is now written first, with or without punctuation.
- **Fixed (minor):** a student who spoke but never saved, or never started, was missing from the mark list. Every exam student is listed now, with "not started", "not submitted yet" or "spoke, but nothing was saved".
- **Fixed (minor):** one damaged line in the server's record of a student's words (a crash in the middle of a write) made that student unable to submit, for good. Damaged lines are skipped, and the next line starts fresh. The audit log and the text answer sheet are now written atomically, like everything else.
- **Left:** under Docker Desktop every laptop may reach the server from the same address, so 5 wrong PINs from any laptop lock the teacher's PIN checks for 5 minutes (restarting Ezhuthu clears it), and the join limits are shared too.

## Round 36 — the Tamil voice exam, driven through the real student page (deep reviewer), 1 blocker, 7 majors
Typed realistic Wispr output into the Wispr box so the echo filter and the whole student path ran. Held: no honest flow gave "Audit check FAILED" (dictate, replace, delete, clear, undo, choices, finish, auto-submit); everyday Tamil and code-mixed commands; answer-then-command without punctuation; corrections like "ஆறு இல்லை ஏழு"; fillers removed; sentences with command-like words kept as answers; negation-last "no" replies; a pending yes/no question asked again after a reload.
- **Fixed (blocker):** after "ஆக்சிஜன்" was read back with "say 'அடுத்த கேள்வி'", a student who pressed the key early got "அடுத்த கேள்வி என்று சொல்லுங்கள் அடுத்த கேள்வி" typed; the app's own instruction was kept (it followed a read-back of the student's words) and replaced the right answer. Now an echo after a read-back is removed unless it is the start of one of the student's own sentences (they are starting it again); the student is told which words were removed.
- **Fixed (major):** the end of a read-back typed at the start of the next sentence was kept, so sentences were duplicated (same fix).
- **Fixed (major):** at time-up with Wispr, the student's last sentence (still being typed while they held the key) was refused as "the exam has already ended". The app now waits 10 seconds after time is up for words in flight (the server allows 2 minutes).
- **Fixed (major):** a time warning spoken while the key was held could land in the middle of the student's sentence. Its words are now removed from anywhere in the next utterance, and the student is told. The warning also says "30 seconds" or "1 minute", not "1 minutes" with 30 seconds left.
- **Fixed (major):** many Tamil and code-mixed edit and read commands were written into the answer: "ரெண்டாவது sentence-ஐ delete பண்ணுங்க", "ரெண்டாவது லைனை மாத்துங்க", "last sentence-ஐ நீக்கிடு", "ஃபர்ஸ்ட் சென்டென்ஸ் டெலீட் பண்ணு", "இப்ப சொன்னதை நீக்கிடுங்க", "நான் எழுதியதைப் படிங்க", "என் ஆன்சரை படிங்க", "நான் எந்த கேள்வியில் இருக்கேன்", "ஐ ஆம் டன்", "தேர்வை முடிச்சிடலாம்", "ஆப்ஷன்ஸ் மறுபடியும் சொல்லுங்க". They now run (finishing still asks yes or no).
- **Fixed (major):** "முந்தைய வாக்கியத்தை நீக்கு" offered "previous question" (yes moved away; no wrote the command as text). It now deletes the last sentence. "வாக்கியம் இரண்டை நீக்கு" now works in both modes.
- **Fixed (major):** "யெஸ்" (Wispr's Tamil spelling), "கரெக்ட்" and "கேன்சல்" were never understood as yes / no, so every confirmation was asked three times.
- **Fixed (minor):** "…நடக்கும். முடிஞ்சது." wrote "முடிஞ்சது." into the answer; it now writes the answer and then asks whether to submit.
- **Left:** a bare target in edit mode ("ரெண்டாவது") is not understood; "நூறு டிகிரி" / "100" for an option "100 டிகிரி", "ட்ரூ", and English option words on a Tamil paper ask "which option?" again; spoken punctuation ("புள்ளி") is written as a word; a pending change and undo history are lost on reload; a "no no that's wrong" at the start of a long answer stays in it.

## Missing features: a case study, then built
Compared what a human scribe and invigilator handle on exam day with what Ezhuthu did. Built the four gaps: **pause and resume** an exam from the answer-papers list (the server stops the clock, refuses writes and never auto-submits while paused; the student hears it and, on resume, the time left and where they are); an **exam-screen record** on the answer paper (how often another window or tab came in front of a timed exam, worded as information, not an accusation); **make a copy** of any paper, the sample too; **print a question paper**, with or without the answers.

## Round 37 — a whole English and a timed Tamil exam through the real student page (deep reviewer), 0 blockers, 6 majors, 82/100
Held: every round 36 fix (echo of the app's own words, words in flight at time-up, time warnings, Tamil and code-mixed edit commands, Tamil yes/no).
- **Fixed (major):** on a choice question, "read the options again", "can you repeat it?" or "I don't know" got "which option? say one letter". Requests now come first, and a plain "I don't know" hears the question and options again.
- **Fixed (major):** "Provided the temperature stays the same, no wait, I mean provided the temperature is constant." was written as said. A restart inside a written answer now keeps only the corrected phrase, when the correction picks up a word said before it in the same sentence ("இல்ல இல்ல" too); otherwise it is kept as said, and every sentence is still read back.
- **Fixed (major):** the answer paper said "everything was spoken" even with no recordings; it now says the answers reached Ezhuthu through the student's voice input.
- **Fixed (major):** English option words on a Tamil paper ("acid" for அமிலம்), and tens as words ("தொண்ணூறு டிகிரி"), now pick the option. "Actually scratch that." now undoes the last change instead of offering to clear the whole answer.
- **Fixed (minor):** "time" with 30 seconds left said "1 minutes" (and "0 minutes" in the grace period); "இந்த கேள்வியை குறி வை" and "மறுபார்வை" now flag and review.
- **Not changed, by decision:** the teacher page has no password (the school asked for that), so anyone on the same Wi-Fi can open papers and answer sheets. The README now says so plainly instead of "answer keys stay on the server".
- **Left:** English words in Tamil script for options on a Tamil-only paper ("ஸ்டார்"); compound numbers ("நாற்பத்தைந்து"); "Stop." when the app is silent gets no reply; practice never lets the student practise a "yes"; espeak-ng Tamil in Docker sounds robotic.

## Round 38 — code review of the new features (focused reviewer), 0 blockers, 3 majors
- **Fixed (major):** "I am done" at the moment the teacher paused told the student the exam was submitted when it was not. Now nothing is closed; the submission is made when the teacher resumes.
- **Fixed (major):** time away from the screen before a pause (a power cut, a closed lid) ran on through the pause and was counted as "away". The record now stops at the pause and starts again on resume.
- **Fixed (major):** "the exam stayed on screen the whole time" claimed more than a browser can know. It now says the student's laptop reported no switch away; a switch still open at submission is accepted for 5 minutes after it.
- **Fixed (minor):** a reloaded tab knows the exam is paused, starts nothing, and hears when it resumes; words said while paused are answered with "that was not written, say it again after the teacher resumes"; option words in the other language never override a command.
- **Left:** anyone who can reach the teacher page can pause an exam (the same open-page decision as above).

## Round 39 — exam-day stability, planned from the code (deep planner, then two implementers)
- **Fixed (blocker):** a submission that never reached the server (Wi-Fi down at time-up or at "yes, submit") was announced as "Exam submitted. Your answers were saved correctly." It now says it is not submitted yet, retries every 5 seconds, says "Exam submitted" only when the server has it, and resubmits after a reload.
- **Fixed (major):** a failed save said "will save again with your next change" but nothing retried; it now retries by itself and says "Saved" when it gets through. A tab replaced by "New code" now says the exam was opened on another computer.
- **Fixed (major):** a stalled speech request could freeze every later prompt; spoken lines now give up after 12 seconds and fall back to the browser voice, and audio that never starts or ends is released.
- **Fixed (major):** "Welcome back" after a reload said nothing (or "undefined"): a prompt name was defined twice.
- **Fixed (major):** "question twenty one" went to question 20; "question seventeen", "கேள்வி பதினேழு" and option "நாற்பத்தைந்து" were not understood. Numbers in words now work up to 99 in both languages, for commands and options only.
- **Fixed (major):** one damaged file broke the whole answer-papers list, the mark list and the backup; writes were not flushed to disk.
- **Added:** the answer-papers list refreshes itself and warns when a timed exam's laptop has not been heard from for over a minute.
- **Fixed (minor):** "1 words in total".
- **Left:** English option words in Tamil script ("ஸ்டார்"); spoken punctuation; practice never practises a "yes"; undo history is lost on reload.

## Round 40 — a whole exam day, end to end (deep planner, two implementers, browser tests)
- **Added:** an end-to-end harness: 9 tests drive the real student page in headless Chrome against the real server, with no network and no keys; green three runs in a row.
- **Fixed (major, found by planning the harness):** the key pressed to wake a reloaded exam was written as an answer ("b" picked option B on a choice question).
- **Fixed (major):** "Start over" and the teacher link were reachable on a timed exam's screen; two Enters left the exam.
- **Fixed (major):** exam codes were lost when the teacher page was reloaded; a class exam's codes not used yet can now be shown and printed again.
- **Added:** a class exam stays together (its own list, summary, mark list), "Code not used yet" and "On the laptop, not started", marking paper after paper with Enter and "Next paper to mark", printing every answer paper of a class and a printable mark list.
- **Added:** practice asks yes or no once, as the exam does; the time left is said at 30, 10 and 5 minutes.
- **Left:** restoring a backup from the teacher page; English option words in Tamil script; spoken punctuation; undo history across a reload.

## Round 41 — what the finale jury will look for (jury strategist, term planner, two implementers)
A jury of Wispr leadership, AI founders and investors scores voice-first use, India relevance, a working product and originality. Planned from a scorecard of the product as it stands; only things a school would also use were built.
- **Added:** "Understood as" on the student screen, with code-mixed Tamil and English words marked, so Wispr Flow's mixed speech is seen being understood.
- **Added:** a live class view for the invigilator (question, last spoke, time left; never answer text).
- **Added:** "As heard" on the answer paper: the exact words Wispr Flow typed, wherever cleanup changed something. `replay()` now tracks utterance ids; the audit result is unchanged on every test.
- **Added:** a one-click demo stage where the answer paper appears by itself after "yes".
- **Fixed (major):** in Docker the teacher page gave student laptops a "localhost" address they cannot open. The teacher can now set and check the address; `EZHUTHU_ADDRESS` sets it for all.
- **Fixed (minor):** after submitting a timed exam there was no way back to the teacher page; "about 30%" error claim without a source removed from the README.
- **Stability:** browser tests now allow a slow page load or server start on a busy laptop; 20 browser tests green three runs in a row.
- **Left (next round):** time given back when the exam computer was off; "Open again" after a restart; help that fits the question; disk space and clean-up.

## Round 42 — rehearsing the finale demo against the real code (Opus planner, two implementers)
The planner ran every Tamil line of the finale run-sheet through the parser and timed the pre-recorded prompts.
- **Fixed (blocker):** "கார்பன் டை ஆக்சைடு, இல்ல இல்ல, ஆக்சிஜன்" ("carbon dioxide, no no, oxygen") kept the rejected word, because "இல்ல இல்ல" was read as "X is not". A clause made only of "no" words is now a correction cue.
- **Fixed (major):** an English option word typed in Tamil script ("ஆசிட்", "வாட்டர்") was not matched. "sentence-அ" and "முடிஞ்சுது" were written into the answer instead of being obeyed.
- **Fixed (major):** the practice offer and leftover speed settings carried over between demo runs. Each new demo exam now starts the same.
- **Fixed (major):** if the exam computer was off or asleep for longer than the time left, the first request after it came back auto-submitted the paper mid-exam. That time is now given back, recorded before any request is served, and the student's tab no longer submits on its own clock when it cannot reach the server.
- **Added:** "Open again" for an exam whose tab was closed; help that fits the kind of question; the how-to-answer sentence is said once per kind of question; the finish confirm says "say yes to submit, or no to keep writing".
- **Run-sheet:** corrected timings, the missing "next question" after Q2, Q3 in two separate holds, and Shift to cut a long line short.
- **Stability:** a race in the demo-stage test helper (the iframe's address was set before the frame had loaded) is fixed. There are 28 browser tests.
- **Left (next round):** disk space warning; a stronger confirm before deleting a paper still being written.

## Round 43 — hostile review of round 42 (Opus reviewer, two implementers)
- **Fixed (major):** when the server and the student run on one laptop and the lid was closed past the deadline, the tab woke, decided time was up on its own clock and submitted, while the server had just given the time back. The tab now waits for the exam computer's clock after any jump of more than 20 seconds.
- **Fixed (major):** deleting a paper still being written left the blind student hearing "Connection problem" on every sentence, with saves retried forever. The student now hears once that the exam was removed, and the teacher's confirm is stronger, with a ticked box needed.
- **Fixed (minor):** an old tab after "Open again" said it could not reach the exam computer; it now says the exam was opened on another computer. The answer paper's "computer was off" line lists each gap when there were several, instead of one long span.
- **Added:** a low disk-space warning on the teacher page.
- **Not changed, by decision:** "வேலை முடிஞ்சுது" still leads to the finish confirm (finishing is always confirmed), and the help lines do not depend on the input mode, because Chrome speech is the fallback only.
- **Tests:** 1155 unit tests and 38 browser tests, green in three full runs; one load-related failure of an older test during a concurrent browser check passed 5 of 5 on its own.

## Round 44 — final walk through the finale script before the freeze (Opus reviewer)
Every scripted line and its likely Flow spellings were run through the real endpoints, with and without Groq. There were no code blockers.
- **Fixed (major):** "delete" typed by Flow as டெலிட் / டிலிட் (short இ) was written into the answer when Groq was slow or unreachable, and "நீக்காதிங்க" was not understood as "don't delete". Both now work with the built-in rules. "ஏசிட்" now matches "acid".
- **Fixed (minor):** the demo stage told the presenter to press a key after clicking. The click already starts the exam, and the extra key cut the welcome short.
- **Checked, no change:** the wake guard and the heartbeat cannot act during a 3-minute demo of a 20-minute exam; the demo stage restarts and reloads cleanly.
- **Setup, not code:** the demo laptop has about 3 GB free, close to the 2 GB low-space banner. The run-sheet now asks for 10 GB free and a check of `/api/storage` on the morning of the finale.

## Load and long-exam test (10 Dec, Sonnet engineer)
`tools/load_test.py` starts a real server and drives it the way the student and teacher pages do (it shows `--help`).
- **A whole class:** 30 students joined with codes and wrote for 5 minutes in Tamil and English, with recordings, while a teacher page refreshed. There were 5,129 requests, none failed, and every endpoint's p95 was under 100 ms. All 30 papers were verified, with correct answers, sheets and mark list. Disk use was about 1.9 MB per student, almost all of it recordings. The server stayed at about 66 MB of memory.
- **A long exam:** one student wrote 60 sentences in one answer and 24 in another, with deletes, changes, undo and 125 recordings. The answers came out exactly right, and the audit passed. Response time did not grow with answer length (a save went from 6 to 9 ms).
- **Found (setup, not code):** the project folder on the iCloud-synced Desktop stalls reads, and with the disk nearly full the pre-recorded prompts had been moved to iCloud. The finale run-sheet now says to run from a clone outside iCloud.
- **Limits:** loopback only, with no Wi-Fi latency, and on one machine.

## Round 45 — refining what exists (Opus reviewer, two implementers)
The owner asked for improvements to the current features and fixes only.
- **Fixed (major, data loss):** a mark typed and followed at once by "Back to answer papers" or "Next paper to mark" could be lost when navigation cancelled its save. Closing the tab lost it silently. Marks are now saved before leaving (`keepalive`), a failed save keeps the teacher on the paper, and leaving with an unsaved mark asks first.
- **Fixed (major):** reopening a submitted exam told the blind student "Welcome back… continue from where you stopped" and read question 1. It now says the exam is already over, and starts no microphone.
- **Fixed (minor):**
  - an old tab after "Open again" or a delete no longer says time warnings;
  - the answer-papers list and live view no longer look current when the server stops answering;
  - a failed list reload after a delete no longer says "Not deleted".
- **Usability:**
  - every confirm dialog is announced with its title and text by screen readers;
  - paper buttons and recordings on the answer paper name what they belong to;
  - pasting a perfect paper no longer says that something still needs attention, and "1 questions" now reads "1 question";
  - the answer-papers list no longer scrolls sideways on a 1366×768 laptop (measured: 1177 → 1130 px).
- **Tests:** new browser tests for building, pasting, copying and printing a paper, the backup, leaving a paper, the stale list and a reopened exam. That makes 1175 unit and 53 browser tests, green three runs in a row.
- **Not changed, by decision:** help lines for the voice input mode, which no screen can start; "வேலை முடிஞ்சுது", which is always confirmed and sits next to the demo lines.

## Round 46 — a blind teacher, and a check anyone can run (Opus planner, two implementers)
- **Read this paper aloud** on every answer paper: intro, audit status, each question, answer and "Heard" words in the exam's language, optional recordings; Stop, Esc, Next question; never autoplays. Question headings and language tags for screen readers. Print pages unchanged.
- **`tools/verify_backup.py`:** re-checks a backup ZIP or sessions folder offline (rebuild, stored verdict, no word added, recordings present). A corpus of 67 genuine Tamil and English lines all pass; five kinds of tampering are named in plain words.
- **`tools/preflight.py`:** the morning-of-exam check (server, folder outside iCloud, prompts on this Mac, free space, voice, Groq key, clean data, speech time).
- **Fixed (minor, found in the lead's browser check):** the answer paper's header text inherited the student screen's light ink, so "Every other paper in this exam is marked." and the reading status were nearly invisible on the paper background. Now dark.
- **Tests:** 1282 unit, 59 browser tests, green three runs in a row.
- **Rejected:** a summary page (duplicates the mark list and cover), live impact counters, a hash "seal" with no outside anchor, a voice-driven teacher page, reading the paper on the student screen after submitting (changes the demo's end).

## Round 47 — whole-product review from three seats (Opus reviewer, two implementers)
- **Fixed (major, loses an answer):** Flow types ordinals as digits with a joined Tamil ending ("கேள்வி 3-க்கு போங்க", "2-வது sentence-ஐ delete பண்ணுங்க"). Without Groq these were not commands, and on a blank question the line was written over the student's answer. Now classified as commands; stored text is unchanged. Over 1,088 existing test strings, only one output changed (intended).
- **Fixed (major UX):** a natural Tamil "yes, submit" ("ஆமாம், சப்மிட் பண்ணுங்க", "ஆமாம் மேடம்") made the app repeat the 11-second finish question. Finish-only; question forms still ask again.
- **Fixed (minor):** dashes around a spoken correction in a blank ("dioxide—no wait—oxygen") ended up in the answer.
- **Stage:** the sticky marking help on the narrow demo pane is 71 px instead of 107 px.
- **Run sheet:** Q&A 4 corrected — the code has an optional hook for Wispr's invite-only API (never used or tested; we have no access); it had said there was none. Scroll step at 2:28, restart with clean data after the practice exam, check how Flow types ordinals.
- **Teacher seat:** no new bug worth the risk.
- **Tests:** 1341 unit and 62 browser tests, green three runs in a row. Checked live in the preview: "கேள்வி 3-க்கு போங்க" moves and keeps Q1; "ஆமாம், சப்மிட் பண்ணுங்க." submits on the first reply.

## Round 48 — the English-medium seat, the English fallback, exam-day robustness (Opus reviewer, two implementers)
- **Fixed (major, loses an answer):** a polite word before a command ("Kindly go to the next question.", "Just…", "Ma'am…", "I'd like to go to the next question.") was written as the answer, replacing a blank's answer with "Kindly.".
- **Fixed (major UX):** a trailing "thank you" made commands answer text ("Next question. Thank you.", "I'm done. Thank you."), and "Yes, thank you." repeated the finish question.
- **Fixed (major, a paper could never be submitted):** a dictation over about 3,900 characters, or an unpunctuated Tamil sentence over 3,000, was accepted and read back, but every later save then failed. The save limits now match what one utterance may hold.
- **Added:** common Indian-English command forms; Flow's line breaks become sentence breaks. Lead's amendment: a bare "Finished."/"Completed." stays an answer.
- **Fallback A** (the English demo) is now covered by a browser test on the demo stage; the run sheet says to switch Flow to English first.
- **Corpus diff:** over 2,697 strings (every test literal, the run sheet and the video script), no run-sheet or script line changed.
- **Tests:** 1427 unit and 67 browser tests, green three runs in a row. Checked live in the preview.

## Round 49 — Test this computer, upload a question paper, stability (Opus planner, two implementers)
- **Added: Test this computer** (speakers, Wispr Flow and its language, microphone, connection; starts no exam). The lead added a way past "I did not hear it", and replaced a side-stripe accent with a full border.
- **Added: upload a .docx, text PDF or .txt question paper** into the paper form (pypdf 6.19.0, pure Python, in a subprocess with a time limit). Legacy Tamil fonts, scans and pictures are refused honestly; no OCR and no font converter, by decision.
- **Fixed (paste and upload):** options written two to a line ("(a) acid (b) base") gave three options with "salt (d) water" as one. Old against new parsing over all 3,035 test strings: only the new two-column cases changed.
- **Found (documented, not changed):** class laptops opened over the Wi-Fi keep no recordings (Chrome allows the microphone only on localhost or https). The check page says so, with the fix.
- **Load test (round 48 code, scratch clone):** 30 students for 5 minutes, 5,128 requests, 0 failed, slowest endpoint p95 0.49 s, server memory at most 69 MB; long exam: every edited answer exact, 125 of 125 recordings on disk.
- **Regression probes of round 48:** pass.

## Round 50 — hostile review of round 49 (Opus reviewer, two implementers)
- **Fixed (major, server):** a 578-byte .docx with a huge roman-numeral list start kept a CPU core busy for hours inside the exam server. List starts are clamped and huge numbers are written as digits; the file now reads in about 1 ms.
- **Fixed (major, honesty):** "Test this computer" said "Ready for the exam" when Wispr Flow was skipped and the microphone was blocked or unavailable (no voice input at all). It now says Fix and why.
- **Fixed (major, honesty):** copy-protected PDFs (AES, no password needed to open) were called "locked with a password". They now get their own message; no new dependency.
- **Fixed (major, import, also paste):** options labelled (i)/(ii), 1)/2) or a./b. two to a line lost options, put marks into the question text, or added a question not on the paper. Old against new parsing over 3,114 test strings in both languages: 0 changes outside the new layout cases.
- **Fixed (minor):** a damaged or zip-encrypted .docx gave HTTP 500; a tracked move in Word duplicated a question; a microphone permission granted after the 20-second wait stayed on and the page called it "blocked".
- **Checked fine:** the PDF subprocess timeout and caps, zip and XML bombs, XXE, the 16 MB body cap, the check page never creating a session.
- Every reviewer reproduction was re-run against the fixed code.

## Round 51 — hostile review of round 50 and the exam path (Opus reviewer, two implementers)
- **Fixed (major, loses an answer):** on a blank question, "Right next question" or "காலை அடுத்த கேள்வி" wrote "Right next" and repeated the question; it now writes "Right" and moves on. "காலை கேள்வி 3-க்கு போங்க" writes "காலை", not "காலை கேள்வி".
- ~~Fixed: on a blank question, "Right. Next question." moved on without writing "Right".~~ Reverted in round 52: it let "Thank you. Next question." overwrite a filled blank.
- **Fixed (major, loses an answer):** English answers ending "…in the previous question", "Same as the previous question." were cut and the app navigated away. "Go to the previous question" and "Oxygen. Previous question." still navigate.
- **Fixed (major, round 50 regression):** a numbered maths question after (a)/(b) options ("3) Evaluate 2 × (1 + 4)") was swallowed into the options.
- **Fixed (major, honesty):** on "Test this computer", a microphone that could not start (another app using it) counted as working.
- **Fixed (minor, import):** marks at the end of an option line ("(d) pascal (1)") are the question's marks; a line that only looks like an option ("A. P. J. Abdul Kalam…") is kept in the question text instead of being dropped.
- **Guards:** /api/intent over 3,053 strings (every test literal, every quoted run-sheet and video-script line) × 4 question types × 2 languages: only the 3 bug inputs changed. import_pasted over every test literal: only the bug cases changed.

## Round 52 — regression review of round 51 (Opus reviewer, one implementer)
- **Reverted (blocker, round 51 regression):** on a blank question, chatter before a command ("Thank you. Next question.", "ஓகே. அடுத்த கேள்வி.", "Got it. Next question.") replaced an answer the student had already given. Chatter before a command is again never written, as in round 50. Trade-off, by decision: "Right. Next question." does not write "Right"; the student says "Right" on its own instead.
- **Fixed (major, round 51 regression):** options ending in + or − (ions "Na+ … Cl-", blood groups "AB+ … O-", grades) were merged into one option.
- **Fixed (major, round 51 regression):** marks were cut out of real option text ("(d) Both (1) and (2)", "(d) f(4)").
- **Fixed (minor):** a question's marks on the first line before "i) … ii) …" items are kept; "i) Fill in the blanks" stays a section heading.
- **Guards against round 50 (c7b247f):** /api/intent over 28,192 cases: 44 texts differ, all intended round 51 improvements, and no chatter lead remains. import_pasted: every difference is an intended improvement; the ion, blood-group and f(4) cases match round 50 exactly.

## Round 53 — the printable setup guide and a stability campaign (Opus planner, six implementers)
Owner's request: "make it rigid; all sorts of testing; it shouldn't break."
- **Added: printable teacher setup guide** (`/static/guide.html`, 2 A4 pages, linked from the teacher page and README). Every button name, command, port, flag and number in it is checked against the code by `tests/test_guide.py`.
- **Added permanent guards:**
  - `tools/freeze_demo.py` + `tests/test_demo_freeze.py`: every finale run-sheet and video-script line (116 lines, 3,596 outputs, rules path, no keys) must keep its exact behaviour, and the 8 demo-path files are hashed.
  - `tools/guard_diff.py OLD NEW`: compares intent, cleanup and import outputs across 115,024 cases between two revisions.
- **New test kinds:** seeded property tests (cleanup, intent, audit replay, import; 5,000+ cases each, seeds 53 and 1–5), an answer-safety corpus (4,000 utterances: a student's content words are never silently dropped), API fuzzing of every route, races, 20 SIGKILL crash-and-restart runs plus damaged and full-disk files, browser chaos (offline, reloads, two tabs, slow server, 375–1366 px at 2×), a tour of every teacher button and dialog, and in-house accessibility rules on every page. Slow tests run with `EZHUTHU_SLOW=1 -m slow`.
- **Fixed (high):** a power cut while saving a Tamil answer could leave a partial record, after which that paper could never be saved again (500 on every save).
- **Fixed (major, loses an answer):** on an English multiple-choice question, "A, next" / "The answer is A next question" moved on without choosing A. Guard: 18 of 115,024 results changed, all "A" heads on choose questions.
- **Fixed:** line separators (U+2028/2029/0085) split a saved record; a lone surrogate gave 500 (now 422); a damaged setup, paper, marks, class-list, made-paper or code file gave 500 or took the lists and mark list down for everyone (now shown as damaged); a non-ASCII paper id broke the marks download; a hostile event id gave 500.
- **Fixed (teacher side):** focus returns to the button after Esc on a confirm dialog; Tamil text on the teacher page is marked `lang="ta"`; contrast on the check page and answer paper; live-view heading levels; no sideways scroll at 375 px.
- **Decided, not fixed before the freeze (each kept as a strict xfail test):** two tabs on one exam can overwrite newer answers (a version check could leave a student hearing "could not save" forever); a damaged session.json can be re-saved after submission (kept: self-heal for a student mid-exam matters more); a reload between "I am done" and "yes" forgets the submit (app.js is frozen); accessibility on the student page (frozen demo files); the three separate writes after a kill; a filler after a restart cue; three rare paste layouts.

## Round 54 — AI marking help and four deferred fixes (cloud session)
Owner's request: "make the AI features better", and deploy the product to Vercel.
- **Added: Suggest a mark** on the teacher's answer paper for short and long answers: key points found (no AI), and with a Claude or Groq key a suggested mark in halves with a reason. Teacher side only; nothing is saved until the teacher gives the mark. No demo-path file changed.
- **Fixed R53-B-1 (cleanup):** a filler right after a restart cue ("no wait, I mean um provided …") no longer keeps the first attempt.
- **Fixed R53-B-3/4/5 (paper import):** digit options one per line under a "1." question; "(1)" or "(2)" inside an option ("Both (1) and (2)"), two to a line or inline; a trailing "(2)" after "and" stays in the option instead of becoming marks. Sub-questions ("1) What is …?") stay questions.
- **Guard against round 53 (886b2e4):** 30 of 115,500 results changed: 1 cleanup (the B-1 case) and 29 import results, all the bracketed-digit or digit-option layouts above. /api/intent: no change. Demo freeze tests pass.
- **Tests:** 1722 unit tests pass (3 strict xfails left: C2, C3, C4). The browser tests were not run in this round: the cloud machine cannot download a browser.


## Round 55 — talk mode and spoken results (cloud session)
Owner's request: "a few impressive features which properly integrate with the entire application". Both are behind switches that are off by default, so the finale demo path is unchanged.
- **Added: talk mode** (`EZHUTHU_TALK=1`, `app/talk.py`, `static/talk.js`): during the exam the student asks about the paper, their own answers, the marks and the time, and hears the answer in Tamil or English. "Is it correct?" and "What's the answer?" are refused. With a Groq key, other questions about the exam go to a model that sees no answer key, and every reply passes a server-side guard. The teacher sees the counts in the list and live view, and every question and reply on the answer paper.
- **Added: spoken results** (`EZHUTHU_RESULTS=1`, `app/results.py`, `/results`): the teacher adds a note and releases a marked paper; the student hears the total, the note and each answer with its mark, using a results code.
- **No demo-path file changed:** app.js, prompts_ta.js, voice.js, recorder.js, demo.js, index.html, demo.html and style.css are byte-identical; `tools/freeze_demo.py --check` gives 0 differences. Guard against round 54 (a56969d), switches off: 0 of 5,788 results changed.
- **Tests:** 1775 unit tests pass (53 new in `test_r55_talk.py` and `test_r55_results.py`). The browser tests were not run in this round: the cloud machine cannot download a browser.

### Round 55b — how the voices say "Ezhuthu"
- Report: the English welcome sounded like "Welcome to Isvadur". English voices read "Ezhuthu" by its letters.
- Fix: the voices get the spoken spelling "Eh-zhoo-thoo" (changed to "Eh-loo-thoo" in 55c); the text on screen is unchanged. Browser side: `static/say_as.js`, which wraps `SpeechSynthesisUtterance` and is loaded by the server before the page's own scripts (index and results) or imported first (check, results, sheet read). Server side: `tts.say_as()` in `/api/tts`; a respelled line skips the pre-made file, which still has the old sound.
- No frozen demo file changed: `freeze_demo --check` 0 differences, `guard_diff fa7598b` 0 of 5788 changed, freeze and run-sheet tests 53 passed, unit suite 1780 passed. Tests: `tests/test_r55_say_as.py` (5, one runs say_as.js in node).
- To change the sound, edit the one spelling in both `static/say_as.js` and `app/tts.py`.

### Round 55c — the finale build
- Deva: "Make this as the finale demo." Talk mode and spoken results are now **on by default** (`EZHUTHU_TALK=0` / `EZHUTHU_RESULTS=0` turn them off). New demo moments are in `docs/finale_demo.md`.
- Talk: "What did I choose for question 2" without the "?" went to question 2, and "2-வது கேள்விக்கு நான் என்ன பதில் சொன்னேன்?" did too; both now read back the student's own answer and stay on the question. "Is it correct" and "இது சரியா" without the "?" are refused like the asked forms (only in short, exact shapes that answer text does not have).
- Live bugs from Deva: (1) the name still sounded like "Yesvadhur"; (2) choosing Tamil still read in English. Cause of (2): Vercel has no speech engine, so the page was told "browser" and never used the 298 pre-made natural Tamil lines; with no Tamil browser voice, every line fell back to its English gloss. Fix: `tts.mode()` reports "prebaked" there, so the fixed lines play the natural voices; a line without pre-made audio gets a 404 (that line only goes to the browser) instead of a 204 (which switches the server's audio off for good, in frozen voice.js). For (1): the spelling is now "Eh-loo-thoo", plain English syllables a browser voice cannot misread, and `say_as.js` now loads after the import map (a module script before the import map can make Chrome ignore the map).
- `tests/test_r55_finale.py`: every frozen demo line gets the same reply in a started exam with talk on as with talk off (both languages, all four question types); the new lines are answered with and without "?".

## Round 56 — the exam list and a proper start (cloud session)
Owner's requests: "A teacher should be creating an exam, and whatever is created, it should show for the student";
"the starting of the examination is very blunt"; "test them thoroughly, back and forth, iteratively".
- **Added:** teacher exam list (`/api/exams`, *Exam list* choice and panel on the teacher page), student `/exams`,
  five-step start (pick, check in, sound check, instructions, start), lobby stages on the answer-papers list.
- **Frozen demo files untouched:** `freeze_demo --check` 0 differences; `guard_diff 8e09edc` 0 of 5,788 changed;
  the exam page is started through `static/handoff.js`, injected by the server only on `/?session=` pages and only
  when the lobby set a two-minute flag for that session.
- **Tested:** 1808 unit tests pass (12 new in `test_r56_exams.py`), `lobby_unit.mjs` 301 checks, both pages in
  jsdom against a live server (Tamil and English runs, key presses, taps, empty list, closed exam, repeated names).
- **Fixed during testing:** Tamil ordinals, apostrophes in "I'm ready" / "let's start", an instruction command the
  exam did not understand, check-in reply for a name not on the list, doubled full stop, Windows key hint.
- **Open:** real-browser and voice run on the Mac; prebake the new lobby lines for Vercel; on Vercel the list lives
  in /tmp per instance, so a published exam can be missing on another instance.

## Round 57 — the printable answer sheet with name and roll number (cloud session)
- **Added:** per-student printable answer sheet (`/print/answer-paper/{id}`), *Download* on each answer-papers row,
  a name / roll number / class / date box on every answer paper, an optional *Roll number* box for one student, roll
  numbers read from class lists (`lobby.split_roll`).
- **Frozen demo files untouched:** `freeze_demo --check` 0 differences; `guard_diff 22a5df3` 0 of 5,788 changed.
- **Tested:** 1843 unit tests pass (36 new); one timing check in `test_prop_intent.py` (0.5 s per call) failed once
  while the whole suite ran and passed on its own; the intent code did not change.
- **Open:** check a real Save as PDF on the Mac, in Tamil and English.
