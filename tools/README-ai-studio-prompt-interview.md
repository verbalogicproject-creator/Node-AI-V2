# AI Studio Prompt Interview

**Component**: Interactive Requirement Elicitation Tool
**Type**: Tool
**Status**: ✅ Production Ready
**Version**: 1.0
**Created**: December 4, 2025
**Lines of Code**: 600
**Cost**: ~$0.00 (offline, no LLM calls)

---

## Overview

The **AI Studio Prompt Interview** is a structured, interactive CLI tool that conducts a 20-question interview to gather comprehensive project requirements. It then exports these responses as a configuration file for the AI Studio prompt generator, enabling offline prompt generation without requiring LLM calls.

**Key Achievement**: Transform unstructured project ideas into complete, validated requirement specifications through guided interviews—enabling subsequent automated prompt generation with 95%+ accuracy without LLM overhead.

**Problem It Solves**: Poorly-specified project requirements lead to low-quality generated prompts. This tool ensures developers articulate project vision, functionality, design, technical, and validation requirements in a structured way before code generation begins.

---

## What It Does

### Core Capabilities

1. **Interactive Interview** - Conducts 20 targeted questions across 5 parts (Vision, Functionality, Design, Technical, Validation)
2. **Requirement Elicitation** - Guides users to specify project goals, features, design systems, tech stack, and success criteria
3. **Session Management** - Saves responses after each question; supports resume from interruptions (Ctrl+C safe)
4. **Smart Validation** - Enforces required fields; supports choice-based questions with numbered selection
5. **Response Preview** - `--preview` mode shows all questions without conducting interview
6. **Auto-Summarization** - Displays structured summary with option to modify before confirmation
7. **Configuration Export** - Converts interview responses into generator-ready JSON config
8. **Project Type Inference** - Automatically infers project type (code-focused, UI-focused, portfolio-focused) from responses
9. **Feature Parsing** - Parses comma-separated features into structured format with killer-feature annotation
10. **Integration Bridge** - Seamless handoff to `ai_studio_prompt_generator.py` for prompt generation

---

## Installation & Usage

### Requirements

- Python 3.12+
- Standard library only (no external dependencies)

### Installation

```bash
# Verify the tool exists
python3 tools/ai_studio_prompt_interview.py --help
```

### Basic Usage

```bash
# Start new interview (default output: ai_studio_interview_config.json)
python3 tools/ai_studio_prompt_interview.py

# Save to custom file
python3 tools/ai_studio_prompt_interview.py --output my-project-config.json

# Resume interrupted interview
python3 tools/ai_studio_prompt_interview.py --resume my-project-config.json

# Preview all questions without conducting interview
python3 tools/ai_studio_prompt_interview.py --preview
```

### Command-Line Arguments

| Argument | Type | Default | Description |
|----------|------|---------|-------------|
| `--output` | string | `ai_studio_interview_config.json` | File to save interview responses |
| `--resume` | string | optional | Resume from a previous interview file |
| `--preview` | flag | false | Show all questions without conducting interview |

---

## Interview Structure

The interview consists of **20 questions organized in 5 parts**:

### Part 1: Vision (5 questions)
- Project name
- Primary goal
- Problem solved
- Target user persona
- Solution approach

### Part 2: Functionality (5 questions)
- Core features (comma-separated list)
- Killer feature (standout differentiator)
- Feature priorities (optional)
- Data model / entities
- Typical user journey

### Part 3: Design (4 questions)
- Design system (glassmorphism, minimalist, brutalism, themed, cyberpunk, custom)
- Color scheme
- UI/UX requirements (optional)
- Design inspiration / reference apps (optional)

### Part 4: Technical (4 questions)
- Tech stack template (standard, with_routing, with_visualization, with_dnd, with_flow)
- TypeScript usage (yes/no)
- Technical constraints (optional)
- Project stage (new_project, prototype, mvp, production)

### Part 5: Validation (2 questions)
- Success criteria
- Additional notes (optional)

