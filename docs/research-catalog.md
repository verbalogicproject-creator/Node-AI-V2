# Model and retrieval research catalog

Observed 2026-09-12. The [JSON catalog](research-catalog.json) is the structured companion. Evidence labels are deliberate: **observed** means artifact/source inspection or executed validation; **documented** means a report was read but its result was not independently reproduced; **proposed** means future work.

## Portable source references

References use `alias/relative/path`. Configure aliases locally in an untracked mapping; do not embed workstation paths, keys, datasets or private examples into the catalog. The aliases are `node_ai`, `miner_state`, `production_studio`, `contextual_model`, `nlke_research`, `specialist_kg`, and `soup_research`. The first two belong to one research family. A missing root means unavailable evidence, not permission to substitute another graph.

All concrete source and artifact paths in this catalog were checked for existence during creation. The five SpecialistKG SHA256 values were independently recalculated and matched the research inventory. Safe model loading, read-only receipt queries and legacy manifest validation were performed by the research audit; other historical metrics remain documented claims.

## node ai graph embeddings

learned graph embeddings and deterministic representations.

- **observed:** Five node2vec run receipts specify 128 dimensions and 3 epochs.
- **observed:** Structural miner implements deterministic 50-dimensional random projection; dimensions and training-pair counts are not neural parameter counts.

Sources: `node_ai/tools/node2vec_embedding_miner.py`, `node_ai/tools/structural_embedding_miner.py`, `miner_state/miner_results.db`, `miner_state/projects/production-studio/miner_results.db`

Verification: Read-only SQLite receipt inspection; source inspection.

Qualification: Training receipts observed; current moved-graph index compatibility requires independent digest validation.

- Stored scalars do not include possible separate training context weights.
- Same-named 2086-node graphs have different edge counts and locations; do not merge identities.

| Run | Nodes | Edges | Training pairs | Stored embedding scalars |
|---|---:|---:|---:|---:|
| `node2vec_embed_20260910_235550_unified-kg` | 2086 | 6917 | 6641500 | 267008 |
| `node2vec_embed_20260911_060239_unified-kg` | 2086 | 233531 | 7666400 | 267008 |
| `node2vec_embed_20260911_053806_code-and-schema` | 288 | 536 | 1065600 | 36864 |
| `node2vec_embed_20260911_053849_design-and-verification` | 96 | 101 | 340400 | 12288 |
| `node2vec_embed_20260911_053859_docs-and-bench` | 150 | 262 | 555000 | 19200 |

Proposed reuse: Reproducible graph-embedding training and retrieval evaluation.

## production studio

integration consumer and evaluation fixtures.

- **observed:** Consumer sends node-ai-project-graph-query-v1 and validates node-ai-project-graph-results-v1.

Sources: `production_studio/kg-tools/query_repair_context.py`, `production_studio/benchmarks/kg-retrieval.v1.json`, `node_ai/PRODUCTION_STUDIO_BOUNDARY.md`

Verification: Source/fixture inspection only.

Qualification: Not independently rerun by the research audit.

- Current endpoint and fixture acceptance are separate integration tests.

Proposed reuse: Stable project-owned graph integration and bounded repair context.

## contextual model

representation and retrieval research.

- **documented:** Five retrieval modes, freshness, model/revision-bound neural indexing and qualification gates.
- **documented:** Census correction records embeddings associated with the wrong graph/database identity.

Sources: `contextual_model/design/IMPLEMENTATION-EVIDENCE.md`, `contextual_model/notes/census-correction-embeddings-2026-08-04.ngf.md`

Verification: Documentation read; historical tests and pilot numbers not rerun.

Qualification: Documented research evidence, not current benchmark qualification.

- Current model/runtime reproducibility not established.

Proposed reuse: Representation comparison and index identity gates.

## nlke research

classifier, GraphAgent and training-pipeline research.

- **observed:** Artifact-manifest validator passed: classifier 9 artifacts, GraphAgent-v0 3; zero errors/warnings.
- **documented:** Classifier contract: BertForSequenceClassification, hidden128, layers2, labels12, vocabulary876; 8100/900 synthetic train/eval rows and 14-row private stress set.
- **documented:** Classifier manifest reports synthetic macro-F1 0.9911 at step2000; README calls the experiment a negative result for natural-language coverage.
- **documented:** GraphAgent-v0 uses SmolLM2-135M-Instruct with unrecorded revision and 8694/966 synthetic train/eval rows.
- **documented:** GraphAgent-v1/v1.1 use SmolLM2-360M-Instruct revision cbcad7f4d160a10174f725b968ab6faf2a76399e; experiments HELD. Postmortem reports action accuracy16.2%, unsafe-call rate0.10→0.20, gates3/8→4/8; not reproduced here.
- **observed:** Newer v2 bundle materials exist; existence does not establish qualified training or deployment.

