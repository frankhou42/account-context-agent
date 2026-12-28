# ruff: noqa: E501
"""Writes the made-up sales data and its answers into data/.

Every message is built from a scenario that knows which facts are true, when they were
said, and which are outdated. The answers come from the scenario, never from a model.

We are "Lanternbase", which sells a records tool. No real company or person is meant.
"""

import json
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).parents[1] / "data"
TOPICS = ("seats", "budget", "decision_maker", "competitor", "close_date", "blocker", "region",
          "forecast")  # fmt: skip

# Accounts that share their first word are different companies.
ACCOUNTS = {
    "dev": ["Pinecrest Labs", "Pinecrest Logistics", "Saltmarsh Clinics", "Bramblewood Press",
            "Copperfinch Energy", "Marrowdale Foods"],
    "heldout": ["Ironbark Robotics", "Ironbark Realty", "Foxglove Dental Group", "Foxglove Media",
                "Thistledown Freight", "Oxbow Insurance", "Glasswing Optics", "Rookery Games",
                "Velvet Anchor Hotels", "Lowtide Marine", "Cobblestone Schools",
                "Wandering Kettle Cafes"],
}  # fmt: skip
PEOPLE = {
    "dev": ["Ines Okafor", "Tomas Lindqvist", "Priya Raman", "Wes Calloway", "Dana Mirza",
            "Ruben Achterberg", "Lena Voss", "Otis Farrow", "Mei Tanaka", "Joel Brandt",
            "Sana Iqbal", "Hugo Marchetti", "Carla Nunes", "Peter Osei"],
    "heldout": ["Noor Haddad", "Silas Whitcombe", "Ingrid Solberg", "Owen Castellan", "Amara Diallo",
                "Felix Brandvold", "Yara Costa", "Milo Pettersen", "Greta Lindholm", "Theo Nakamura",
                "Rosa Villar", "Anton Kessler", "Bea Thornton", "Kofi Mensah", "Lucia Ferrante",
                "Emil Sorensen", "Hana Suzuki", "Victor Almeida", "Nadia Rahimi", "Cole Jennings",
                "Petra Novak", "Isaac Oyelaran", "Fiona Gallagher", "Marek Dvorak", "Tessa Quill",
                "Ravi Menon", "Elsa Holm", "Dario Conti", "Joan Abara", "Nils Ekberg"],
}  # fmt: skip
REPS = ["Sam", "Alex", "Jo"]
COMPETITORS = ["Tidewrite", "Quillbase", "Northfold", "Paperlane", "Stackwell"]
BLOCKERS = {"dev": ["single sign-on", "the security review", "data export"],
            "heldout": ["the audit log", "the legal review", "offline mode", "the API rate limit",
                        "single sign-on"]}  # fmt: skip
REGIONS = ["the EU", "Canada", "Australia", "the US"]

