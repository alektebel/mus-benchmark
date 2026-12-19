#!/bin/bash
# Codex limit hit again at 00:52 (2026-12-20); it resets at 04:29. Then Astra v2 resumes (449/900), then Sol v1.
until [ "$(date +%Y%m%d%H%M)" -ge 202612200435 ]; do sleep 60; done
exec bash /home/diego/orca/workspaces/mus-benchmark/megamouth/results/suite/astra-then-sol.sh
