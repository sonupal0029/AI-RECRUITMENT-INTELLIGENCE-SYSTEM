# Multi-agent workflow (Phase 10)

LangGraph state graph, run in-process: `RecruitmentWorkflow(matcher, llm).run(WorkflowInput)`.

```
intake -> profile_suggestions -> job_review -> matching -> ranking -> explanations -> fairness_audit
                                                                                        |- pass -> report  -> END
                                                                                        '- fail -> blocked -> END
```

| Agent | Does | LLM? |
|---|---|---|
| intake | job must be active, pool non-empty, duplicate ids dropped, profile fingerprints taken | no |
| profile_suggestions | for resumes where the parser found no skills, asks the LLM for skills **quoted from the resume** | optional |
| job_review | re-reads the job description, reports skills/experience/education that disagree with the job settings (advice only) | no |
| matching | `HybridMatcher.score_many` | no |
| ranking | whole-pool competition ranking, unscored last with `rank=None` | no |
| explanations | template explanations; optional guarded narrative for the top N | optional |
| fairness_audit | 7 independent checks (below); any failure blocks the report | no |
| report | shortlist *for review*, manual-review list, caveats, mandatory human-review notice | optional wording |

## What the LLM can and cannot do
* It never touches a score, rank, filter or decision. With `LLM_PROVIDER=none` the output is identical.
* Skill suggestions are kept only if the skill is a taxonomy skill, the quote occurs verbatim in the text the model saw,
  the quote mentions the skill, and the parser had not found it. They are listed as `suggested` and **never merged**.
* The text sent to the model has name, contact details and demographic lines removed.
* Narratives pass the Phase 7 guard (no new numbers, no verdicts, no personal-characteristic language), else the template is kept.

## Validation gate (fail closed)
no candidate dropped · unscored means `rank=None` + needs review · unknown components earn no points · rank follows score ·
no protected-characteristic language · no hiring-verdict language · profiles unchanged since intake (suggestions not applied).
Failure => `status="blocked_by_validation"`, report with `status="blocked"`, no shortlist released.

## Failure handling
An exception in any agent ends the run with `status="failed"` and a generic message ("Step 'matching' failed"); details are logged
server-side only. The trace lists each agent's status, duration and counts, never names or resume text.

## Limits
Runs are not persisted yet (Phase 11 stores them as reports). No parallel fan-out, no checkpointing/resume, no human-in-the-loop
pause inside the graph: the human step is the recruiter reading the report. Suggestions are only requested for resumes with zero parsed skills.
