# 7. Measure question quality with an evaluation and a model judge

**Status:** accepted

## Context

Unit tests use a fake model, so they prove the code, not the questions. A prompt or
model change could make questions worse without failing a single test.

## Decision

`evals/run.py` runs the real pipeline on fixed material: product docs, informal notes,
a page with a hidden prompt injection and a job posting. It records how many attempts
each quiz needed, which questions the checks rejected, where the model puts the
answer, and timing. A separate Gemini call then judges each question against its source.

## Consequences

- Prompt and model changes are compared by numbers, not impressions.
- The judge is a model too, and can be wrong. Questions it doubts are listed by name
  for a person to read.
- It costs a few cents per run, so it runs by hand before a change, not on every push.
