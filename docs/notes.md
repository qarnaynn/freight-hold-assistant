# security, load and AI harness notes

## security

- **sign-in**: usernames + werkzeug password hashes (pbkdf2). no default users, you create them with `manage.py create-user` and type the password. min 10 chars
- **login brute force**: 5 tries / min per username, 20 / min per IP
- **roles on the server**: every route has `@need(...)`. ops only see their own + unassigned tickets (checked in the SQL, not just hidden). admin gets 403 on tickets/approve. ops get 403 on admin + reassign. `eval/role_test.py` sends the direct requests: 9/9 pass
- **csrf**: token in session, required on every POST
- **session cookie**: httponly, samesite=lax. headers: nosniff, frame-options, CSP
- **secrets**: `.env` only (gitignored, chmod 600). bot token and API key never in code. `.env.example` has placeholders
- **files**: `/doc/<kind>/<file>` only serves `.pdf` from 3 fixed folders, name passed through `secure_filename` (path traversal test -> 404). procedure upload: must start with `%PDF-`, max 10 MB, opened with pymupdf before it's moved in, file name built by us not the user
- **prompt injection**: customer text is data. (1) injection-looking messages go manual before any model call, (2) the model has no tools at all, it can only return JSON, (3) prompt tells it the message is data, (4) output is validated (citations from the given list, numbers must exist in the evidence, no other people's tokens, no promises), (5) a human approves. emails/docs are never sent to the model in full, only short evidence lines
- **wrong customer**: chat must be linked by an admin, the job's party must equal the chat's party, otherwise no details. approving a manual ticket on an unlinked chat with a job/BL/container/RM in the text is blocked by the server
- **audit log**: ticket created, draft created (with trace id), viewed, approved / approved_edited (with diff), rejected, sent, reassigned, logins, failed logins, forbidden attempts, chat links, user changes, procedure uploads, chatbot questions (masked)

## load

- telegram polling saves each update with its `update_id` as a UNIQUE key, then moves the offset -> a crash between the two just means the same update is ignored next time. nothing lost, nothing doubled
- processing is a queue in sqlite: `New -> Processing` with a conditional UPDATE, so 2 workers (or 2 processes) can't take the same ticket. stuck `Processing` > 5 min goes back to `New`, max 5 tries
- send is guarded: `Approved -> Sending` only if `sent_at is null`, so double click / two staff = one message (second gets 409)
- rate limit: more than 8 msgs/min from one chat -> ticket kept, marked manual. staff chatbot 20 questions/min per user
- cache: model answers cached by hash of (model, prompt version, masked input). embeddings model loaded once. rag matrix cached in memory
- timeouts: model 30 s, telegram 35 s, smtp 15 s. retries with backoff (model 3x, telegram 3x)
- degradation: no key / model down / 3 failures -> circuit open for 2 min, drafts come from the template (cause + SOP "what to tell the customer" + documents list), chatbot shows the matching sources with citations. still useful
- load test (`eval/loadtest.py`): 60 messages from 20 threads in 1.4 s -> 60 tickets, 60 processed, 0 duplicates, 3.4 s total (template mode). 35 went manual because of the per-chat rate limit, which is what it's for

## AI harness

- **prompts** in `prompts/draft_v1.txt`, `prompts/chat_v1.txt`. version = file name. a new version = new file, the highest one is used, and every ticket stores `prompt_version`
- **tool calls**: the model doesn't call tools. the "tools" (evidence engine, D&D, retrieval) are run by our code before the call, and the model gets their results. safer and cheaper
- **retrieval**: hybrid RAG, threshold for "no match", SOP for the cause pulled directly
- **structured output**: `response_format=json_object` + our own validation per prompt (`check()` in agent.py / chatbot.py). invalid -> retry -> fallback
- **guardrails**: privacy leak check before and after, promise words, unknown citation, missing procedure citation, numbers not in evidence, other people's tokens
- **tracing**: `traces` table (id, time, prompt, version, model, tokens in/out, ms, ok, error, cost) + `logs/masked_run_log.jsonl` with the masked input/output. ticket stores the trace id, shown on the ticket page
- **versioning**: prompt version + model name + git commit
