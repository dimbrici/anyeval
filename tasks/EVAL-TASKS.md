# Eval task set: 21 Python tasks (7 easy, 7 medium, 7 hard)

Each arm (plain pi, harness, harness with gates) runs every task 3 times.
Layout per task (Harbor style): instruction.md, task.toml, environment/{Dockerfile,repo/}, tests/{test.sh,test_hidden.py}, solution/{solve.sh,overlay/}.
Pass = hidden pytest suite exits 0 and the expected number of tests was collected (reward 1 in /logs/verifier/reward.txt).
`validate.sh [tasks-dir]` checks every task: hidden tests fail on the starting repo and pass with the reference overlay (needs python3 + pytest).
Origin: E1 (slug bug), M1 (--json flag), M2 (merge duplicated functions) re-create the three tasks of the first eval.
Known gaps: hard task repos are smaller than planned (150-360 lines of Python); hard test.sh files check passed >= N instead of exactly N; tests/ folders have not been run under Harbor yet.