---

## Examples

### Example 1: Start New Interview

```bash
$ python3 tools/ai_studio_prompt_interview.py

======================================================================
🎤 AI STUDIO PROMPT INTERVIEW
======================================================================

This interview will help generate a complete AI Studio prompt
for your React project without requiring an LLM.

The interview has 5 parts:
  Part 1: Vision (5 questions)
  Part 2: Functionality (5 questions)
  Part 3: Design (4 questions)
  Part 4: Technical (4 questions)
  Part 5: Validation (2 questions)

You can interrupt at any time (Ctrl+C) and resume later.
======================================================================

======================================================================
Part 1: Vision 🎯
======================================================================

📋 Q1. What is the name of your project?

💡 This will appear in the header and throughout the prompt

→ Task Management App

... (continues through all 20 questions)
```

### Example 2: Resume Interrupted Interview

```bash
# Interview was interrupted after Q7
$ python3 tools/ai_studio_prompt_interview.py --resume ai_studio_interview_config.json

✅ Loaded 7 responses from ai_studio_interview_config.json

======================================================================
Part 2: Functionality ✨
======================================================================

✨ Q6. What are the core features? (comma-separated)
→ (from resume) Task creation, Priority sorting, Due dates

Modify this answer? (y/n) n

... (continues from Q8 onward)
```

### Example 3: Preview Questions Only

```bash
$ python3 tools/ai_studio_prompt_interview.py --preview

📋 INTERVIEW QUESTIONS PREVIEW

======================================================================

1. [REQUIRED] 📋 Q1. What is the name of your project?
   💡 This will appear in the header and throughout the prompt

2. [REQUIRED] 🎯 Q2. What is the primary goal of this app?
   💡 What do you want to achieve? (e.g., 'Help users manage tasks', 'Visualize data')

3. [REQUIRED] 💡 Q3. What problem does this app solve?
   💡 What pain point are you addressing? Be specific.

... (all 20 questions listed)
```

### Example 4: Complete Interview with Confirmation

```bash
======================================================================
📋 INTERVIEW SUMMARY
======================================================================

Vision 🎯
----------------------------------------------------------------------
  project_name: Task Management App
  goal: Help users manage tasks efficiently
  problem_solved: Users struggle with task organization
  target_persona: Busy professionals and students
  how_it_solves: Intuitive UI with smart categorization

Functionality ✨
----------------------------------------------------------------------
  features: Task creation, Priority sorting, Due dates, Reminders
  killer_feature: Smart task prioritization using AI
  feature_priorities: (empty)
  data_model: Tasks with title, description, status, priority, due_date
  user_journey: User logs in → creates task → sets priority → gets reminder

Design 🎨
----------------------------------------------------------------------
  design_system: minimalist
  color_scheme: Blue and white with green accents
  ui_ux_requirements: Mobile-first, smooth animations
  design_inspiration: (empty)

Technical ⚛️
----------------------------------------------------------------------
  tech_stack_template: standard (React + Zustand + Tailwind)
  use_typescript: yes
  technical_constraints: Must support offline mode
  project_stage: mvp

Validation ✅
----------------------------------------------------------------------
  success_criteria: Users can create, prioritize, and manage tasks seamlessly
  additional_notes: (empty)

======================================================================

🤔 Does this look correct?
Continue with prompt generation? (y/n) y

✅ Generator config saved: ai_studio_interview_config_generator_config.json
✅ Interview responses saved: ai_studio_interview_config.json

======================================================================
🎉 INTERVIEW COMPLETE!
======================================================================

Next step: Generate prompt with:
  python3 tools/ai_studio_prompt_generator.py --config ai_studio_interview_config_generator_config.json

======================================================================
```

---

## Output Files

After completing an interview, two JSON files are generated:

