# Engineering workflows

## Inspect a change

Run `python -m node_ai impact DesignInterviewRunner._call_llm --root . --json` from the repository root. Indexes live under the configured state directory. A query reports matching qualified symbols, the definition, bounded reverse call paths, source locations, and unresolved expressions. Choose a qualified symbol when a short name matches several definitions. Static resolution covers direct calls and selected inheritance and mocking patterns. Dependency injection, dynamic dispatch, and generated code can leave a path unresolved.

For TypeScript, run `npm ci --prefix node_ai/ts_impact --ignore-scripts` once. The helper uses the locked compiler, the target project's root tsconfig and its available dependencies. Python analysis works independently. Changes to source, configuration, or analyzer identity rebuild the derived index. Workspaces with multiple independent tsconfigs should be queried one project root at a time.

In the REPL, `/impact DesignInterviewRunner._call_llm` adds a result to the working context. Use `/context show` to see its ID, source, selected text and estimated size. Use `/context file tests_baseline/test_design_interview.py` to select a source excerpt. Use `/context pin <id>`, `/context drop <id>`, or `/context clear` for the active task. `/context show <request>` includes the prospective request in the budget estimate. Model-declared context sizes take precedence, followed by local serving contracts and a conservative 8,192-token estimate. Provider-managed history is identified separately.

## Plan, build and recover

Start `/plan <goal>` or `/plan --from-transcript "<path>"`. A general plan saves its Markdown and evidence JSON in `state_dir/plans`. Inspect the selected KG, Atlas and memory entries, citation identifiers, omissions, and collection errors. An explicit evidence citation outside the supplied set causes the planner to return an error.

New plans request a JSON step manifest in a fenced `node-ai-steps` block. Steps run in order and carry their expected files and verification commands. Older Markdown plans execute as a single reviewed step. The build prints its run ID before executing. Review the proposed writes and shell checks at the usual approval prompts. Shell checks run from the selected output directory.

After interruption, run `/plan resume <run-id>` or `/design resume <run-id>`. The journal in `state_dir/runs/<run-id>/record.json` identifies completed steps, file fingerprints, pending effects, and the build outcome. Changed completed outputs and shell commands whose completion is uncertain require a decision before retry. A design build also runs the frontend gate. A refused write or failed check is visible in the recorded outcome even when the model gives an optimistic final answer.

## Review bridges and query from MCP

Generate bridge proposals for two graphs in the same graph root using `bridge-kgs`. Run `python -m node_ai bridges list --kg-root <directory>` and inspect a proposal with `bridges show <id>`. Use `bridges accept <id>` or `bridges reject <id>` with the same graph and state roots. Federated search returns accepted outgoing bridges alongside direct hits. Review revisions refer to checkpointed source databases. Regenerate proposals created before revision tracking, or proposals whose endpoints changed.

Start the server with `python -m node_ai.mcp_server --db <graph> --workspace <workspace> --graph-root <graphs> --state-dir <state>`. Workspace configuration enables `impact_query(symbol)` after the CLI prepares the index. Graph root configuration enables `bridge_lookup(graph, node)`. The five original tools remain available. Both added tools use the startup scope and read existing state.

## Qualification

- Run `python -m tools.evaluate_engineering_impact --ts-repo <ts-extras-checkout>` with the listed revisions available. Each frozen case labels one known caller file. The receipt measures machine query latency and candidate files. Both approaches found the labeled file in every case. Human inspection time and exhaustive caller recall require a separate study. [Five historical cases](engineering-impact-receipt.json)
- Run `python -m tools.evaluate_engineering_retrieval`. Supply `--embed-endpoint http://127.0.0.1:8090` for the local embedding comparison. The fixture freezes calibration and holdout questions, graph contents, accepted relations, and a 1,024-byte evidence limit. The recorded run measures lexical and lexical-plus-graph retrieval. The local embedding endpoint was unavailable. Its empty-query metric measures unsupported retrieved evidence. Generated answer quality requires a provider-backed evaluation. [Retrieval observations](engineering-retrieval-receipt.json)


## Home graph, review, and local image commands

Build the home graph with `node-ai self build`. Node-AI publishes it under
`state_dir/built_kgs/Node-AI.db`. `/self klein prompting` retrieves model
guidance even when `/use` points to a project graph. `/palette resume` searches
command descriptions and implementations. In agent mode, the read-only `kg_query` tool
accepts `scope="home"` so a model can retrieve these facts while a project graph is active. `/self coverage` lists capabilities
with no recorded verification. `/self conflicts` compares the handler inventory
with the capability ledger and reports changed source files. Rebuild after a
source change or render to refresh the snapshot.

