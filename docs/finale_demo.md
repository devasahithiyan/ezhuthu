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