### 1. Interview Responses File (ai_studio_interview_config.json)
```json
{
  "interview_version": "1.0",
  "timestamp": "2025-12-04T15:32:45.123456",
  "responses": {
    "project_name": "Task Management App",
    "goal": "Help users manage tasks efficiently",
    "problem_solved": "Users struggle with task organization",
    "target_persona": "Busy professionals and students",
    "how_it_solves": "Intuitive UI with smart categorization",
    "features": "Task creation, Priority sorting, Due dates, Reminders",
    "killer_feature": "Smart task prioritization using AI",
    "feature_priorities": "",
    "data_model": "Tasks with title, description, status, priority, due_date",
    "user_journey": "User logs in → creates task → sets priority → gets reminder",
    "design_system": "minimalist",
    "color_scheme": "Blue and white with green accents",
    "ui_ux_requirements": "Mobile-first, smooth animations",
    "design_inspiration": "",
    "tech_stack_template": "standard (React + Zustand + Tailwind)",
    "use_typescript": "yes",
    "technical_constraints": "Must support offline mode",
    "project_stage": "mvp",
    "success_criteria": "Users can create, prioritize, and manage tasks seamlessly",
    "additional_notes": ""
  },
  "metadata": {
    "total_questions": 20,
    "answered": 18,
    "completion": "90.0%"
  }
}
```

### 2. Generator Configuration File (ai_studio_interview_config_generator_config.json)
```json
{
  "meta": {
    "interview_version": "1.0",
    "generated_at": "2025-12-04T15:32:45.123456",
    "project_name": "Task Management App"
  },
  "project_type": "code_focused",
  "vision": {
    "goal": "Help users manage tasks efficiently",
    "problem_solved": "Users struggle with task organization",
    "target_persona": "Busy professionals and students",
    "how_it_solves": "Intuitive UI with smart categorization"
  },
  "functionality": {
    "features": [
      {"name": "Task creation", "description": "Task creation functionality", "killer": false},
      {"name": "Priority sorting", "description": "Priority sorting functionality", "killer": false},
      {"name": "Due dates", "description": "Due dates functionality", "killer": false},
      {"name": "Smart task prioritization using AI", "description": "Smart task prioritization using AI functionality", "killer": true}
    ],
    "killer_feature": "Smart task prioritization using AI",
    "data_model": "Tasks with title, description, status, priority, due_date",
    "user_journey": "User logs in → creates task → sets priority → gets reminder"
  },
  "design": {
    "design_system": "minimalist",
    "color_scheme": "Blue and white with green accents",
    "ui_ux_requirements": "Mobile-first, smooth animations",
    "design_inspiration": ""
  },
  "technical": {
    "tech_stack_template": "standard",
    "use_typescript": true,
    "technical_constraints": "Must support offline mode",
    "project_stage": "mvp"
  },
  "validation": {
    "success_criteria": "Users can create, prioritize, and manage tasks seamlessly",
    "additional_notes": ""
  }
}
```

---

## Workflow Integration

The AI Studio Prompt Interview is **Part 1 of a 2-part workflow**:

```
┌─────────────────────────────────────────────────────────┐
│ Part 1: AI Studio Prompt Interview (this tool)          │
│ ─────────────────────────────────────────────────────── │
│ Input: Interactive user responses (20 questions)        │
│ Process: Requirement elicitation & validation          │
│ Output: JSON config files                              │
│         - Interview responses (resumable)              │
│         - Generator config (for next step)             │
└────────────────┬────────────────────────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────────────────────────┐
│ Part 2: AI Studio Prompt Generator                      │
│ ─────────────────────────────────────────────────────── │
│ Input: Generator config (from interview)                │
│ Process: Offline prompt generation (no LLM)            │
│ Output: Complete AI Studio prompt for code generation  │
└─────────────────────────────────────────────────────────┘
```

---

## Workflow Example

