# design

## who asks, who answers

- **customers** (importers / exporters) ask on telegram: why held, why late, why D&D, what do you need from me
- **sales** ask the same thing internally (they use the staff chatbot / shipment lookup)
- **ops executive** answers: checks the draft + evidence, edits, approves
- **supervisor** watches overdue drafts, approves too, reassigns, looks at who approved what
- **admin** manages users, links telegram chats to customers, uploads new SOP versions. can't approve replies (separation of duties)

## flow

1. customer sends a telegram message -> `bot.py` polls `getUpdates`, saves a ticket (status New). raw text goes to the vault, masked text to the main db
2. a worker picks the ticket (sqlite queue, one worker per ticket)
3. checks in code, in this order: chat linked? message tries to instruct the system? asks for personal data? money dispute / waiver / legal? too many msgs per minute? any job/B-L/container in the text? does that job belong to the linked customer?
   any "no" -> **Manual reply needed** with the reason, no draft
4. `evidence.analyze(job)` builds cause, party, timeline, evidence, conflicts, D&D
5. not enough evidence -> manual (we don't guess)
6. RAG gets the SOP sections for that cause (+ POL-01 for D&D) and similar closed cases (history only)
7. masked JSON -> LLM -> JSON draft. checked: citations exist, a procedure is cited, no other people's tokens, no promises, every number in the reply exists in the evidence. fails -> retry, then template draft from code
8. **Pending review**, assigned to the ops exec with the fewest pending
9. staff approve / edit / reject. on approve the server unmasks only the customer's own company token, sends once, status **Sent**. edits are saved as a diff
10. still pending after N minutes -> one reminder email (link only) to reviewer + supervisors

statuses: New, Processing, Pending review, Manual reply needed, Approved, Sent, Rejected, Closed.

## what is AI, what is code, what is human

| part | who | why |
| --- | --- | --- |
| cleaning files, linking job/B-L/container | code | deterministic, testable |
| OCR of scans | local OCR model (RapidOCR) | needs ML, and the scans have IC copies so it must stay local |
| masking personal data | code (regex + dictionary from the party master/emails/tracker) | must be predictable and provable, can't let a model decide |
| cause + party + timeline | code (rules + weights) | the README says don't invent reasons. rules give the same answer every time and each one points to a source |
| D&D maths + split | code | required by the brief and POL-01 2.4 |
| finding the right SOP section / similar case | local embeddings + keyword (RAG) | wording varies, english + malay |
| writing a friendly reply in the customer's language | cloud LLM | this is where a model is actually better than a template |
| staff chatbot answer from sources | cloud LLM | summarise + cite |
| deciding to send | human, always | POL-02 2.1, and the model can be wrong |

## data linking

- key = job no. (`IM26xxxx` / `EX26xxxx`)
- B/L no. -> job from the job list. container no. -> job from the container list (after normalising `HRDU 519352 2`, `hrdu-5193522` -> `HRDU5193522`)
- emails: job no. in subject/body, else B/L, else container. if an email says job X but its containers belong to job Y -> the link is dropped and shown as a conflict (happens ~20 times in the data, typos)
- vessel delay notices: linked by vessel name + ETA within 21 days. terminal congestion advisories: linked to import boxes sitting in that terminal on that date. both count less than job specific mails
- documents: B/L no. in the text, else container, else permit no. (PRMMST), else job no. in the file name, else the invoice ref through the packing list. pages of the same scanned bundle share the job
- tracker sheets: header row found per sheet, columns mapped by name (5 different layouts)
- customer party: job list name (cut at 22 chars) matched to the party master by prefix

## assumptions

see README "assumptions". the main ones: today = 20/11/2026, D&D formula matches every bill, unknown remaining days are not blamed on anyone, haulier booking owner unknown.

## files

```
src/config.py      settings from .env
src/db.py          sqlite, one connection per thread
src/privacy.py     the gateway (mask / unmask / leak check)
src/ingest.py      exports, tracker, emails -> app.db
src/ocr.py         text or OCR per page, cached in vault/
src/docs.py        bundle split, doc type, fields, links, mismatches
src/evidence.py    cause engine, timeline, conflicts
src/dd.py          D&D maths
src/rag.py         index + search (vector, keyword, hybrid)
src/llm.py         model calls: gateway check, cache, retry, trace, embeddings
src/agent.py       ticket intake + processing
src/bot.py         telegram polling + workers
src/reminders.py   reminder mails
src/chatbot.py     staff chatbot
src/app.py         web app
src/manage.py      setup, users, chat links
prompts/           versioned prompts (draft_v1, chat_v1)
eval/              test set + scripts
```