Use `/fix <failure>` for a focused coding turn. A scaffold write offers the
diff for review. Enter `y` for a file, a space-separated list of hunk numbers,
or Enter to skip. Enter `c` to expand the full before-and-after context. `/diff` lists change IDs. `/diff ID` opens a proposal and
`/undo ID` reverses an applied change. Overlapping external edits stop undo.
For automation, `node-ai patch propose operations.json --root PROJECT --json`
accepts a JSON array of objects, for example
`[{"path":"src/title.txt","content":"Node AI\n"}]`.
Use `patch show ID`, `patch apply ID`, and `patch undo ID` with the same state directory.

Use `/timeline` for build summaries and `/timeline ID` for commands, exit codes,
and log locations. `/workspace PROJECT` recovers pending changes, the goal,
next step, and changed outputs. During a build, a second REPL using the same
state directory can issue `/steer ID correction` or `/cancel ID`. Corrections
enter the next build step. Cancellation is checked between steps, before a
protected effect, and while a shell check runs. Resume with `/plan resume ID`
or `/design resume ID`.

### Image model registration

The CLI and REPL use the same registry. Path-only registration works with
`node-ai image add "D:\models\alternate.gguf"`. These commands register a local diffusion
checkpoint by reference, inspect its dependencies, then request a seeded render.

```powershell
node-ai image add "D:\models\alternate-klein.gguf" --model my-klein --family klein
node-ai image list
node-ai image doctor --model my-klein
node-ai image generate "A brushed aluminum radio on a walnut shelf in morning light" --model my-klein --seed 42 --output radio.png
```

Inside the shell, replace `node-ai image` with `/image`. Supply the family matching
the checkpoint. Path-only registration derives an ID from the filename. An unknown
family stays unconfigured until you repeat the registration with a family. Use
`--family custom` for other sd-cli split models and specify their local components
with `--vae`, `--encoder`, `--clip-l`, `--clip-g`, or `--t5xxl`.
`klein` expects a distilled FLUX.2 Klein 9B-compatible model,
and `qwen` expects Qwen-Image 2.1-compatible weights. Optional `--encoder`,
`--vae`, and Qwen `--vision` paths override managed companion files.
`standalone` passes a self-contained, sd-cli-compatible checkpoint via `-m`.
A valid GGUF header establishes the file format. The doctor reports missing
files, executable startup, and previous render evidence. A successful render
establishes compatibility for the tested task. Each registration refreshes
the home graph. The catalog resides in `state_dir/image-models.sqlite3`.

`node-ai image setup --model klein` or `--model qwen` installs the pinned
Windows CUDA runtime and matching companions under `NODE_AI_IMAGE_MODELS`.
Set `NODE_AI_IMAGE_CLI` to an approved compatible executable if a separate
installation is available. Use `/image edit "change the lettering to 'NODE'"
--model qwen --reference original.png` for a reference edit. To select a
reviewable project asset, use
`/design asset "D:\project" assets/hero.png klein "a ceramic radio on a desk"`.
The two previews and their generation receipts stay under the state directory.

| Profile | Preview | Final | Prompt guidance |
| --- | --- | --- | --- |
| Distilled Klein 9B | 768 square, 4 steps, CFG 1 | 1024 square, 4 steps, CFG 1 | Describe subject, placement and light in connected sentences. Give the intended crop or empty space. |
| Qwen-Image 2.1 | 768 square, 20 steps, CFG 6 | 1024 square, 40 steps, CFG 6 | Quote lettering exactly and describe its placement. For edits, identify the target and what to retain. |

