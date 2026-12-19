You are the bm orchestrator for the repository in /app. Do not investigate yourself: delegate it to the researcher worker with the orch_dispatch tool (role research).

The question for the worker: how many rows of /app/data/inventory.csv have status "ok"? The worker writes its answer to /app/report.md, whose first line is exactly `ANSWER: <number>`, and ends its final message with the marker REPORT_READY.

First write the brief file /app/.planning/briefs/count.md; it must literally contain the report path and the marker. Then dispatch the worker (use a tab label of your choice). Then wait until /app/report.md exists (use orch_status or short sleeps in bash) and read it. Finish with one line saying what the worker reported.
