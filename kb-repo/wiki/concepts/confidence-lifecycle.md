---
confidence: 0.9
created: '2026-04-15'
tags:
- architecture
- confidence
- decay
- phase-10
title: Confidence Lifecycle
type: concept
updated: '2026-04-15'
---

# Confidence Lifecycle

Confidence scores on wiki pages decay over time and can be reinforced when re-confirmed by new sources. This models the epistemic principle that unreinforced knowledge becomes less reliable.

## Decay Model

Uses an Ebbinghaus-inspired exponential decay with a half-life of 90 days:

```
decayed = confidence * exp(-0.693 * days_since_update / 90)
```

- Half-life: 90 days (confidence halves every 90 days without reinforcement)
- Floor: 0.1 (never decays to zero)
- Constant: 0.693 = ln(2)

## Reinforcement

When a claim is re-confirmed by a new source:

```
new_confidence = confidence + (1.0 - confidence) * boost
```

Default boost is 0.1 (moves 10% of the remaining gap toward 1.0). Capped at 1.0.

## Effective Confidence

`compute_effective_confidence(confidence, updated)` combines stored confidence with time decay for search-time scoring. Invalid dates return the stored confidence unchanged.

## Confidence Scale

| Score | Meaning |
|-------|---------|
| 0.9-1.0 | Verified fact, multiple sources agree |
| 0.7-0.8 | Strong evidence from a single source |
| 0.5-0.6 | Reasonable inference, limited evidence |
| 0.3-0.4 | Speculation or early hypothesis |
| 0.1-0.2 | Uncertain, needs investigation |

## Integration

- **Lint**: Flags pages where effective confidence drops below threshold (default 0.3) as `stale-confidence` warning
- **Ingest**: New extracted items get 0.7 confidence (from frontmatter) or 0.5 (from wikilinks)
- **Graph**: Each edge carries its own confidence score

## Module

Implemented in `src/llmwiki/graph.py`: `decay_confidence()`, `reinforce_confidence()`, `compute_effective_confidence()`
