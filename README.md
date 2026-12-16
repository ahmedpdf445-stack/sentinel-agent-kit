# Sentinel Agent Kit

> **Note:** the current version of these pipelines is [zarvadon/agent-pipelines](https://github.com/zarvadon/agent-pipelines).

Agent pipelines that countersign an answer or refuse it.

A run ends one of three ways: a value a critic has signed off on, a refusal that names the reason, or an abort when it runs past its budget. Every ending prints the trace of which agent did what, and no ending is a silent guess.

Two worked pipelines ship in the box. Both are Python 3, standard library only, no API key, no network, no install step.

## The idea

A pipeline that always returns an answer is not a pipeline. It is a guess with extra steps.

This kit gives every run three possible endings, and makes the ones that are not an answer just as explicit:

- `ok`: a value the critic countersigned.
- `refused`: the run stopped, and the refusal carries a code, the agent that stopped it, and the reason.
- `aborted`: the run spent more than its token budget and stopped rather than finishing expensively.

Every ending prints the trace. Each step shows the agent, the action, the detail and what it cost. That trace is as much the product as the output is: it is what you put in front of a client who asks how a number was reached.

## What ships

### 1. Quoting pipeline (`quoting`)

Four agents in sequence: intake, scope, estimator, critic.

- Intake reads a brief and separates what it states from what it leaves open.
- Scope maps deliverables to work items, and refuses if the brief leaves a required field open.
- Estimator prices from a fixed rate card, and refuses anything the card does not cover or anything asking for more hours than the card allows.
- Critic checks the quote against the brief and the arithmetic before countersigning.

An invented fact is not deleted, it is downgraded. If intake produces a deadline that is not in the brief, the critic sends the run back once, and the second pass states the deadline as unstated and records the working assumption in the quote. Nothing is quietly made up.

Three briefs ship in the box. Two of them deliberately fail, because a pipeline that only shows its successes has not shown you anything.

### 2. Clinic pipeline (`clinic`)

Intake to follow-up for a clinic front desk. The rule it enforces is the one that matters commercially: it never gives medical advice and it never guesses.

- A booking request gets the free slots from the clinic's booking table, and only those.
- "What should I take for the pain" is escalated to a person with no draft written at all.
- A billing question gets a reply that asks for the invoice number and is marked as needing a human until someone fills it in.
- A final guard refuses any draft with clinical wording, any time that is not in the booking table, and any draft still holding a placeholder.

Nothing in this package sends, books or approves anything. There is no send function to call by accident.

## Run it

```bash
python3 -m unittest discover -s tests -v   # 15 tests
python3 -m sentinel_agent_kit quoting      # three briefs, two of which refuse
python3 -m sentinel_agent_kit clinic       # four messages, one of each kind
```

Tested on Python 3.10. Nothing outside the standard library, so there is nothing to install and no key to set.

## The refusals, by code

| Code | Raised by | Meaning |
| --- | --- | --- |
| `open_unknown` | scope | The brief leaves something required open. Nothing was guessed. |
| `no_rate` | estimator | The work is not on the rate card, so it cannot be priced. |
| `no_hours` | estimator | The hours asked for are outside what the card prices. |
| `revision_ceiling` | critic | The quote still has a problem after the one allowed revision. |
| `model_schema` | any | A step asked the model for something it did not get. |
| `budget` | pipeline | The run spent past its token ceiling and stopped. |
| `guard` | clinic guard | The draft broke a rule and was not returned. |

A refusal is a result, not an exception to catch and retry. The caller gets the same `Run` object either way and decides what to do with it.

## Limits

These are the parts that are thin, in the same plain language as the feature list.

- **The model is a scripted stand-in.** `ScriptedModel` returns fixed dictionaries. No model is called, nothing is spent, and the demos are deterministic. What a real model changes: cost per step stops being a constant, latency arrives, and schema drift becomes real. A reply that is missing a key becomes a `model_schema` refusal, but a wrong-shaped value that still parses will pass, because nothing here validates types beyond the checks you can read in `QuotingPipeline._run`.
- **The critic checks defensibility, not quality.** It compares the deadline to the brief, checks the arithmetic, and takes the critic agent's verdict. It cannot tell you whether the estimate is any good. A confident 24 hours for a 40-hour job passes.
- **One revision is a hard ceiling.** A run that needs a second round stops with `revision_ceiling`. That is deliberate, and it means a brief that is genuinely iterative will refuse rather than loop.
- **The rate card is five items.** Anything else is refused rather than priced by analogy.
- **The budget counts calls, not tokens.** Per-step cost is a constant, so the ceiling is a call counter wearing a token label.
- **The clinic booking table is two hard-coded dates held in memory.** It is a table, not a calendar.
- **The guard is a word list and a time list.** It catches clinical wording, invented slots and placeholders. It does not read a sentence, so a draft that gives advice without using one of the listed words gets through. It is a second pair of eyes, not a guarantee.
- **English only.** No Arabic, no localisation.
- **Nothing persists.** Traces print and are not stored, so there is no audit log after the fact.

## The bug that stayed

A substring test for clinical words reads `invoice number` as the clinical term `numb`, and refuses a perfectly ordinary billing reply.

The guard here matches whole words, so `numb` is caught and `number` is not. The regression test is named after that trap: `test_invoice_number_is_not_clinical_substring`. It is in the repo because a buyer should be able to see what catching something like that looks like here, rather than take it on trust.

## Layout

```
sentinel_agent_kit/
  core.py       the run, the trace, the budget, the refusal, the scripted model
  quoting.py    intake, scope, estimator, critic, three briefs
  clinic.py     intake, booking lookup, drafter, guard, four messages
  __main__.py   python3 -m sentinel_agent_kit quoting|clinic
tests/
  test_quoting.py   7 tests
  test_clinic.py    8 tests
ROADMAP.md    what this does not do yet
```

## Licence

MIT. Built and maintained under Sentinel Group.
