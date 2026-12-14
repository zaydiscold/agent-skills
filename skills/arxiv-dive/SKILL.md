---
name: arxiv-dive
description: Search arXiv across a project's own field and distant disciplines for useful ideas to borrow. Use for open-ended paper deep dives, cross-disciplinary inspiration, or finding overlooked techniques to try in the current project.
---

# arXiv dive

Dig through arXiv for anything we could use in what we're building, however far outside our field you have to look.

## Start with the project

Use the conversation and relevant project files to understand what we're building, what we've tried, and what would count as an improvement. If the user gives a focus, follow it. Otherwise pick promising opportunities yourself. Ask for a topic only if there's no usable context. Keep private details out of public queries.

## Search by problem, then drop the vocabulary

- Search arXiv directly or through a literature index. Establish what people in our field already do.
- Describe the same problem without any industry terms. Who else faces that constraint? Search several distant fields using *their* vocabulary. Follow surprising leads through references, related papers, and older work.
- For example, a dictation app that cuts people off mid-thought needs to decide when silence means “done.” Start with speech endpointing, then look for optimal stopping in sequential decisions and burst detection in event streams. Ask what each approach assumes about the gaps between events.
- Look for small wins buried in methods, ablations, appendices, and negative results. A cheap trick, a measurement, or a reason to stop doing something can be more valuable than the headline result.

## Bring back what we can use

Open the original papers behind your strongest leads. Link each arXiv record and point to the section, figure, or result that supports the idea. Say when only an abstract was accessible. If search is unavailable, disclose that and avoid inventing results.

Lead with the most promising idea. Explain what the researchers actually observed, where the same mechanism could help our project, and which assumption might break the analogy. Treat the transfer as a hypothesis until tested.

Give the smallest experiment that could prove the idea wrong, including a baseline, a measurable outcome, and the tradeoff to watch. Rank other worthwhile finds by likely benefit and effort. Briefly name the fields explored and any revealing dead ends. If nothing holds up, say so. Leave implementation to a separate request.
