---
name: personal-wiki-skills
description: Use when the user names a Skill from Home Repo, Matt Pocock, Superpowers, p-stack, Garden Skills, Impeccable, Figure Studio, Web Design Engineer or Visual Explainer, or when they need visual web design, UI/UX review, deep-module design terminology, systematic debugging, or evidence before a completion claim.
---

{{MANAGED}}

# Personal Wiki Skills

- **Named source**. Run `python "{{RESOLVER}}" resolve <source>/<name>`. Use `mattpocock`, `superpowers`, `pstack`, `garden-skills`, `impeccable`, `visual-explainer` or `local` as the source. For example, Matt Pocock TDD is `mattpocock/tdd` and p-stack TDD is `pstack/tdd`.
- **Local guide**. On explicit request for `local/project-onboarding`, resolve and read that full ID from any project. Generate an offline interactive HTML lesson directly for a clear question. If the user wants to plan first, wait for their choice before creating a page. For follow-ups, read the supplied page and recheck its sources.
- **Automatic choice**. Run `python "{{RESOLVER}}" list --mode auto` and select one applicable workflow. Prefer Matt Pocock for deep-module design, pick one of the two troubleshooting workflows for diagnosis, and use Superpowers verification for a completion check. Choose Web Design Engineer for visual web builds and Impeccable for UI/UX critique and refinement. Use Figure Studio and Visual Explainer on explicit request.
- **Unclear name**. Run `python "{{RESOLVER}}" list` to find the exact ID. If several entries fit an explicit request equally, ask which source the user wants.
- **Load**. Read the resolved absolute `path`. Follow relative references from that directory. Resolve any explicitly named same-source Skill with the same command. Respect the current task's permissions and the harness's supported tools.
- **Whole-workflow and external dependencies**. Load `workflow` entries only when the user explicitly requests that workflow. For `requires-runtime` entries, check the bundle's runtime before execution. If a workflow needs a capability missing from this harness, report that step and continue any independent work.
