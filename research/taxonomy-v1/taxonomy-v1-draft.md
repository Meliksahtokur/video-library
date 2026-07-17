# Taxonomy V1 Draft

This is a review proposal derived only from the 42 recurring candidate labels. It is
not a frozen taxonomy. The facets are flat filters, not taxonomy parents, and the
human reviewer should resolve the questions at the end before any ingestion.

## Orchestration

| Canonical name | Absorbs | Why merge | Confidence |
|---|---|---|---|
| Multi-agent orchestration | `Multi-agent orchestration`; `Agent orchestration` | Coordination, task assignment, synchronization, and lifecycle management of agents or subagents. It is conceptually narrower than multi-agent systems, without creating a database parent-child relationship in flat v1. | high |
| Multi-agent systems | `Multi-agent systems` | The broader architectural concept: systems composed of multiple interacting agents, including concerns beyond orchestration. | high |
| Parallel agent execution | `Parallel agents`; `Parallel agent execution` | Both labels denote running independent agent work concurrently; one names the participants and the other names the execution pattern. | high |
| Hierarchical agent teams | `Hierarchical agent teams` | — | high |
| Subagents | `Subagents` | — | high |

## Prompting

| Canonical name | Absorbs | Why merge | Confidence |
|---|---|---|---|
| Prompt engineering | `Prompt engineering` | — | high |
| System prompts | `System prompts` | — | high |
| User prompts | `User prompts` | — | high |
| Reusable prompts | `Reusable prompts` | — | high |

## Context

| Canonical name | Absorbs | Why merge | Confidence |
|---|---|---|---|
| Context engineering | `Context engineering` | — | high |
| Context-window management | `Context-window management` | — | high |
| Persistent agent memory | `Persistent agent memory` | — | high |
| Progressive disclosure | `Progressive disclosure` | — | high |

## Agent Capabilities

| Canonical name | Absorbs | Why merge | Confidence |
|---|---|---|---|
| Agent skills | `Agent skills` | — | high |
| Agent specialization | `Agent specialization`; `Specialized agents`; `Agent expertise` | All three labels denote assigning or developing agents around differentiated expertise rather than using interchangeable generalists. | high |
| Agent autonomy | `Agent autonomy` | — | high |

## Tooling and Platforms

| Canonical name | Absorbs | Why merge | Confidence |
|---|---|---|---|
| Agent harnesses | `Agent harnesses`; `Agent harness customization` | Customization is currently an aspect of configuring an agent harness, not a durable standalone topic. | high |
| Agent sandboxing | `Agent sandboxes`; `Agent sandboxing` | The labels name the isolated environments and the isolation practice. E2B remains a product entity whose substantive sandbox content maps here; its brand is not absorbed into the topic name. | high |
| Agent observability | `Agent observability` | — | high |
| Model Context Protocol | `Model Context Protocol` | — | high |
| Coding agents | `Claude Code` (entity); `Pi Coding Agent` (entity) | Both are preserved as product entities while their substantive content maps to the shared coding-agent concept. The Pi evidence identifies the Pi Coding Agent, not Inflection AI's assistant. Product identity alone does not justify a `Terminal-native agentic coding` topic. | high |

## Security

| Canonical name | Absorbs | Why merge | Confidence |
|---|---|---|---|
| Prompt injection | `Prompt injection` | — | high |
| Least privilege | `Least privilege` | — | high |
| Trust in AI agents | `Trust in AI agents` | — | high |

## Economics and Scaling

| Canonical name | Absorbs | Why merge | Confidence |
|---|---|---|---|
| Best-of-N sampling | `Best-of-N sampling` | — | high |
| Token economics | `Token economics` | — | high |
| Compute scaling | `Compute scaling` | — | high |
| Model selection | `Model selection` | — | high |
| Model routing | `Model routing` | — | high |

## Workflow and Practice

| Canonical name | Absorbs | Why merge | Confidence |
|---|---|---|---|
| Agentic engineering | `Agentic engineering` | The broad engineering discipline for building software with agentic methods. | high |
| Agentic coding | `Agentic coding` | The code-focused practice within agentic engineering; conceptually narrower, with no taxonomy inheritance in flat v1. | high |
| AI developer workflows | `AI developer workflows` | Concrete human-agent development workflows, distinct from the broader discipline and its coding practice. | high |
| Software factories | `Software factories` | — | high |

