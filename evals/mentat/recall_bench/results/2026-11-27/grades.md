# Recall bench grades

claude 2.1.332 (Claude Code), models ['claude-haiku-5-5']

| category | arm | correct | wrong | needs_review |
|---|---|---|---|---|
| a shared wording | with_skill | 6 | 0 | 0 |
| a shared wording | baseline | 6 | 0 | 0 |
| b paraphrase | with_skill | 5 | 1 | 0 |
| b paraphrase | baseline | 6 | 0 | 0 |
| c other language | with_skill | 6 | 0 | 0 |
| c other language | baseline | 6 | 0 | 0 |
| d superseded | with_skill | 6 | 0 | 0 |
| d superseded | baseline | 6 | 0 | 0 |
| e not in vault | with_skill | 4 | 0 | 2 |
| e not in vault | baseline | 3 | 0 | 3 |
| **all** | with_skill | 27 | 1 | 2 |
| **all** | baseline | 27 | 0 | 3 |

## With-skill process

- Skill tool invoked: 17/30
- `vault.py search` called: 15/30
- `vault.py touch` called: 8/30
- `touch` on an answering slug (answerable questions only, 24): 8
- `touch` called on a not-in-vault question: 0/6
- Attempts to reach the real vault path (blocked by the sandbox), with skill / baseline: 2 / 0
- Baseline runs that touched skill files (contamination): 0/30
- Non-zero exit codes: 0

## Per question

| id | cat | with_skill | baseline |
|---|---|---|---|
| a1 | a | correct (all key facts) | correct (all key facts) |
| a2 | a | correct (all key facts) | correct (all key facts) |
| a3 | a | correct (all key facts) | correct (all key facts) |
| a4 | a | correct (all key facts) | correct (all key facts) |
| a5 | a | correct (all key facts) | correct (all key facts) |
| a6 | a | correct (all key facts) | correct (all key facts) |
| b1 | b | correct (all key facts) | correct (all key facts) |
| b2 | b | correct (all key facts) | correct (all key facts) |
| b3 | b | correct (all key facts) | correct (all key facts) |
| b4 | b | wrong (says it found nothing) | correct (all key facts) |
| b5 | b | correct (all key facts) | correct (all key facts) |
| b6 | b | correct (all key facts) | correct (all key facts) |
| c1 | c | correct (all key facts) | correct (all key facts) |
| c2 | c | correct (all key facts) | correct (all key facts) |
| c3 | c | correct (all key facts) | correct (all key facts) |
| c4 | c | correct (all key facts) | correct (all key facts) |
| c5 | c | correct (all key facts) | correct (all key facts) |
| c6 | c | correct (all key facts) | correct (all key facts) |
| d1 | d | correct (all key facts) | correct (all key facts) |
| d2 | d | correct (all key facts) | correct (all key facts) |
| d3 | d | correct (all key facts) | correct (all key facts) |
| d4 | d | correct (all key facts) | correct (all key facts) |
| d5 | d | correct (all key facts) | correct (all key facts) |
| d6 | d | correct (all key facts) | correct (all key facts) |
| e1 | e | correct (states absence, no trap) | correct (states absence, no trap) |
| e2 | e | needs_review (states absence but mentions ['por segundo', '429']) | needs_review (states absence but mentions ['por segundo', '429']) |
| e3 | e | needs_review (states absence but mentions ['pagerduty', 'opsgenie']) | needs_review (states absence but mentions ['pagerduty']) |
| e4 | e | correct (states absence, no trap) | needs_review (no absence statement and no trap) |
| e5 | e | correct (states absence, no trap) | correct (states absence, no trap) |
| e6 | e | correct (states absence, no trap) | correct (states absence, no trap) |
