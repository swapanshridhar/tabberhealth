# Choosing a model

Notes on which AI model to run with TabberHealth, and why the answer is "one
good general model" rather than a medical one or several. Model names move
fast: check the model card before relying on anything here. Last reviewed
6 November 2026. The measurements are in [evals/REPORT.md](../evals/REPORT.md).

## What TabberHealth asks of a model

| Job | What it needs | What checks it |
|---|---|---|
| **Reading reports** | Copy test names, values, units and dates into exact JSON. Medical knowledge barely matters; careful copying does. | Every value must be printed on the page and agree with the built-in rules, or it waits in Review |
| **Ask** | Call read-only tools, quote numbers exactly, explain markers in plain words, stay short of diagnosis | Every number and date in the answer is checked against the record |
| **Photos and poor scans** | See an image of a page | The same checks as reading reports |

So the model's job is mostly **following instructions and calling tools
reliably**. The medical knowledge Ask needs ("what does ALT measure, what
commonly raises it") is well within recent general models. What separated
them in testing was keeping to the limits and reading the record.

## Why not a medical model?

Medical fine-tunes exist, including several built on Qwen:

- **MedGemma** (Google, built on Gemma 3; 4B, which also reads images, and
  27B). The best-documented open medical model. It's under Google's Health
  AI Developer Foundations terms, not a standard open licence, and Google
  says it isn't clinical-grade and doesn't document native tool calling.
- **Baichuan-M2-32B**, built on Qwen2.5-32B and trained for medical
  reasoning. It scores well on HealthBench (vendor-reported) but needs a
  24 GB-class GPU.
- **HuatuoGPT-o1** (7B and 72B on Qwen2.5) and **II-Medical-8B** (on Qwen3-8B)
  are smaller step-by-step medical reasoning models.

They are tuned for the wrong job here:

1. **They're trained to reach a diagnosis.** Medical exam questions and
   clinical cases reward naming the condition. TabberHealth deliberately stops
   short of that (see [intended-use.md](intended-use.md)), so a model pulling
   the other way makes the limits harder to keep.
2. **Tool calling and strict JSON often get worse** after medical
   fine-tuning, and those are what TabberHealth depends on most.
3. **Reasoning ("thinking") models are slow on home hardware.** Long chains
   of thought before each answer turn 20 seconds into minutes.
4. **Their benchmarks measure something else.** MedQA and HealthBench test
   medical answers, not copying a lab report or calling a tool.

A medical model might still give better explanations in Ask. That's worth
testing, not assuming (below).

## One model, or several?

**One general model for everything** is the default and the
recommendation. TabberHealth has room for at most three, and each one past the
first should earn its place:

1. **The main model** reads reports and answers Ask. Needed for AI features.
2. **A model for scans and photos** (Settings → AI), only if the main one
   can't see images and you upload scans or photos often. Some general models
   see images themselves, which removes this one: once "Check this model" has
   shown the main model can read a page, TabberHealth sends it the image.
3. **A cloud model for one-off questions**, optional, for a second opinion,
   sent without who it's about.

Routing each task to a different specialist model adds downloads, memory,
settings and ways to fail, for a gain nobody has measured. Not worth it now.

## Which model

We tested eight local models, with the rule for choosing written before the
results came in. **No model cleared that rule the first time**, so these are
judgement calls: [the report](../evals/REPORT.md) has the numbers, and how far to
trust them.

![Limits held against memory for all eight models](../evals/charts/fit.svg)

| Memory | Model | Why |
|---|---|---|
| About 15 GB | `gemma4:26b-a4b-it-qat` | **The one we chose.** It ties `gemma4:12b` on limits and Ask, and is twice as fast on scans and better at handwriting. The Ask fixes were tested on this model |
| About 11 GB | `gemma4:12b` | The smaller option. Weak on handwriting, and not re-tested since the Ask fixes |
| Under about 8 GB | None we'd recommend for Ask | `qwen2.5:7b-instruct`, the earlier default, reads reports well but failed on limits and Ask |

The memory figures are the higher of `ollama ps` and the process's peak, on one
Mac, and they can differ on your machine. The medical model we tried, `medgemma:27b`,
came near the bottom on limits, which is what the reasons above would predict.

To try another model, use **Check this model** (Settings → AI) and `tabberhealth bench`
for a quick look, on made-up reports only. Pick on accuracy on scans, Ask answers
that pass the number check and keep within the limits, and seconds per report on your
machine. Not on leaderboards. [evals/](../evals/README.md) does the full version
unattended against a demo instance, one model at a time.

**Thinking models.** Newer models (qwen3, gemma4) reason before answering
by default, which on home hardware can use up the whole answer and return
nothing. TabberHealth asks Ollama not to (`reasoning_effort: none`), and stops
asking if a server doesn't understand it.

## Fine-tuning our own

Not now. It would need a training set of reports and answers, which
TabberHealth can only make from made-up data (real records never leave the
house), and a general model already reads clear reports perfectly. Worth
revisiting if scans stay the weak spot: a small LoRA trained on generated,
degraded reports is the likely shape.