## Kept Distinct

| Pair | Why they remain separate |
|---|---|
| `Multi-agent orchestration` / `Multi-agent systems` | Orchestration is the coordination mechanism; a multi-agent system is the broader architecture that may include coordination, state, communication, and deployment concerns. |
| `Multi-agent orchestration` / `Hierarchical agent teams` | Hierarchy is one team topology within the broader orchestration space, not a synonym for orchestration itself. |
| `Parallel agent execution` / `Best-of-N sampling` | Parallel execution divides or runs work concurrently; Best-of-N generates multiple candidates specifically to select the best result. |
| `Hierarchical agent teams` / `Subagents` | A subagent is a delegated child role or process; a hierarchical team is a multi-level organizational topology and can contain several such relationships. |
| `Prompt engineering` / `Prompt injection` | Prompt engineering designs intended instructions; prompt injection is a security attack that subverts those instructions. |
| `Prompt engineering` / `System prompts` | Prompt engineering is a practice; a system prompt is one instruction layer that the practice may design. |
| `System prompts` / `User prompts` | They occupy different authority and message roles even when both contain instructions. |
| `Context engineering` / `Context-window management` | Context engineering decides what information the model receives; window management is the narrower resource problem of fitting and retaining it within model limits. |
| `Context-window management` / `Persistent agent memory` | A context window is transient model input; persistent memory survives across calls or sessions and may feed later windows. |
| `Agent skills` / `Agent specialization` | Skills are reusable capability packages or procedures; specialization is the assignment or development of differentiated expertise. |
| `Agent specialization` / `Subagents` | Specialization describes capability or role differentiation; subagent describes delegation and lifecycle relative to a parent agent. |
| `Agent harnesses` / `Agent sandboxing` | A harness supplies the runtime control loop and integrations; sandboxing supplies execution isolation and containment. |
| `Agent sandboxing` / `Least privilege` | Sandboxing isolates execution; least privilege limits permissions. They complement each other but are different controls. |
| `Agent observability` / `Trust in AI agents` | Observability provides measurements and traces; trust is the broader judgment about whether agent behavior is dependable and acceptable. |
| `Agentic coding` / `Coding agents` | Agentic coding is a development practice; coding agents are the tools that may participate in that practice. |
| `Model selection` / `Model routing` | Selection chooses a model for a task or system; routing dynamically dispatches individual requests or subtasks according to a policy. |
| `Compute scaling` / `Token economics` | Compute scaling concerns resources and performance; token economics concerns consumption, pricing, and budget trade-offs. |
| `AI developer workflows` / `Software factories` | Developer workflows organize human-and-tool work; software factories describe a broader production system that industrializes software creation. |
| `Agentic engineering` / `Agentic coding` | Agentic engineering is the broad discipline; agentic coding is its code-focused practice. This is a conceptual scope relation, not a v1 database hierarchy. |
| `Agentic coding` / `AI developer workflows` | Agentic coding names a practice; AI developer workflows name concrete arrangements of human and agent work that may include more than coding. |

## Entity Mappings

Entity identity and topic meaning are stored separately:

| Entity | Canonical topic mapping | Rule |
|---|---|---|
| Claude Code | `Coding agents` | Preserve the product entity; assign the topic only when the content substantively discusses coding agents. |
| Pi Coding Agent | `Coding agents` | Preserve this exact product identity; do not conflate it with Inflection AI's Pi assistant. |
| E2B | `Agent sandboxing` | Preserve the provider entity; do not create an E2B-branded topic merely because it represents the category. |

## Unresolved Proposals

| Source label | Candidate meanings | Missing evidence | Handling |
|---|---|---|---|
| `Product agents` | `Product-building agents`: agents that turn requirements into a working, potentially deployed software product; `Product management agents`: agents that perform PM work such as feedback analysis, PRD drafting, and prioritization. | The repository contains the recurring label but no source summary or transcript section that establishes which meaning its occurrences carry. | Do not create an ambiguous canonical node and do not guess. Keep the source label as an unresolved proposal until content evidence supports one meaning; different occurrences may ultimately map to different concepts. |

## Open Questions

1. Which meaning does each original `Product agents` occurrence carry? Resolve this only
   after source summaries or timestamped transcript evidence are available. Until then,
   the label remains the unresolved proposal recorded above rather than a canonical node.