Sources: `nlke_research/experiments/validate_artifact_manifests.py`, `nlke_research/experiments/phone-intent-classifier/artifact-manifest.json`, `nlke_research/experiments/phone-intent-classifier/README.md`, `nlke_research/experiments/graphagent-v0/artifact-manifest.json`, `nlke_research/pipeline/README.md`, `nlke_research/pipeline/artifacts/graphagent-v1.1/POSTMORTEM.md`, `nlke_research/pipeline/artifacts/graphagent-v2/bundle/`

Verification: Existing manifest validator checked 12 artifacts; other evaluations read from source documentation.

Qualification: Research/negative-result evidence. No qualified final classifier or v2 deployment inferred.

- Do not infer 4.4M parameters from generic BERT-tiny naming with a different vocabulary.
- Postmortem capacity-floor claim is author interpretation.
- Owner-reported HTP speed is unqualified; inference support does not establish gradient-training support.

Proposed reuse: Reuse dataset review, grouped splits, artifact promotion and evaluation lessons; separately assess newer GraphAgent bundles.

## specialist kg

trained per-codebase contrastive text encoder.

- **observed:** Checkpoint contract: actual vocabulary947, d_model256, nhead4, layers2, max_len128, FFN512.
- **observed:** State dict1395200 scalars minus32768 positional-buffer scalars equals1362432 trainable parameters; 555×256 cache has142080 components.
- **observed:** V1 split metadata:1739 unordered groups,2998 train pairs,530 validation pairs, validation fraction0.15022675736961452.
- **observed:** Current train.py groups unordered pairs and selects checkpoint by validation loss; this does not establish historical epoch24 used current code.
- **observed:** Graph fusion is stateless with fixed eta after encoder training.

Sources: `specialist_kg/SpecialistKG-v0_2026-05-15.html`, `specialist_kg/code_kg_rag/model/architecture.py`, `specialist_kg/code_kg_rag/model/train.py`, `specialist_kg/train.log`

Verification: Both checkpoints safely loaded CPU weights_only=True; array allow_pickle=False; hashes and finite values checked.

Qualification: Trained artifacts observed; retrieval quality unqualified. V1 val_acc0.0 is material adverse evidence.

- Cache epoch/loss matches old checkpoint, not v1; metadata agreement lacks hash binding to exact weights, token order and graph content.
- Grouped reverse-pair exclusion does not establish unseen-node/codebase or natural-language generalization.
- No retraining, inference benchmark, ONNX export or ULTRA activation performed.

| Artifact | Identity and metadata |
|---|---|
| `specialist_kg/data/typer.model.pt` | SHA256 `4baf874375c17629823382e7cbeff5c80191b11e01b4f23c983e7fdc6d947f4a`; epoch 24 |
| `specialist_kg/data/typer.v1.model.pt` | SHA256 `134351edd6c2fb4f2f01234804ae7f88379dcab548db0821135f5872340488c1`; epoch 3; validation accuracy 0 |
| `specialist_kg/data/typer.tokenizer.json` | SHA256 `44dd4dd2b71f9afcc60b431b2900b16e7cbc48bd861669b130350672fedfeeb8` |
| `specialist_kg/data/typer.embeddings.npz` | SHA256 `fa3d0c3b4a40cc50636cb1b2fb8065c7186be2757ee7c4490aee60e9897b4067` |
| `specialist_kg/data/typer.embeddings.json` | SHA256 `ebf4af05fcadc0d91bbc8374a78dbeffdc468efd10dfc4430ce788a4984cf40f` |

The historical HTML is an additional research report, not the newest artifact truth. The validation-selected v1 checkpoint and split logic expand the earlier epoch24-only picture. Its zero validation accuracy means selection by validation loss does not establish a useful retrieval model.

Proposed reuse: Specialist encoder adapter with graph/tokenizer/checkpoint/cache identity and held-out retrieval evaluation.

## Soup research

Three local notes are available under the `soup_research` alias: `docs/soup-adapter-research.md`, `docs/soup-impact-on-custom-models.md`, and `docs/soup-5-easy-fine-tuning-wins.md`. The alias refers to the notes' containing project; its loader implementation remains excluded.

The notes distinguish configuration manifests and dtype diagnostics from proposed packing, activation checkpointing and chunked-loss changes. Their projected device performance is not a measured baseline. Several numeric claims differ between notes; preserve those uncertainties. An mmap histogram alone does not establish actual tensor dtype during training.

Stage 2 should test each optimization against explicit backend capabilities, held-out quality, checkpoint correctness, peak memory, throughput and thermal behavior. Inference acceleration does not prove training support. No training or loader changes were performed in Stage 1.
