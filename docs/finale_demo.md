# Finale demo: the new moments (round 55c)

This build is the finale build. Talk mode and spoken results are **on by default** (set `EZHUTHU_TALK=0` or
`EZHUTHU_RESULTS=0` to turn one off). The voices now say the name as "Eh-loo-thoo"; the screen still shows "Ezhuthu".

Everything in the existing run sheet (`finale_run_sheet.md`) and video script (`demo_video_script.md`) stays as it
is and behaves exactly as before: `tests/test_r55_finale.py` runs every one of those lines in a live exam with talk
mode on and off, and the replies are the same. The lines below are **added**; they are in the freeze guard too
(`tools/freeze_demo.py`, source `docs/finale_demo.md`).

## Before you start
- Pull the `product` branch on the demo laptop. No `.env` change is needed for the two new features.
- A Groq key is not needed for any line below: they are all answered by the rules, offline.
- Say each question **as a question**. Wispr Flow usually adds the "?"; the lines below also work without it.
- While any exam is open on the **exam list** (round 56), the home page `/` opens the exam list instead of the
  start screen. For the run sheet as written, close or remove every listed exam first (teacher page, Start an exam,
  *Exam list* panel), or use the demo stage `/static/demo.html`, which never goes to the list.

## Moment 0 (optional, before the run sheet): the teacher's exam list and a proper start
1. Teacher page, **Start an exam**: pick the paper and the language, then under *Who writes it* choose **Exam list**.
   Names are optional (one per line; a roll number in front, like "12 Kavin", lets the student say the number).
   Press **Publish to the exam list** and confirm. Publish a second exam in the other language if you want to show
   that each exam keeps its own language.
2. On the student laptop open `/exams` (or `/`). The student hears only the open exams, numbered: one language if
   all exams share it, otherwise each exam read in its own language.
3. The five steps, all by voice (the screen shows *Step N of 5*):
   1. **Pick:** say the number ("one", "ஒன்று", "the second one", "இரண்டாவது") or press the number key.
   2. **Check in:** say the roll number ("roll number 12"); the app says "Roll number 12. Is that right?" and the student says yes.
   3. **Sound check:** say anything; the app reads back what it heard; yes moves on, no tries again.
   4. **Instructions:** title, number of questions, total marks, time, and five commands that work in the exam.
   5. **Start:** say "start" / "தொடங்கு" (or Enter), hear 3, 2, 1, and the exam opens already started, with no
      practice round. From here the exam is the usual one.
4. On the teacher page the student's row under **Answer papers** goes *Checked in*, then *Ready, waiting to start*,
   then *Starting the exam*, then the usual live status. The *Exam list* panel counts who has checked in.

What to tell the judges: the teacher decides which exams exist and in which language; the student never sees a
menu, and the exam starts the way a real exam hall starts, with a name check, a sound check and the rules read out.

## Moment A: the student asks the app (after "Read my answer", before "I am done")
Say the lines on question 3 (State Ohm's law), after the answer has been read back.

| Tamil run | English run | What the app says |
|---|---|---|
| நான் 2-க்கு என்ன தேர்ந்தெடுத்தேன்? | What did I choose for question 2? | Reads back the student's own choice: option A, acid. The student stays on question 3. |
| இது சரியா? | Is it correct? | Politely refuses: it can't say whether an answer is right; the teacher marks it after the exam. The answer is not changed. |
| எத்தனை கேள்வி மீதி இருக்கு? | How many questions are left? | How many are answered and which are still open (question 4). |

What to tell the judges: the student can ask about their own exam in their own words, in Tamil or English, but the
app never says whether an answer is right and never helps with one. The teacher sees each question and reply on the
answer paper.

## Moment B: spoken results (after "I am done" / "ஆமாம்")
1. On the teacher page, open the submitted answer paper. Question 3 is the only one left to mark (question 4 has no
   answer). Type a mark in **Marks given** and press Enter; it saves at once. With a Groq key you can press
   **Suggest a mark** and then **Give** instead (the suggestion needs the internet; typing a mark does not).
2. In **Spoken results for the student**, type a short note, for example "Good work on Ohm's law." /
   "ஓம் விதி நன்றாக எழுதினீர்கள்.", and press **Release the results**.
   An 8-character results code appears on the paper.
3. Open `/results`, type the code, press Enter. The student hears the total, the teacher's note, then each question
   with their own answer and mark. Space pauses, the arrow keys move, R starts again.

What to tell the judges: the loop closes. A blind student wrote the exam without a scribe, and now hears their own
marks and the teacher's words without anyone reading the paper to them.

## If something goes wrong
- A question gets written into the answer: say "Delete the last sentence" (or the Tamil delete line), as in the run sheet.
- To demo without the new features: start the server with `EZHUTHU_TALK=0 EZHUTHU_RESULTS=0`, or untick talk mode
  for one exam under *More options* on the teacher page.
- Live site: Vercel Instant Rollback to the previous production deployment.
