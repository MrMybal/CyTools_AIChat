---
id: overview
title: CyTools_AIChat
description: Chat with connected agent CLIs, HTTP providers or a local GGUF model. Keep separate conversations in tabs and add dictation or spoken replies when their engines are installed.
section: Guide
order: 0
previous:
next: installation#start
revision: 24a84891136d46c6
---

Chat with connected agent CLIs, HTTP providers or a local GGUF model. Keep separate conversations in tabs and add dictation or spoken replies when their engines are installed.

## Getting started {#getting-started}

Work through this sequence with a short or disposable example before running a large job.

```steps
{"items": [{"title": "Connect a provider", "body": "Open Providers and run detection. Select a provider that is installed and authenticated, or configure its API connection.", "result": "The provider is available in the conversation selector.", "troubleshooting": "Check the provider’s status in **Providers**. Sign in with that provider’s own application if it requires an account."}, {"title": "Choose the model", "body": "For a local model, install the CPU or CUDA engine and compatible weights from Models. Check the selected provider and model in the conversation header.", "result": "The conversation header shows the provider and model that will answer.", "troubleshooting": "For llama.cpp, verify that the engine and the selected model are installed."}, {"title": "Send a test message", "body": "Create a conversation tab, enter a message and send it. Use cancellation to stop a reply; export the conversation when you need a separate copy.", "result": "A reply appears in the conversation. You can stop generation or export the conversation."}]}
```

```diagram
{"type": "flow", "title": "First workflow", "description": "See what comes before the first result.", "nodes": [{"id": "step-1", "label": "Connect a provider", "x": 0, "y": 0}, {"id": "step-2", "label": "Choose the model", "x": 285, "y": 0}, {"id": "step-3", "label": "Send a test message", "x": 570, "y": 0}], "edges": [{"from": "step-1", "to": "step-2"}, {"from": "step-2", "to": "step-3"}]}
```

[Read the user guide](doc:guide-lisez-moi).

## Choose a topic {#topics}

- [Installation and models](doc:installation)
- [Settings and saved configurations](doc:settings)
- [Troubleshooting](doc:troubleshooting)
- [Automation and API](doc:operations)