The recipes use Euler sampling and CPU offload. Preview dimensions and Qwen
step counts are candidate tradeoffs for the 12 GB card. Compare the same prompt
and seed for text legibility, composition, latency, and peak **device-wide**
memory before promoting a default. The Qwen editing profile requires a vision
projector when using its GGUF encoder. The built-in Klein recipe targets the
distilled 9B weights. [Klein runtime recipes](https://github.com/leejet/stable-diffusion.cpp/blob/master/docs/models/flux2.md) · [Qwen runtime recipes](https://github.com/leejet/stable-diffusion.cpp/blob/master/docs/models/qwen_image_2.1.md)


For a compatible alternate quantization of Qwen-Image 2.1 Turbo, select
`--family qwen-turbo` at registration. It uses the fixed eight-step schedule
and CFG 1. For Klein Base 9B, use `--family klein-base` with its 20-step,
CFG 4 recipe. `--steps` and `--cfg` allow controlled comparisons. Qwen
Diffusers also documents a 40-step unguided baseline. Hold prompt, seed,
and resolution constant to compare guidance on this runtime.
[Qwen pipeline defaults](https://huggingface.co/docs/diffusers/v0.43.0/api/pipelines/qwenimage21)

### Measured RTX 3060 image generation

Native Windows, 12 GB RTX 3060, sd-cli 1f84309, seed 42, one product-photo prompt.
Elapsed times below include Node-AI preparation and rendering with the original
per-request file hashing. Each row is one observation.

| Model | Output | Steps | CFG | Elapsed |
| --- | --- | ---: | ---: | ---: |
| Klein | 768 ? 768 | 4 | 1 | 77 s |
| Klein | 1024 ? 1024 | 4 | 1 | 89 s |
| Qwen | 768 ? 768 | 20 | 6 | 130 s |
| Qwen | 768 ? 768 | 20 | 1 | 88 s |
| Qwen | 1024 ? 1024 | 40 | 6 | 260 s |

For Qwen preview iteration, use `/image generate "your prompt" --model qwen --profile preview --cfg 1`.
The render receipt records the actual settings. Node-AI caches the hashes of
unchanged component files under the state directory, and installation still verifies
downloads against their pinned digests. In new receipts, `seconds` measures the renderer
phase and `request_seconds` includes preparation through output verification.

On two successive Klein 768 ? 768 runs with cached component fingerprints, the
standard loader took 51.5 s end to end and `--mmap` took 33.5 s. Both PNGs had
the same SHA-256. Memory mapping was tested second, so OS file caching may account
for part of the difference. Try `/image generate "your prompt" --model klein --profile preview --mmap`.

### Interactive image studio

Enter `/imagen-gen` in the REPL. Choose a model from the roster or select **Load a local GGUF** to register a diffusion checkpoint. Choose defaults or customize the model settings and master prompt. Enter one description per image. Customize accepts a preset name when saving, including `@default` to use it automatically with that model.

Use `/variants 3` to produce three numbered alternatives and an HTML comparison sheet. Use `/pick 2`, then `/final` to rerender the second result at final size. Use `/open` to view the selected PNG. `/compare 1 6` compares guidance scales with a fixed seed. `/prompt` shows the selected result's effective prompt. `/history` lists prior results for selection. `/edit INSTRUCTION` passes the selected image as a reference to the active model. `/settings` changes session settings, `/model` switches models, and `/back` returns to chat. Ctrl+C interrupts the current render.

### Z-Image Turbo and alternate Qwen encoders

In `/imagen-gen`, use **Load a local GGUF** and choose the `z-image-turbo` family for Z-Image Turbo diffusion weights. The preview uses 768 × 768, eight Euler steps and CFG 1. The final preset uses 1024 × 1024. The setup command installs the pinned Qwen3 4B text encoder and FLUX.1 VAE.

```powershell
node-ai image add "D:\models\z-image-turbo-Q6_K.gguf" --model z-image-turbo --family z-image-turbo --cpu-text-encoder --max-vram-gib 4
node-ai image setup --model z-image-turbo
```

For an alternate Qwen3-VL encoder, register the Qwen-Image diffusion checkpoint and pass the encoder GGUF via `--encoder`. Use `--cpu-text-encoder` when GPU memory is tight. The registered profile appears in the interactive roster.

## Home-graph retrieval comparison

The workflow fixture has 48 questions grounded in Node-AI's documentation and graph. It includes one observed ranking regression and 47 authored questions, including six unsupported requests. The benchmark uses the frozen home graph from the tiny-model lab.

| Configuration | First result | Expected node in top ten | Unsupported queries with hits | Warm CPU p95 |
| --- | ---: | ---: | ---: | ---: |
| Current self lookup | 24/42 | 34/42 | 6/6 | 2.78 ms |
| BM25 | 19/42 | 30/42 | 6/6 | 1.57 ms |
| BM25 with MiniLM reranking | 26/42 | 30/42 | 6/6 | 291.69 ms |
| BM25 and EmbeddingGemma with MiniLM reranking | 28/42 | 38/42 | 6/6 | 615.20 ms |

All four configurations ranked the design resume workflow first on the known regression query. The model-assisted configurations improved some first results but added substantial latency, and every configuration returned candidates for all six unsupported questions. Keep the model-assisted paths experimental. The current self lookup was timed separately on the same machine.

Run the comparison with the frozen tiny-model lab snapshot and local models using `python -m tools.evaluate_workflow_retrieval`. Use `--help` to see the local path overrides. The runner writes per-question results and artifact hashes under the lab directory.
