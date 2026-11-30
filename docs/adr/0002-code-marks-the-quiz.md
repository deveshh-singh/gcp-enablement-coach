# 2. Code checks the model's output and marks the quiz

**Status:** accepted

## Context

A language model can return malformed questions, repeat itself, give an answer that
isn't one of the options, or be talked into something by the material it reads. If
the model also marked the quiz, a visitor's score would depend on a model's opinion.

## Decision

- The model must answer in a JSON schema (`QuizDraft`).
- Code then checks every question: text, an explanation, exactly four different
  options, and an answer that is one of them (`problems_with`). Repeats are dropped.
- If fewer than five pass, it asks again, up to three times, each counted against the
  budget. Then it gives up with a clear message.
- Options are shuffled in code, because models tend to place the answer in a pattern.
- Answers stay on the server. Marking compares text in code.

## Consequences

- Scores are deterministic and can't be manipulated by the material.
- Only multiple choice is supported. Open answers would need a model to mark them,
  and that's a separate decision.
- The checks prove the format, not the truth. Truth is measured separately (ADR 7).