# What a customer says. {v} is the value. The second list replaces an older value and,
# like real people, doesn't always repeat the old one.
SAY = {
    "dev": {
        "seats": (["We'd need {v} seats to start.", "We want licenses for {v} people."],
                  ["Our headcount changed, please plan for {v} seats now.",
                   "It's {v} seats after the reorg, not {o}."]),
        "budget": (["Our budget for this is {v} a year.", "We have {v} per year set aside."],
                   ["Finance approved {v} a year in the end.", "The budget moved to {v} a year."]),
        "decision_maker": (["{v} signs off on tools like this.", "The final decision is with {v}."],
                           ["{o} handed this over. {v} makes the final decision now."]),
        "competitor": (["We're also looking at {v}.", "We have a trial of {v} running."],
                       ["{o} is out. The only other option left is {v}."]),
        "close_date": (["We'd like to sign by {v}.", "We aim to have the contract done by {v}."],
                       ["Signing slips to {v}.", "Our new target for the signature is {v}."]),
        "blocker": (["The one thing holding this up is {v}.", "We can't go on without {v}."],
                    ["{o} is solved. What is missing now is {v}."]),
        "region": (["Our data has to stay in {v}.", "Records must be stored in {v}."],
                   ["Legal changed its mind: the data must be stored in {v}."]),
    },
    "heldout": {
        "seats": (["Figure on {v} users for year one.", "The rollout covers {v} employees at first.",
                   "Could you quote {v} seats?"],
                  ["Small update: we're at {v} users now, two sites were added.",
                   "Please requote for {v} seats, a team dropped out.",
                   "{o} was too optimistic, it will be {v} users."]),
        "budget": (["We can spend up to {v} annually.", "I got {v} a year for it.",
                    "Anything under {v} per year needs no board vote, so that's our cap."],
                   ["The cap was cut to {v} annually.", "Good news, we now have {v} a year for it.",
                    "Correction on money: {v} per year is what was approved."]),
        "decision_maker": (["{v} has the last word on this purchase.", "It goes to {v} for approval.",
                            "I only recommend, {v} decides."],
                           ["{o} has other duties now, so {v} approves it from now on.",
                            "The purchase is {v}'s call since this week."]),
        "competitor": (["{v} is the other vendor on our list.", "We compare you with {v}.",
                        "Someone here has used {v} before and wants to see it too."],
                       ["We dropped {o}. Now it's between you and {v}.",
                        "{v} came in with an offer, the other one is gone."]),
        "close_date": (["The plan is to be under contract by {v}.",
                        "Our old tool ends then, so {v} is the date to sign by.",
                        "We want signatures on {v}."],
                       ["We won't make it, please move the signature to {v}.",
                        "Can we pull the contract forward to {v}?",
                        "The board meets on another day, so {v} for signing."]),
        "blocker": (["Before we can sign we need {v} sorted.", "Our main concern is {v}.",
                     "Nothing moves until {v} is done."],
                    ["{o} is done, thanks. The next hurdle is {v}.",
                     "Forget {o}, it's {v} that worries everyone now."]),
        "region": (["Customer files may only be hosted in {v}.", "Hosting in {v} is a must for us."],
                   ["We checked with counsel, hosting has to be in {v} after all."]),
    },
}  # fmt: skip
FORECAST = {
    "dev": {"commit": "Verbal yes from {p}. The contract is in signature.",
            "omitted": "{p} says the project is frozen until further notice."},
    "heldout": {"commit": "{p} said yes on the phone, paperwork is on its way back to us.",
                "omitted": "{p} told me all new tools are on hold, no restart date."},
}  # fmt: skip
# Things that look like facts about the account but aren't. A rep writes them in the chat.
TRAPS = {
    "dev": ["Another customer of ours runs it with {n} seats, happy to connect them.",
            "My guess is they could go to {m} a year, but nobody said so.",
            "{c} published a new price list today, worth a read."],
    "heldout": ["For reference, a similar company of that size took {n} seats.",
                "I'd love to see {m} a year here, pure wishful thinking on my part.",
                "{c} was at the trade fair too, big booth.",
                "Reminder that our own quarter ends December 31."],
}  # fmt: skip
# Ordinary talk, by a customer. It says nothing about any topic.
CHAT = {
    "dev": ["Thanks for the demo, the team liked the search.", "Can you resend the slides?",
            "The import of our old records finished without errors.", "I'll be ten minutes late.",
            "Our test account shows a spinner on the reports page.", "It works again, thank you.",
            "Two colleagues will join next time.", "Where do I change my own password?",
            "The new filter is much easier to find.", "The invoice template looks fine to me.",
            "Our old folders have very odd names, sorry about that.", "Printing cuts off the margin.",
            "I showed it to the front desk and they got it right away."],
    "heldout": ["Is there a recording of the last call?", "The password reset mail never came.",
                "It did come, it was in the junk folder.", "Thanks for coming to see us on site.",
                "Sorting by date is upside down in the export screen.", "Sorting is right again.",
                "Who can show the new starters around the tool?", "I'm out on Friday, back Monday.",
                "Two people could not open the attachment.", "The link works better, thanks.",
                "The tablet view is a bit cramped but fine.", "We renamed the folders last week.",
                "Could the logo be a little larger on the reports?", "The search finds typos now, nice.",
                "Someone deleted a folder by accident and got it back within a minute.",
                "The webinar was useful, especially the part on templates."],
}  # fmt: skip


def money(n: int) -> str:
    return f"${n:,}"


def day(d: date) -> str:
    return f"{d:%B} {d.day}"