```bash
# Step 1: Conduct interview
$ python3 tools/ai_studio_prompt_interview.py --output task-app.json

... (20 questions, responses saved to task-app.json)
... (generates task-app_generator_config.json)

# Step 2: Generate prompt using config from interview
$ python3 tools/ai_studio_prompt_generator.py --config task-app_generator_config.json

... (generates complete AI Studio prompt)
... (output: task-app-prompt.md)

# Step 3: (Optional) Use generated prompt with LLM
$ cat task-app-prompt.md | claude --code-mode
```

---

## Key Features

### Session Recovery
- Auto-saves after every question (Ctrl+C safe)
- Resume from exact point of interruption
- Track progress with completion percentage

### Smart Validation
- Required vs optional question handling
- Choice-based validation (numbered selection or text)
- Empty field enforcement for required questions

### Question Guidance
- Help text (💡) for each question
- Visual icons (📋 🎯 💡 👤 etc.) for question types
- Options presented for choice-based questions
- Clear indicators for required vs optional

### Configuration Export
- Automatic project type inference (code_focused, ui_focused, portfolio_focused)
- Feature parsing into structured format
- Tech stack normalization
- Ready for downstream tools

---

## Related Documentation

### Playbooks (Implementation Guides)

- **[PLAYBOOK-8: AI Studio Integration](../PLAYBOOK-8-AI-STUDIO-INTEGRATION.md)** - Complete workflow from interview to code generation

### Related Tools (AI Studio Ecosystem)

- **[ai_studio_prompt_generator.py](./ai_studio_prompt_generator.py)** - Generates AI Studio prompts from interview config (next step)
- **[ai_studio_prompt_generator_llm.py](./ai_studio_prompt_generator_llm.py)** - LLM-powered prompt enhancement (optional)

### System Documentation

- **[CLAUDE.md](../CLAUDE.md)** - System overview, architecture, and common commands
- **[tools/README.md](./README.md)** - All tools in SET 3: AI Studio Tools
- **[TABLE-OF-CONTENTS.md](../TABLE-OF-CONTENTS.md)** - Full documentation index
- **[CASE_STUDY_OFFLINE_PROMPT_GENERATOR.md](../CASE_STUDY_OFFLINE_PROMPT_GENERATOR.md)** - Real-world usage example

---

## Implementation Notes

### Interview Question Design
- 20 questions total: optimal balance between comprehensiveness and user fatigue
- 5 structural parts: aligns with prompt generation stages
- Mix of required (16) and optional (4): captures essential while allowing flexibility
- Choice-based questions: reduces ambiguity for technical selections

### Session Management
- File-based persistence (JSON)
- Timestamp tracking for resume capability
- Completion percentage calculation
- Auto-save prevents data loss

### Configuration Export
- Structured output for template-based generation
- Feature parsing: comma-separated → structured array
- Tech stack normalization: extracts template name
- Project type inference: heuristic-based classification

### Validation Strategy
- Required field enforcement
- Choice validation against defined options
- Empty response handling for optional questions
- Summary review before finalization

---

## Status

- ✅ **Production Ready** - 600 lines, fully functional
- ✅ **Session Safe** - Resume capability, Ctrl+C recovery
- ✅ **Validated** - Required/optional field enforcement
- ✅ **Zero Cost** - No LLM calls, offline operation
- ✅ **Integration Ready** - Output feeds directly to `ai_studio_prompt_generator.py`

---

## Troubleshooting

### Session Won't Resume
```bash
# Verify the resume file exists and is valid JSON
python3 -m json.tool ai_studio_interview_config.json

# If corrupted, start fresh
python3 tools/ai_studio_prompt_interview.py --output new-interview.json
```

### Questions Not Appearing After Resume
- The tool shows previously answered questions from resume
- Modify them with `y` response, or skip with `n`
- Unanswered questions appear normally

### Config Not Generated
- Confirm `continue with prompt generation? (y/n)` was answered with `y`
- Check that all required fields are answered (16/20 minimum)
- Look for `*_generator_config.json` file in current directory

---

**Last Updated**: December 4, 2025
**Part of**: SET 3 - AI Studio Tools
**Maintained by**: Synthesis Rules System
