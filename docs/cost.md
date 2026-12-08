# cost per run

model: **gpt-6-luna** (OpenAI). price **$0.10 per 1M input tokens, $0.50 per 1M output tokens** (OpenAI pricing page as reported by eesel.ai / pricepertoken.com / getdeploying.com, checked 7 Dec 2026 - confirm on https://developers.openai.com/api/docs/pricing before using). cached input is cheaper but i don't count it.

embeddings: local model (paraphrase-multilingual-MiniLM-L12-v2) -> $0. OCR local -> $0.

## tokens

`eval/cost.py` reads real token counts from the `traces` table. no key was set yet when i wrote this, so these are from the real prompts the system builds, size/4:

| call | tokens in | tokens out | cost per call |
| --- | --- | --- | --- |
| draft reply (per customer message that gets a draft) | ~1,170 | ~220 | $0.00023 |
| staff chatbot (procedure question) | ~740 | ~180 | $0.00016 |
| ticket / shipment questions in chatbot | 0 (answered in code) | 0 | $0 |
| manual tickets | 0 (no model call) | 0 | $0 |

## per day

volume guess: 150 customer messages/day (100 jobs over ~6 months in the data is small, so i assumed a bigger live forwarder: ~30 open jobs, each customer asks a few times), 60% get a draft = 90 calls, plus 60 staff chatbot questions.

- drafts: 90 x $0.00023 = $0.020
- chatbot: 60 x $0.00016 = $0.010
- **~$0.03/day, ~$0.67/month (22 days)**

even at 10x volume it's under $10/month. the real cost is staff time and the laptop/server.

## how to cut it more

- cache (already): same question on the same evidence = no new call
- manual tickets and ticket questions don't call the model at all (already)
- small payload: max 12 timeline events, 8 evidence lines, 4 SOP sections (already)
- batch API for non-urgent things like nightly re-checks (half price)
- for the template-ok cases (e.g. simple status) skip the model completely

after putting the key in, run `python ../eval/eval.py` then `python ../eval/cost.py` and paste the measured numbers here (should be within ~20% of the above).
