# Harness test log

The same unchanged skill folder was loaded into two different agent harnesses on one
Windows 11 machine (RTX 4070 Ti Super, 32 GB RAM), each with a different dataset.

| | Harness A | Harness B |
|---|---|---|
| Harness | commercial coding-agent CLI, version 2.1.353 | opencode 1.19.6 (open source) |
| Model | hosted model (not local) | qwen3:8b, local, served by Ollama, 20k context |
| Dataset | loans.csv (synthetic, 1,500 rows) | titanic.csv (public, 891 rows) |
| Prompt | the exact example from the brief | survival rate by class, age distribution, fares by class, filter for sex |
| Skill picked automatically | yes | yes |
| Result | `BUILD OK`, 10 turns | `BUILD OK` on the 8th attempt, after skill fixes |
| Input file changed | no (hash identical) | no (hash identical) |
| Skill folder changed | no (diff identical) | no (diff identical) |

Screenshots: `screenshots/harness_a_loans.png`, `screenshots/harness_b_titanic.png`.

## Harness A, earlier run

An earlier run on `seattle_weather.csv` (before the later skill edits) also finished with
a passing check. The skill was picked from the prompt alone.

## Harness B, every attempt

The local model needed several rounds. Each failure led to a change in the skill.

| # | Model | What happened | Change made |
|---|---|---|---|
| 1 | qwen2.5-coder 7B | Printed a tool call as plain text, never ran it. Skill not used. About 30 unrelated skills in the same folder crowded its context. | Tested with other skills switched off |
| 2 | qwen2.5-coder 7B | Named the right skill but again printed the call as text. A model-level tool calling limit with this server. | Switched to qwen3:8b |
| 3 | qwen3:8b | Loaded the skill and profiled the data, but invented its own spec layout, never ran generate or check, then claimed files that did not exist. | One-command `build_dashboard.py`, strict spec shape checks, rule to quote `BUILD OK` |
| 4 | qwen3:8b | Typed the placeholder `SKILL_DIR` literally, then moved into the skill folder and could not find the data. | Rule not to change folder; clearer not-found message |
| 5 | qwen3:8b | Mangled a Windows path (backslashes eaten by the shell). | Placeholder renamed to `<skill-folder>`, forward slashes required |
| 6 | qwen3:8b | Ran the build command, wrote broken JSON, then looped on failed edits. | JSON error shows the lines near the fault; rule to rewrite the whole spec |
| 7 | qwen3:8b | `BUILD OK`, but only 2 chart types, and the final message said a server was running when it was not. | Minimum of 3 chart types and 1 filter is now an error, not a warning |
| 8 | qwen3:8b | `BUILD OK` with bar, histogram and scatter charts, 1 filter. Passed on the final skill version. | none |

Remaining weaknesses seen in the final run: the closing message still said missing Cabin
values were shown as "Unknown" although that column was not used in any chart. The check
output, not the chat summary, is the source of truth.

Harness issue, not a skill issue: opencode sometimes hung at startup in a fresh folder
(4 times) with no request sent to the model. Stopping it and starting again worked.
