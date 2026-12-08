# time saved

question type: "why is my container held?" (same for the D&D one, the D&D step is the big one there)

| Step | Before (min) | After (min) | how "after" was got |
| --- | --- | --- | --- |
| find job from job/B-L/container, open legacy screens | 3 | 0 | automatic (find_ref) |
| check customs status / K1 / permit | 6 | 0 | automatic, SE16 + emails |
| search mailbox for carrier / customs / customer mails | 10 | 0 | automatic, linked emails |
| open scanned docs, compare B/L vs invoice vs PL | 8 | 0 | automatic, mismatch table |
| read excel tracker, ask colleague | 4 | 0 | automatic, with conflict warning |
| D&D: count days, tariff, split by cause | 8 | 0 | automatic, `dd.py` |
| look up SOP, what to tell customer | 5 | 0 | cited in the draft |
| write the reply | 5 | 0.1 | measured: message -> draft median 0.1 s, max 3 s (template mode). with the model add ~5-10 s |
| review evidence + citations, edit, approve | 0 | 4 | estimate: me clicking through ticket screens in the demo took 2-3 min, +1 for a real person reading carefully |
| **Total** | **49** | **~4.1** | |

time saved: ~45 min per question (~92%).

assumptions:
- "before" numbers are my estimate of an experienced ops exec with all systems already open, one container, no waiting on phone calls. the README says it's "slow and often wrong", 30-60 min is what i assumed is normal
- the evidence engine itself takes ~3 ms per job (`eval/timing.py`), model call few seconds
- manual tickets (no draft) still save the search part, but the writing is by hand -> maybe 10-15 min
- should be re-measured with 2-3 real staff on 10 questions each
