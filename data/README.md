# Test data

Everything here is invented: 18 accounts, their CRM records, 36 contacts and about 480 messages (call notes, support tickets, chat). [`scripts/make_data.py`](../scripts/make_data.py) builds each message from a scenario that knows which facts are true and when they changed. The answers come from that scenario. `scripts/check_data.py` checks that each value is written in its source. No person has checked the answers.

| File | What it holds |
|---|---|
| `crm.jsonl` | one record per account; some fields are empty or outdated |
| `contacts.jsonl` | people and their mail addresses |
| `messages.jsonl` | the messages; chat has only a company name, sometimes only half of it |
| `answers.jsonl` | for each of 8 topics: the current value, older values, and the messages that say so |
| `demo_briefs.jsonl` | what the agent wrote about the 6 development accounts (from `results/development/raw.jsonl`), so that the demo works without a model |
| `links.json` | which account each message is really about, or null if nothing says so |

Hard cases: values that change later, topics that nobody mentions, two people who contradict each other on the same day, messages exported twice, guesses and remarks about other customers, and three pairs of companies that share a first name.

6 accounts are for development and 12 are held out. The held-out accounts use other people, sentences and small talk. They were committed before any extraction or retrieval code was written.
