# freight-hold-assistant

small tool for Selat Bestari Logistics (fictional forwarder, Port Klang) that answers "why is my container held?" and "why did i get charged D&D?" from the old exports, emails and pdfs, drafts a telegram reply, and a staff member approves it before it goes out.

- Author: Zulqarnain
- Capstone 2

## Summary

**problem:** customers keep asking on telegram why their container is held and why they got charged demurrage & detention. to answer one question an ops exec digs through the legacy job system, customs status, emails, scanned pdfs and an excel tracker. it takes 30-45 min, and the answer is often guessed or inconsistent.

**full problem statement:** [see Problem below](#problem)

**what i built:** a telegram assistant that finds the job, works out the hold cause and D&D split with plain code, and drafts a reply that cites the exact SOP page. a staff member approves every reply before it goes out. anything risky goes to a human with a reason: prompt injection, another customer's shipment, an unlinked chat, or not enough evidence.

**results:**
- answer time goes from ~49 min to ~4 min of staff review
- D&D matches the bills on 58/58 jobs
- 0 privacy leaks
- 60 messages at once, 0 lost
- cost under $1/month

**demo video:** see [Demo video](#demo-video) below

https://github.com/user-attachments/assets/02b9ba26-9a4a-4c94-afb5-5ab33c8cb194



## Problem

customers and sales keep asking why a box is held / delayed / not shipped, and why they got demurrage & detention. right now an ops exec opens the job system, customs portal, permit status, shipping line emails, scanned pdfs and the excel tracker one by one and answers from memory of the SOPs. takes 30-45 min per question and the answer is often wrong or not consistent (tracker remarks are vague like "delay - pls chase").

## What it does

built and working:
- cleans the messy exports (page headers, subtotals, `1.320,00`, trailing minus, dd.mm.yyyy, `HRDU 519352 2` vs `hrdu-5193522`, cp1252, 5 different tracker sheet layouts)
- reads ~570 emails, links them to jobs by job / B/L / container no. and catches emails with the wrong job number typed (containers in the mail belong to another job)
- reads text pdfs and scanned pdfs (local OCR, tries 4 rotations), splits 3-page bundles, links each doc to its job, drops ID card pages completely
- finds document mismatches (consignee, gross weight, packages, qty) using SOP-IMP-07 v3 rules (under 1% weight or punctuation = not a mismatch). OCR typos are shown as "check the scan" not as a mismatch
- cause engine (plain code, not AI): most likely cause, responsible party, timeline, evidence refs, "not enough evidence", conflicts (e.g. tracker says permit but nothing supports it)
- D&D in code: days over free time, tiered rates, split by cause and party per POL-01. matches the legacy charges on 58/58 jobs and the carrier invoice emails on 39/39
- RAG over the current SOPs + closed cases (local embeddings + BM25), cites doc, version, section, page with a link that opens the pdf at that page. superseded versions are never indexed
- telegram bot (simulator or real telegram, same code, only base url changes) -> ticket -> draft or manual reply with reason
- staff web app: sign in, 3 roles checked on the server, approve / edit / reject, edits saved as a diff, audit log
- pending drafts count after sign-in and while working, email reminder after `REVIEW_REMINDER_MINUTES` (one per ticket, survives restart)
- staff chatbot (read only): procedures + cases with citations, ticket status / overdue within your role, quick shipment lookup
- privacy gateway: all text is masked before the model, the index or the logs see it. real names only in `vault/` for staff screens
- supervisor page: overdue, who approved what, response times, common causes (bonus bit)

designed only (not built):
- real customs portal / carrier API feeds (we only have exports)
- proper SSO / 2FA for staff, HTTPS (runs on localhost http for the demo)
- encrypting the vault db at rest (now it's just file permissions)
- a local LLM for drafting. right now the local parts are OCR + embeddings + masking, the draft uses the cloud model on masked text only

## Demo video

(paste the github user-attachments link here after uploading, see GITHUB_GUIDE step 6)

## Architecture

![Architecture](docs/architecture.png)

longer explanation in [docs/design.md](docs/design.md) and the pdf [docs/explanation.pdf](docs/explanation.pdf).

## How to run

1. prerequisites: python 3.12, docker desktop (for the legacy system + telegram simulator). ~1 GB disk for the OCR / embedding models
2. install:
   ```
   pip install -r requirements.txt
   ```
   (on old intel macs pymupdf may try to compile; `pip download pymupdf --only-binary :all:` then install the wheel)
3. settings: copy `.env.example` to `.env`, put your own `LLM_API_KEY`, a random `SECRET_KEY`. without a key it still works but drafts come from a template (no AI)
4. data: keep the given folder next to this repo as `../Capstone2_student/` (or set `EXPORTS_DIR` and `COMPANY_DIR`). nothing from it gets copied into the repo
5. start the legacy system + simulator in `Capstone2_student`: `docker compose up -d` (simulator on http://localhost:8082)
6. build everything (ocr takes ~1.5 h the first time on a laptop, cached after):
   ```
   cd src
   python ocr.py
   python manage.py setup
   ```
7. users (no default passwords, you type them):
   ```
   python manage.py create-user admin1 "Admin One" admin1@selatbestari.example admin
   python manage.py create-user sup1 "Supervisor One" sup1@selatbestari.example supervisor
   python manage.py create-user ops1 "Ops One" ops1@selatbestari.example ops
   python manage.py import-links admin1
   ```
   `import-links` links the chats in `telegram_contacts.csv` (admin action, logged). new chats are linked on the admin screen
8. start (3 terminals, all in `src/`):
   ```
   python app.py
   python bot.py
   python reminders.py
   ```
   open http://127.0.0.1:5050 , send messages from http://localhost:8082

for the demo set `REVIEW_REMINDER_MINUTES=1` so the reminder mail shows quickly.

## Example

customer (Lestari Electronics chat): "IM260097 is stuck. What do we need to do now and what documents do you need from us?"

what the system finds (masked view):
- cause: document mismatch (B/L vs invoice / packing list), party: billed to consignee, recoverable from shipper (SOP-IMP-07)
- evidence: `email 20261118_0560.eml` "Discrepancy B/L vs invoice - IM260097", B/L says "Lestari Electronics Industries Sdn Bhd" but invoice/PL/K1 say [CUST_P1021], gross weight 358.5 vs 313.3 kg (over 1%)
- timeline: 07/11 job opened, 17/11 K1 submitted, 18/11 discrepancy mail to shipper, 19/11 discharged, 19/11 "waiting for shipper to amend B/L"
- ignored: `email 20261109_0529.eml` says IM260097 but its containers belong to IM260098
- draft cites SOP-IMP-07 v3 s.6 p.3 (what to tell the customer) and s.4 p.2 (documents: amended invoice + packing list, shipper's written amendment request)

## Roles

| role | can do |
| --- | --- |
| ops executive | own + unassigned tickets, open evidence and citations, approve / edit / reject / reply, shipment lookup, chatbot |
| supervisor | all tickets incl. overdue, approve, reassign, see who approved what, audit log, stats |
| admin | users and roles, link telegram chats, upload new procedure versions (reindexes), audit log. **cannot** approve or see tickets |

checked in `need()` on every route on the server, plus csrf on every post. tested with direct requests in `eval/role_test.py` (admin posting an approve -> 403 etc).

## Procedures, cases and citations

- only `Current` rows of `PROCEDURE_REGISTER.csv` get indexed, chunked per numbered section with its page
- closed cases are masked first, then indexed, and tagged "history only". cases with "TBC / not recorded" are flagged incomplete, "Supervisor note: do not repeat" flagged bad practice and never used for drafts
- search = local multilingual embeddings + BM25, fused by rank. under the threshold it says "No matching procedure or case."
- compared with plain keyword search on 24 own questions (english + malay):

| Method | Top-1 correct section | Top-3 correct section | says "no match" when nothing fits |
| --- | --- | --- | --- |
| keyword (BM25) | 10/21 (48%) | 15/21 (71%) | 0/2 |
| vector only | 11/21 (52%) | 15/21 (71%) | 2/2 |
| hybrid (used) | 13/21 (62%) | 17/21 (81%) | 2/2 |

for drafts we don't trust search alone: the cause engine already knows the SOP code, so the "what to tell the customer" and "documents required" sections of that exact SOP are pulled in directly.

## Privacy and PDPA

short version: masking happens on our laptop before anything is stored in the main db, indexed, logged or sent to the model. ID card pages are dropped (not read, not indexed, never sent). the model never gets names, phones, emails, IC numbers, images or the party master. the only thing leaving Malaysia is masked JSON to OpenAI, plus the approved reply to Telegram (also overseas). leak test: 0 leaks in 1709 stored texts/model calls.

details, data map, DPIA, transfer assessment, breach plan: [docs/privacy.md](docs/privacy.md)

## Security, load and AI harness

see [docs/notes.md](docs/notes.md). in short: hashed passwords, server side roles, csrf, login rate limit, secrets only in `.env`, pdf upload checked by magic bytes + opened before saving, audit log of who asked / approved / sent. bot uses a sqlite queue, telegram `update_id` is unique so no duplicate tickets, send is guarded so a reply goes out once. 60 messages in 1.4 s -> 60 tickets, 0 lost, 0 duplicates. model calls have timeout, 3 retries, cache, circuit breaker and a template fallback.

## Time saved

| Step | Before (minutes) | After (minutes) |
| --- | --- | --- |
| find the job from job/B-L/container, open legacy screens | 3 | 0 (auto) |
| check customs status / K1 / permit | 6 | 0 (auto, from SE16 + emails) |
| search mailbox for carrier / customs / customer mails | 10 | 0 (auto) |
| open scanned docs, compare B/L vs invoice vs PL | 8 | 0 (auto, mismatches listed) |
| read excel tracker remark, ask colleague | 4 | 0 (auto, shown with conflicts) |
| D&D: count days, look up tariff, split by cause | 8 | 0 (auto, in code) |
| look up the SOP / what to tell customer | 5 | 0 (cited in draft) |
| write the reply | 5 | 0.1 (draft ready, measured 0.1-3 s without model, ~5-10 s with model) |
| staff reviews evidence + citations, edits, approves | 0 | 4 |
| **Total** | **49** | **~4** |

Time saved: ~45 minutes per question (~92 %). assumptions: experienced ops exec, all systems open already, one container, no phone calls. the "after" system time is measured (`eval/timing.py`); the 4 min review is my estimate from clicking through the ticket screen myself - should be re-timed with real staff. details in [docs/time_saved.md](docs/time_saved.md).

## Cost estimate

model gpt-6-luna, $0.10 / 1M input, $0.50 / 1M output (price from OpenAI pricing page via aggregators, checked 7 Dec 2026, recheck before use). embeddings + OCR are local = $0.
around 1,200 tokens in / 220 out per draft and 740 in / 180 out per chatbot question -> about $0.0002 per customer message, ~$0.03 per day at 150 messages + 60 staff questions, under $1/month. see [docs/cost.md](docs/cost.md) (measured numbers get filled by `eval/cost.py` once the key is in).

## Evaluation

own test set of 38 hand labelled jobs (15 hard ones) + 15 messages, kept apart from the 10 jobs i used while building. results now: cause 38/38, party 38/38, D&D 58/58 vs billing and 39/39 vs carrier invoices, mismatches recall 4/5, message routing 15/15, 0 privacy leaks. honest note: i labelled after building the rules so this is optimistic, the live demo with unseen questions is the real test. errors + what i changed in [docs/evaluation.md](docs/evaluation.md).

## Assumptions, risks and limits

- today is 20 Nov 2026 (`TODAY` setting). D&D for boxes not returned yet is counted to today and marked "still running"
- free time counts from discharge (import) / empty pick-up (export), days = return date minus start date minus free days. matches every bill in the data
- POL-01: days caused by a hold = min(chargeable days, hold days). holds are taken in date order. days not covered by any hold are shown as "not determined - staff to check", never given to a party by guess
- "complaints about money" (POL-02 5.1) = disputes, waiver/refund asks, legal threats -> manual. a normal "why is my D&D so high" gets a draft, still approved by a person
- company-booked vs consignee-booked haulier is not in the data, so the party text says both options
- tariff in REF csv = TAR-01 v3. port storage for rolled boxes is in the tariff but no loading dates in data, so not calculated
- **don't trust the answer when**: it says "not enough evidence", there's a conflict box, the evidence is only an ops tracker remark, the doc is a low confidence scan, or D&D says "still running"

## Improvement plan

my prototype:
- weak spots: cause rules are keyword based, a new email wording can be missed. OCR of bad scans still misses fields (IM260005 packing list unreadable). name masking is dictionary + patterns, a brand new name in free text with no "Dear/Contact" cue could slip (the leak check before each model call blocks it, but then the ticket goes manual)
- next: add a small local model (e.g. via ollama) to classify unknown emails into the cause list, keep rules as the check. encrypt the vault. https + 2FA. retrain thresholds on more labelled jobs

company way of working (the bigger win honestly):
- make "hold reason" a dropdown in the job system with date from/to, instead of free text in excel. then half of this tool is not needed
- carriers and customs notices into one shared mailbox with the job number in the subject (enforce `IM26xxxx` format)
- stop putting phone numbers / IC copies in scans and email signatures to customers. use the party id
- one excel tracker layout, or better kill the tracker

plan:
1. (month 1) hold-reason field + subject line rule. effort small, cost ~nothing, ops team + supervisor have to change habits. risk: people skip it -> make it required before status change
2. (month 2-3) run this tool in shadow mode, supervisors compare drafts vs what staff sent. ~2 weeks of one person reviewing
3. (month 4) go live on telegram for linked customers only, keep human approval forever for money / disputes
4. later: carrier EDI / customs API instead of email parsing
risks: wrong cause sent to customer (mitigated by approval), staff rubber-stamping drafts (supervisor samples 10%/week), cloud model terms change (template fallback exists, could switch to local model)

## License

MIT, see [LICENSE](LICENSE).
