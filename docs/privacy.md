# privacy design note + DPIA

not legal advice, it's a uni exercise. all data in the project is fictional but i treat it as real.

## 1. personal data map

| where | what personal data | notes |
| --- | --- | --- |
| `SE16_PTYMST.txt` (party master) | contact names, NRIC numbers, mobile phones, emails, addresses, company reg no. some "companies" are sole props named after a person (e.g. "... Enterprise") | worst file. never goes to the model, not even masked |
| `LEGACY_JOB_LIST.txt` | customer name (incl. sole-prop = person's name) | |
| `Ops_Tracker.xlsx` | PIC staff names, a "Cust contact" column with name + phone, names in remarks | |
| emails `.eml` | sender/recipient names + emails, signatures with phone/HP, "Dear X", forwarded mails | staff names are personal data too |
| text PDFs | B/L notify party "Attn: name, tel", invoice "Contact name phone", bank account no., signer names, D/O driver name + **IC number** + vehicle plate | |
| scanned PDFs | same as above but inside images, plus **handwritten notes** ("pls call X 012-...") and **signatures** | |
| scanned ID card copies | full NRIC, photo, name, address | 9 pages found |
| `company_files/closed_cases` | customer contact name, phone, email in "what happened" | |
| `telegram_contacts.csv` | chat id, contact name, phone | chat id is an identifier too |
| telegram messages | whatever the customer types (can include names, phones) | |
| our own logs / audit | staff usernames | kept, needed for accountability |

## 2. privacy gateway (`src/privacy.py`)

one function `mask(text)` used everywhere before text is stored in `app.db`, indexed, logged or sent out:

- **structured fields**: party master contact, phone, email, NRIC, address, reg no. go straight into the vault as tokens. customer companies become `[CUST_P1002]` (the model doesn't need the name - data minimisation)
- **free text** (emails, remarks, messages, cases): regex for NRIC `######-##-####`, passport, email, phone (incl. Malaysian mobile without spaces), bank account, vehicle plate, address (`Lot 12, Jalan ...`). then a name dictionary built from the party master, email headers, tracker, telegram contacts (full names + first names), then patterns: `X bin/binti/a/l/a/p Y`, and cue words `Dear / Hi / Attn / Contact / Signed / Driver / officer / pls call` + capitalised words
- **OCR text**: same, plus fixes for OCR glue (e.g. "Contact" glued to a name and phone, "pls call" misread as "plscaf") and leftover fragments after a token
- **images**: images are never sent anywhere. OCR runs locally. ID card pages are detected (MyKad / Kad Pengenalan / Warganegara words) and the text is thrown away: stored as `[ID card copy withheld: not read, not indexed, not sent to any model]`. signatures and handwriting only exist as OCR text, which is masked like the rest
- **customer messages**: raw copy only in the vault (staff need to read it), masked copy in tickets and to the model

tokens are stable (same person = same token) so the model can still say "the consignee" consistently.

## 3. what the AI must never see, and the proof

never: real names, phones, emails, NRIC/passport, addresses, bank accounts, plates, ID card images or text, any image at all, the party master (masked or not), the telegram chat-to-customer list.

proof:
- `llm.chat_json` runs `privacy.leaks()` on the full prompt before every call. if anything shows up the call is blocked and the ticket goes manual
- `llm.embed` does the same before embedding
- the model output is checked again
- `eval/leaktest.py` scans the model log, the search index, tickets, audit, doc parts, emails and tracker for (a) regex hits and (b) every real value in the vault. last run: **1709 texts checked, 0 leaks, 0 ID card pages with text**
- first runs of the leak test did find 2 OCR names glued to noise and HS codes wrongly stored as passports; fixed in the gateway (see evaluation.md)

## 4. data minimisation

the draft prompt gets: job no., direction, legacy status code, cause label + party, max 12 timeline events, max 8 evidence refs, mismatch fields, D&D numbers (only if it's a D&D question), 1-4 SOP sections, 0-2 masked cases, and the masked customer message. no emails in full, no documents, no address, no customer name (token only).

## 5. cross-border transfer (incl. telegram)

| what leaves | to | why |
| --- | --- | --- |
| masked JSON (above) | OpenAI API, servers outside Malaysia (US) | write the reply text / chatbot answer |
| the approved reply text + customer's own company name | Telegram (overseas) | that's the channel the customer chose |
| reminder email | local SMTP in the demo; in real life the company mail server | contains only the ticket link |

why it's ok: after the 2024 amendment the whitelist is gone (new s.129, in force 1 Apr 2025) and transfers are allowed when the destination has a law substantially similar / adequate protection, or another basis like consent or the contract with the data subject. for OpenAI our position is that **no personal data leaves** (only tokens that can't be linked back without our vault). for Telegram it's needed to perform the service the customer asked for through that channel.

### transfer impact assessment (short)
- data: masked operational facts, no direct identifiers. re-identification needs `vault/vault.db` which never leaves the laptop/server
- recipient: API with no-training-on-API-data default, retention per provider terms (check current terms)
- risk: a token like `[CUST_P1002]` + job no. + dates could in theory be linked by someone who also has our job list -> low, they'd need our data anyway
- safeguards: masking + pre-send leak check, minimal payload, HTTPS, key in `.env` only, can switch `LLM_BASE_URL` to a local model if the risk changes
- telegram: customer chose it; we only send approved text to a verified linked chat, never IC/phones/other customers. telegram is a cloud service, chats aren't end-to-end encrypted by default, so we tell customers not to send IC numbers or documents there
- remaining risk (honest): a brand-new name typed by a customer with no cue word might pass masking and reach the model. the leak check only knows names it has seen. ticket text is short and the model has no memory, so impact is low, but it's not zero

## 6. re-identification

only on the server, only for signed-in staff: `privacy.unmask()` swaps tokens back when rendering a page (ticket, shipment lookup, chatbot answer for staff). the model output stays masked in the db. admins see tokens for customers in the chatbot (they don't need names). on send, only the customer's own company token is unmasked; any other token blocks the send.

## 7. logs, retention, deletion

| data | where | keep |
| --- | --- | --- |
| model log (masked) | `logs/masked_run_log.jsonl` | 90 days |
| traces (tokens, latency, prompt version) | `traces` table | 1 year (no content) |
| tickets (masked) + raw message in vault | app.db / vault.db | 1 year after closed, then delete vault row and keep masked ticket for stats |
| audit log | app.db | 2 years (also covers breach records) |
| OCR cache (raw text) | `vault/ocr_cache.json` | rebuilt from source, delete anytime |
| raw logs (`logs/raw_*`) | local only, gitignored | 14 days |

deletion request from a customer contact: remove their vault rows -> all their tokens show as tokens forever. not automated yet (designed only).

## 8. access control

roles on the server (see notes.md). vault folder + `.env` are `chmod 600`, outside git. pdf files only through the signed-in `/doc` route, admins can't open closed cases or shipment docs.

## 9. breach response (short)

1. contain: stop app/bot, rotate API key + bot token + SECRET_KEY, take the repo private if it's a leak there
2. assess within 24 h: what data, how many people, from audit log + logs
3. notify the Commissioner within 72 hours if it's a notifiable breach (Data Breach Notification Guideline 2025), affected people without delay (guideline says within 7 days after notifying the Commissioner) when there's significant harm
4. record everything in the breach register (keep 2 years)
5. fix + lessons learnt

(exact thresholds / when the 72 h clock starts: check the guideline text on pdp.gov.my, sources differ)

## 10. DPIA (short)

| risk | likelihood | impact | control | left |
| --- | --- | --- | --- | --- |
| personal data sent to cloud model | low | high | gateway + leak check + blocked call | low |
| ID card copy processed | medium (they're in the scans) | high | detected and dropped before storage | low |
| shipment details to wrong person on telegram | medium | high | admin verified chat link + owner check in code + approval | low |
| prompt injection in customer msg / email | medium | medium | model has no tools, can't send; injection msgs go manual; output validated | low |
| model invents cause / numbers | medium | medium | cause from rules, numbers checked against evidence, human approval | low |
| staff over-trust drafts | medium | medium | supervisor sampling, conflicts shown in red | medium |
| vault stolen from laptop | low | high | file perms only now -> encrypt at rest (todo) | medium |

## 11. human review

every reply to a customer is approved by a person (POL-02 2.1). the server refuses to send anything not approved, and approval is one-shot. manual tickets have no draft at all.

## sources (checked 7 Dec 2026)

- Personal Data Protection Act 2010 (Act 709)
- Personal Data Protection (Amendment) Act 2024 (Act A1727), in force in three stages 1 Jan, 1 Apr and 1 Jun 2025 - https://www.skrine.com/insights/alerts/december-2024/amendments-to-the-personal-data-protection-act-201
- PDPC Data Breach Notification Guideline and DPO Guideline (2025) - https://privacymatters.dlapiper.com/2025/03/malaysia-guidelines-issued-on-data-breach-notification-and-data-protection-officer-appointment/ , https://cms.law/en/sgp/legal-updates/new-guidelines-on-mandatory-breach-notifications-under-malaysia-s-personal-data-protection-act-2010
- PDPC Cross Border Personal Data Transfer Guidelines (2025) - https://www.mayerbrown.com/en/insights/publications/2025/07/from-legislative-reform-to-practical-guidance-key-amendments-to-malaysias-pdpa-and-the-launch-of-cross-border-transfer-guidelines
- company policy POL-02 v4 (customer communication and data protection)
- the official texts are on https://www.pdp.gov.my - i used law firm summaries, so double check there
