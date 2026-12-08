# Phase 2A.2 structured evidence and natural-language routing design

This offline increment adds a strict `node-ai-evidence-answer-v1` parser and deterministic renderer. Supported claims must use valid supplied citation IDs; insufficient evidence has one fixed representation. It also records the natural-language command-router boundary and adds OpenRouter to provider presence detection without authentication, adapter execution, or a live request.

The structured contract addresses the Gate B1 citation failure by taking citation placement away from model prose. It validates structure and reference existence, not semantic entailment. The natural-language router remains planned: local models will propose registered command IDs and typed arguments, while Node AI validates permissions and calls existing handlers.

Offline candidate verification: 46 focused tests passed before canonical installation. No model request, tool execution, routing-default change, or remote provider request occurred.

Before checkpointing, run the complete offline suite, stage only this phase, run the staged-index guard, and inspect the exact staged diff. Before any live command-router or structured-answer cohort, freeze the cases and obtain a new Gate B provider/model/request budget approval.