class Account:
    def __init__(
        self,
        rng: random.Random,
        split: str,
        n: int,
        name: str,
        people: list[str],
        shares_name: bool,
    ):
        self.shares_name = shares_name
        self.rng, self.split, self.name = rng, split, name
        self.id = f"ACC-{n:02d}"
        self.domain = name.lower().replace(" ", "") + ".example"
        self.people = people
        self.events: list[dict] = []
        self.facts: dict[str, dict] = {}
        self.day = date(2026, 9, 7) + timedelta(days=rng.randrange(6))

    def step(self, most=4) -> date:
        self.day += timedelta(days=self.rng.randint(1, most))
        return self.day

    def add(self, said: str, source=None, who=None, when=None, topic=None, rep_says=False) -> dict:
        """One message. Calls and tickets come with a mail address, chat only with a name."""
        r = self.rng
        source = source or r.choice(["call", "support", "chat"])
        named = [p for p in self.people if p in said]
        who = who or r.choice([p for p in self.people if p not in named] or self.people)
        rep, first = r.choice(REPS), who.split()[0]
        talk = r.sample([t for t in CHAT[self.split] if t != said], 4)
        if source == "chat":
            text = (
                said if rep_says else r.choice([f'{who}: "{said}"', f'News from {who}: "{said}"'])
            )
        elif source == "support":
            parts = [said, *talk[: r.randint(1, 2)]]
            r.shuffle(parts)
            text = " ".join(parts)
        else:
            parts = [f'{first}: "{said}"', *(f'{first}: "{t}"' for t in talk[: r.randint(2, 4)])]
            r.shuffle(parts)
            text = f"Call notes, {rep} with {who}. " + " ".join(parts)
        shared = self.name.split()[0] if self.shares_name else self.name
        e = {"source": source, "date": (when or self.step()).isoformat(),
             "author": who if source == "support" else rep, "text": text,
             "account_hint": (shared if named or who in text else self.name) if source == "chat"
             else f"{who.lower().replace(' ', '.')}@{self.domain}",
             "_account": self.id, "_topic": topic}  # fmt: skip
        self.events.append(e)
        return e

    def value(self, topic: str, old=None):
        r = self.rng
        while True:
            v = {
                "seats": lambda: r.choice([25, 40, 60, 75, 90, 110, 130, 150, 180, 220, 260, 310]),
                "budget": lambda: r.choice([18, 24, 30, 36, 42, 48, 55, 64, 72, 85, 96]) * 1000,
                "decision_maker": lambda: r.choice(self.people),
                "competitor": lambda: r.choice(COMPETITORS),
                "close_date": lambda: date(2026, 12, 10) + timedelta(days=r.randrange(100)),
                "blocker": lambda: r.choice(BLOCKERS[self.split]),
                "region": lambda: r.choice(REGIONS),
            }[topic]()
            if v != old:
                return v

    @staticmethod
    def show(topic: str, v) -> str:
        return money(v) if topic == "budget" else day(v) if topic == "close_date" else str(v)

    @staticmethod
    def plain(topic: str, v):
        return v.isoformat() if isinstance(v, date) else v.removeprefix("the ") if topic in (
            "blocker", "region") else v  # fmt: skip

    def say(self, topic: str, v, old=None, **kw) -> dict:
        first, new = SAY[self.split][topic]
        text = self.rng.choice(first if old is None else new)
        text = text.format(v=self.show(topic, v), o=self.show(topic, old) if old else "")
        return self.add(text[0].upper() + text[1:], topic=topic, **kw)

    def talk(self, most: int):
        for _ in range(self.rng.randint(0, most)):
            self.add(self.rng.choice(CHAT[self.split]))

    def build(self, conflict: str | None):
        r = self.rng
        missing = set(r.sample([t for t in TOPICS[:-1] if t != conflict], 2))
        changing = set(r.sample([t for t in TOPICS[:-1] if t not in missing | {conflict}], 3))
        traps = iter(r.sample(TRAPS[self.split], len(TRAPS[self.split])))
        current = {}
        order = [t for t in TOPICS[:-1] if t not in missing]
        r.shuffle(order)
        for t in order:
            current[t] = self.value(t)
            e = self.say(t, current[t])
            self.facts[t] = {"value": self.plain(t, current[t]), "stale": [], "events": [e]}
            self.talk(3)
        self.trap(next(traps))
        for t in r.sample(sorted(changing), len(changing)):
            new = self.value(t, current[t])
            e = self.say(t, new, current[t])
            f = self.facts[t]
            f["stale"], f["value"], f["events"] = [f["value"]], self.plain(t, new), [e]
            self.talk(3)
        self.trap(next(traps))
        if conflict:  # two people, one day, two values
            a = self.value(conflict)
            b = self.value(conflict, a)
            when = self.step()
            one, two = r.sample(self.people, 2)
            ea = self.say(conflict, a, source="call", who=one, when=when)
            eb = self.say(conflict, b, source="support", who=two, when=when)
            old = self.facts.get(conflict)
            self.facts[conflict] = {"value": None, "conflict": [self.plain(conflict, a),
                                    self.plain(conflict, b)], "stale": [old["value"]] if old else [],
                                    "events": [ea, eb]}  # fmt: skip
        if r.random() < 0.6:
            kind = r.choice(["commit", "omitted"])
            text = FORECAST[self.split][kind].format(p=r.choice(self.people))
            e = self.add(text, source="chat", topic="forecast", rep_says=True)
            self.facts["forecast"] = {"value": kind, "stale": [], "events": [e]}
            self.talk(2)
        for t in TOPICS:
            self.facts.setdefault(t, {"value": None, "stale": [], "events": []})

    def trap(self, text: str):
        r = self.rng
        self.add(text.format(n=r.choice([45, 85, 140, 350]), m=money(r.choice([21, 33, 57]) * 1000),
                             c=r.choice(COMPETITORS)), source="chat", rep_says=True)  # fmt: skip

    def crm(self) -> dict:
        """The CRM knows some facts, and some of them are outdated."""
        out = {
            "account_id": self.id,
            "name": self.name,
            "domain": self.domain,
            "forecast": "best case",
        }
        for t in TOPICS[:-1]:
            f = self.facts[t]
            known = [f["value"]] * 2 + f["stale"] * 3 + [None] * 2
            out[t] = self.rng.choice(known)
        return out


