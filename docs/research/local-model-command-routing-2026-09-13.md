# Local-model command-routing source check — 2026-09-13

Source method: `hf` CLI 1.19.0 against official Hugging Face organization repositories. This checks upstream model-family claims; it does not establish the provenance or runtime behavior of the owner's GGUF conversions.

| Candidate | Official revision inspected | Relevant upstream evidence | Node AI interpretation |
|---|---|---|---|
| Qwen3.5 2B | `Qwen/Qwen3.5-2B@15852e8c16360a2fea060d615a32b45270f8a8fc` | Official chat template contains a typed tool-call representation; card documents tool-use parser configurations and Qwen-Agent integration. | Strong first candidate for bounded intent/slot and registered-tool proposal tests. Current GGUF/llama.cpp tool-call transport remains unqualified. |
| Qwen3.5 4B | `Qwen/Qwen3.5-4B@851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a` | Card documents tool calling, agent usage, and `qwen3_coder` parser configurations. | Likely comparison candidate when the owner serves it; any improvement over 2B must be measured on the same frozen cohort. |
| Phi-4-mini-instruct | `microsoft/Phi-4-mini-instruct@cfbefacb99257ffa30c83adab238a50856ac3083` | Official card describes function-calling post-training and a JSON tool-enabled chat format. It also warns that the model's size limits factual storage and suggests RAG. | Candidate for routing, logic, and structured tool proposals; local GGUF template compatibility must be tested. |
| Qwen2.5-3B-Instruct | `Qwen/Qwen2.5-3B-Instruct@aa8e72537993ba99e69dfaafa59ed015b17504d1` | Official card emphasizes instruction following and JSON structured output; official tokenizer template includes tool-call records. | Candidate baseline for strict JSON intent/argument extraction. |

The safest shared design is a provider-independent JSON proposal validated against Node AI's own command registry. Native tool-call parsers may later become optimized adapters, but they must not define the core contract. Model cards are capability hypotheses; frozen local tests determine actual use.

Official sources:

- https://huggingface.co/Qwen/Qwen3.5-2B
- https://huggingface.co/Qwen/Qwen3.5-4B
- https://huggingface.co/microsoft/Phi-4-mini-instruct
- https://huggingface.co/Qwen/Qwen2.5-3B-Instruct
