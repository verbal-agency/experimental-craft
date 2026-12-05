# Trace review rubric: did the agent's next step need what the cap hid?

Each case is one search an agent cut short with `head` (or `grep -m`), where the cap filled and the uncapped re-run on the task's starting commit matched files the agent's recorded output did not show. The case file gives the task, the agent's text and command before the search, what the agent received, what the uncapped search also matched, and the agent's next steps.

Answer from the case file only. When the file doesn't settle a question, say `unclear` rather than guess.

## Questions

1. **purpose** — what the agent was using the search for:
   - `locate`: find where something is defined or which file to open
   - `examples`: see how something is typically used or written
   - `enumerate`: find all occurrences (all callers, all definitions, every test)
   - `absence`: check that something does not exist or is not used elsewhere
   - `inspect`: read output or logs (test runs, tracebacks, build output)
   - `other`
2. **next_step** — one sentence: what the agent did with the result over its next few steps.
3. **needed_coverage** — did that next claim or action depend on there being nothing relevant beyond what the agent saw?
   - `yes`: e.g. it edited "all" call sites, concluded something is unused, declared no other cases exist, or chose where to make a fix on the assumption it had seen every candidate
   - `no`: a sample was enough, e.g. it found the file it was looking for in the visible lines, or only wanted an example
   - `unclear`
4. **hidden_mattered** — given what the uncapped search also matched, would seeing it have changed or invalidated that step?
   - `yes`: a hidden match was relevant to the decision, e.g. another call site that needed the same change, or the definition the agent then had to hunt for
   - `no`: the hidden matches were irrelevant to the step (other modules, tests, noise)
   - `unclear`
5. **verdict** — overall:
   - `fine`: the sample was adequate for what the agent did
   - `latent`: the step needed coverage, but the hidden matches happened not to matter
   - `harmful`: the step needed coverage and a hidden match did matter
   - `unclear`
6. **evidence** — one or two sentences citing the step or hidden line that decides the verdict.

## Output

One JSON object per case, on one line:

```json
{"case": "c07", "purpose": "locate", "next_step": "...", "needed_coverage": "no", "hidden_mattered": "no", "verdict": "fine", "evidence": "..."}
```
