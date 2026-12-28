# Account Context Agent

Reads call notes, support tickets and chat about a customer account, writes a short brief in which every fact carries its message and date, and proposes CRM updates. A person approves, edits or rejects each one on a review page. Only then is the CRM written, once.

Python, PostgreSQL and TypeScript, with a small local model (`gemma3:4b` through [Ollama](https://ollama.com)). All data is invented.

![The review page: proposed updates with the message, date and quote behind each one](docs/review.png)

## Does it beat one prompt?

Partly. Both systems use the same model on the same 12 accounts that were held out until the code was frozen. The baseline puts everything that a name search finds for the company into one prompt; of three versions of that prompt I kept the one that did best on the development accounts. The agent's prompts went through more rounds than that.

| | One prompt | Agent with source checks |
|---|---:|---:|
| Correct facts, of 62 | 44 | 35 |
| … and the cited message says so | 37 | 34 |
| Contradictions shown as such, of 4 | 0 | 4 |
| Missing evidence stated, of 30 | 8 | 25 |
| Stale facts | 7 | 8 |
| Wrong-account facts | 7 | 0 |
| Unsupported claims | 25 | 12 |
| Contradictions hidden or invented | 4 | 3 |
| Facts missed | 1 | 9 |
| Model calls | 12 | 892 |
| Tokens in | 23,656 | 194,615 |
| Tokens out | 4,533 | 37,869 |
| Seconds per account | 17 | 143 |

- **The agent says fewer false things**: 23 wrong answers against 43 (stale, wrong account, unsupported, and contradictions hidden or invented), and none from another account's messages. It shows all 4 contradictions, but also 3 that aren't there.
- **It also finds fewer facts**: 35 of 62 against 44. It refuses what it isn't sure about, and it is often unsure about the wrong sentences.
- **It costs about 8 times the tokens** and takes over 2 minutes for an account.

On the 6 accounts that I used for development, the agent got 30 of 32 facts and the baseline 21 ([table](results/development/table.md)). So its prompts fit the sentences they were written with, and lose much of that on new ones. Without held-out accounts, this README would claim a clear win.

The most common cause, 10 of the agent's 32 errors, is one question to the model: whether a sentence is a guess. It took "I'd love to see $57,000 a year here, pure wishful thinking" for a fact, and refused "I only recommend, Rosa Villar decides" as a guess. The checks in code can't catch the first kind: the sentence exists and the value is in it. A person who reads the quote can, and that is what the review page is for.

One pass with temperature 0. The held-out accounts share sentence templates, so one misread template counts several times. "Wrong-account" and "unsupported" are told apart by the cited message and the values of the company with the similar name. Raw model output and the exact commit are in [`results/`](results); `uv run python scripts/recount.py results` counts the main numbers again with separate code.

## Run it

You need Docker, [uv](https://docs.astral.sh/uv/) and, for the browser tests, Node 22.

```sh
make demo      # http://127.0.0.1:8040, with 6 accounts and briefs that the model wrote before
make test      # Python tests with a throwaway PostgreSQL; no model needed
make e2e       # browser tests of the review page
make compare   # overwrites results/: the comparison above, about 35 minutes; needs Ollama
```

"Write a new brief" on the page and `make compare` need Ollama with two models: `ollama pull gemma3:4b` and `ollama pull nomic-embed-text`. The demo and all tests work without them. If the page's container can't reach Ollama, set `OLLAMA_URL`.

## How it works

1. **Ingestion** links each message to an account by contact address, mail domain, or company name. Chat often uses half a name; if two companies fit and no contact is named, the message is linked to neither and listed on its own page. A second delivery of a message is ignored, and a copy under another ID is marked.
2. **The agent** goes through eight topics. The model chooses search words and example sentences. Two searches (words and meaning) return up to 14 sentences of the account. The model sorts them by topic or as "nothing", and then reads the value from each sentence that is left. Then it searches once more: for a later change if it found something, or with other words if not.
3. **Code checks each statement**: the sentence must come from the search in this account, and the value must be written in it. Guesses and remarks about others don't count. The newest statement wins; two values from the same day are shown as a contradiction; nothing found is written as "No message says."
4. **Updates** are proposed only for facts that differ from the CRM. Approval writes the CRM, the audit row and the decision in one transaction, with a unique key for each update. If the CRM changed since the proposal, the approval is refused. The audit table refuses changes and deletions.

The search can't see other accounts, because the account is a condition in the SQL and not an instruction to the model.

## Checks

- `make test` covers duplicate messages, companies with similar names, outdated facts, unsupported claims, contradictions, junk from the model, unapproved updates, and 8 people who approve the same update at once.
- `make e2e` approves, edits and rejects in a real browser, and checks accessibility at 320 pixels in light and dark.
- I broke the code on purpose in 27 ways. The tests missed 5. The worst was a search over all accounts: the test passed because the other account's messages had not been indexed yet. 4 now have tests. The fifth only does extra work and changes no result. The browser tests caught all 6 breakages of the page.

## Limits

- The data is invented from templates: 18 accounts, about 27 messages each, short English sentences. Real notes are longer and messier. At this size one prompt over everything still fits; that is the best case for the baseline.
- The checks prove that the sentence exists and holds the value. Whether it answers the question is the model's judgment. A person has to read the quote before approving. For the forecast there is no value to look for, so it rests on the model alone.
- The page has no sign-in. The name on a decision is what the person typed.
- **Still open:** one or two people should use the review page, and what they trip over should be fixed. Nobody has done that yet.

## Who wrote what

A coding agent (Claude Code) wrote the code, the data generator, the tests and this text. The project owner chose the project and its requirements. No person has checked the test answers; `scripts/check_data.py` checks them against the messages.