def main():
    events, accounts, contacts, answers = [], [], [], []
    n = 0
    for split, names in ACCOUNTS.items():
        rng = random.Random(f"accounts-{split}")
        people = PEOPLE[split][:]
        rng.shuffle(people)
        for k, name in enumerate(names):
            n += 1
            size = len(people) // len(names)
            a = Account(rng, split, n, name, people[k * size:(k + 1) * size],
                        sum(x.split()[0] == name.split()[0] for x in names) > 1)  # fmt: skip
            conflict = rng.choice(["seats", "close_date", "budget"]) if k % 3 == 2 else None
            a.build(conflict)
            # The same message is sometimes exported twice, with another ID.
            for e in rng.sample(a.events, 2):
                a.events.append(dict(e, _copy=True))
            if a.shares_name:  # nothing in this one says which of the two it is
                e = a.add(
                    "Coffee machine at their office is broken again.", source="chat", rep_says=True
                )
                e["account_hint"], e["_account"] = name.split()[0], None
            events += a.events
            accounts.append(a.crm())
            contacts += [{"name": p, "account_id": a.id,
                          "email": f"{p.lower().replace(' ', '.')}@{a.domain}"} for p in a.people]  # fmt: skip
            answers.append((a, split))
    events.sort(key=lambda e: (e["date"], e["_account"] or ""))
    for i, e in enumerate(events, 1):
        e["id"] = f"MSG-{i:04d}"
    copies: dict[tuple, list] = {}
    for e in events:
        copies.setdefault((e["_account"], e["text"], e["date"]), []).append(e["id"])
    out = []
    for a, split in answers:
        facts = {}
        for t in TOPICS:
            f = a.facts[t]
            ids = sorted({i for e in f["events"] for i in copies[(a.id, e["text"], e["date"])]})
            facts[t] = {"value": f["value"], "stale": f["stale"], "sources": ids,
                        **({"conflict": f["conflict"]} if "conflict" in f else {})}  # fmt: skip
        out.append({"account_id": a.id, "split": split, "facts": facts})
    links = {e["id"]: e["_account"] for e in events}
    clean = [{"id": e["id"], **{k: e[k] for k in ("source", "date", "author", "account_hint", "text")}}
             for e in events]  # fmt: skip
    for name, rows in (
        ("crm", accounts),
        ("contacts", contacts),
        ("messages", clean),
        ("answers", out),
    ):
        (OUT / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (OUT / "links.json").write_text(json.dumps(links, indent=0) + "\n")
    print({"accounts": len(accounts), "contacts": len(contacts), "messages": len(clean)})


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    main()
