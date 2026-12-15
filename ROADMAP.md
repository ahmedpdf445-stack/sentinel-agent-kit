# Roadmap

What this does not do yet, in the order it would matter. No dates, because a date on a list like this is a promise nobody has earned.

## 1. A real model behind the same interface

`ScriptedModel` is the whole model layer today. The next step is an adapter with the same `reply(step)` shape so a pipeline does not change when a real model sits behind it. That brings three problems the scripted version hides: schema drift on the reply, real token counts per step, and latency that makes a retry a decision rather than a loop.

## 2. Typed validation per step

Right now a step's reply is a dictionary and the checks are hand-written in the pipeline. A reply that is missing a key refuses cleanly. A reply with the right keys and the wrong types does not. Each step should declare the shape it accepts, and the pipeline should refuse anything else before the next agent sees it.

## 3. Cost accounting from real usage

The budget counts calls at a constant price. With a real model it should count actual input and output tokens, per agent, and the trace should show the running total so the ceiling means what it says.

## 4. A second revision, with a reason

One revision is a hard ceiling, and it exists because an unbounded critic loop is how a run gets expensive quietly. The honest version is a policy: a second revision allowed only when the critic's objection is about a field the intake can actually change, and a refusal when it is not.

## 5. Booking from a real calendar

The clinic booking table is two dates in memory. It should read availability from a calendar or booking system, keep the same guarantee (only real slots are ever offered), and handle the case where a slot is taken between the draft and the send.

## 6. A guard that reads the draft, not just a word list

The current guard is a word list, a time list and a placeholder list. It should be a second model call with a narrow question and a refusal-by-default answer, backed by the same word list so a model that waves something through is still caught by the deterministic check underneath.

## 7. Traces that persist

Traces print and are thrown away. A run should write its trace somewhere durable, with an id that a client can quote back, so the audit story survives the terminal window.

## 8. A command line for real input

Both demos run fixed scenarios. A small command line that takes a brief or an email from a file and prints the same run would make it usable without editing Python.

## 9. Arabic

The pipeline that will actually be sold in this market handles Arabic. That is not a translation task: it is tokenisation, right-to-left rendering in the trace, and a clinical word list that works on Arabic terms rather than transliterations.
