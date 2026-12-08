# Structured evidence answers

Node AI uses `node-ai-evidence-answer-v1` to separate model generation from deterministic citation validation and rendering.

A model must return exactly one JSON object:

```json
{
  "status": "supported",
  "claims": [
    {
      "text": "The adapter uses loopback HTTP.",
      "citations": [1]
    }
  ]
}
```

An abstention is:

```json
{"status":"insufficient","claims":[]}
```

`node_ai/evidence_answers.py` validates the envelope before anything is displayed or executed. It requires exactly `status` and `claims`; accepts only `supported` or `insufficient`; requires every supported claim to cite one to eight unique positive evidence IDs; rejects missing IDs, extra fields, model-rendered `[N]` markers, NUL, Markdown wrappers, oversized input, more than 16 claims, claim text over 1,000 characters, and total claim text over 8,192 characters. Citation IDs are normalized into numeric order.

Node AI renders accepted claims itself:

```text
- The adapter uses loopback HTTP. [1]
```

Insufficient evidence always renders as `INSUFFICIENT_EVIDENCE`. The model does not control citation placement.

This contract proves structural validity and that cited IDs exist in the supplied evidence universe. It does not prove semantic entailment, source truth, or retrieval quality. Those require a frozen evaluation set, source identity, and later claim-to-evidence review. No live model request or routing change is part of this offline increment.
