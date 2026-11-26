# CyTools_AIChat — developer documentation

[Documentation](https://mrmybal.github.io/CyTools_AIChat/#/en/guide-app-readme) · [Français](https://mrmybal.github.io/CyTools_AIChat/#/fr/overview)

Maintenance : **Cyberalien**.

A chat engine built on the CyToolsCore SDK. One runtime serves the desktop window, the CLI,
JSONL, HTTP and MCP, so a conversation is the same object whichever one wrote into it, and a
local model loaded for one of them is the one the others use.

The user guide is `../LISEZ-MOI.md`. The capability matrix, with what was tested and what was
not, is `Docs/CapabilityCoverage.md`.

License: the Tool's own code and window are GPL-3.0-only (`../LICENSE`). The CyToolsCore SDK
it is built on is MIT: its full text is in `../LICENCES/CyToolsCore-MIT.txt` and
`LICENSE-CyToolsCore.txt`, and `../LICENCES/SOURCES.txt` lists the source of every included
component. The llama.cpp engine and the model weights are downloaded separately under their
own licences (`licenses.json`, `llm-catalog.json`).

## Layout

```
CyTools_AIChat/
  CyTools_AIChat.exe      Windows launcher (built from app/launcher.cpp)
  CyTools_AIChat.sh       Linux launcher, never executed by this project
  LISEZ-MOI.md            short user guide
  LICENSE                 licence of the Tool's own code (GPL-3.0-only)
  LICENCES/               licence texts and source links of the included components
  app/                    code, manifest, tests, scripts, documentation
  data/                   conversations, presets, models, jobs, logs, exports, reports
  runtime/                private Python, llama.cpp engines, downloads, updates, backups
```

Inside `app/`:

| Path | What it holds |
|---|---|
| `tool.py` | `create_runtime`: every operation handler, and the CLI entry point |
| `desktop.py` | the Dear ImGui window; frontend only |
| `gui/` | the panels: chat, providers, models, updates |
| `aichat/` | the business code: conversations, presets, credentials, providers, engine, catalogue, updates |
| `aichat/providers/` | one module per provider family |
| `aichat/vendor/cyai_connectors/` | a real copy of the portable connector library; left as upstream wrote it |
| `build_manifest.py` | generates `CyTool.json`; run it after changing a parameter or a provider |
| `tests/` | the pytest suite and the acceptance scripts |

## Install

```powershell
py -3.11 -m venv runtime\python
runtime\python\Scripts\python.exe -m pip install --upgrade pip wheel
runtime\python\Scripts\python.exe -m pip install --find-links app/packages -r app\requirements.txt
runtime\python\Scripts\python.exe -m pip install -r app\requirements-dev.txt
runtime\python\Scripts\python.exe app\build_manifest.py
powershell -ExecutionPolicy Bypass -File app\build_launcher.ps1
```

`requirements.txt` selects the Windows native platform wheel of Core 0.12.0. The wheel and its checksum are in `app/packages/`; see Native distribution below.

The virtual environment is created at its final path and is never moved: its scripts hold
absolute paths. Building the launcher needs the Visual Studio C++ build tools; the script
finds them through `vswhere` rather than assuming `cl` is on PATH.

## Run

```powershell
CyTools_AIChat.exe                                     # the window
runtime\python\Scripts\python.exe app\desktop.py       # the window, with a console
runtime\python\Scripts\python.exe app\tool.py describe
runtime\python\Scripts\python.exe app\tool.py invoke chat --params-file app\params.json
runtime\python\Scripts\python.exe app\tool.py mcp      # MCP over stdio
runtime\python\Scripts\python.exe app\tool.py serve --port 8765
```

`--data-dir` defaults to `data/jobs`. The Core allows one runtime per data directory, so the
window and a CLI call cannot run against it at the same time.

## Identity and permissions

The operations declare the effects they really have: `network`, `processSpawn`,
`filesystemExternal`, `manageResources`. The Core checks a declared permission against the
calling identity, and the implicit client the transports create holds none, so `tool.py`
mints a local client with exactly the declared permissions and hands its token to the
transport through `CYTOOLS_TOKEN` when no identity is configured. To use a restricted
identity instead:

```powershell
runtime\python\Scripts\python.exe app\tool.py create-client --name readonly
$env:CYTOOLS_TOKEN = '<the token it printed>'
```

That identity is then used as-is, and an operation it lacks the permission for is refused.

## Speech

The bundled PyTorch speech engines run in two private environments declared in
`speech-engines.json` and created by `aichat/speech_env.py` (the `speech_engine_install`
operation): `runtime/engines/stt` (PyTorch CPU, transformers 5, for `ParakeetForTDT`) and
`runtime/engines/tts` (PyTorch CUDA 12.8, transformers 4.57, coqui-tts, f5-tts). They are
separate because XTTS-v2 relies on transformers 4 internals that version 5 removed, while the
Parakeet TDT models need version 5. f5-tts is installed without its declared dependencies:
its web demo needs a gradio whose huggingface-hub conflicts with transformers 4.57; what its
inference imports is listed in `requirements-speech-tts.txt`, and the installer refuses an
environment until every declared module and the check import pass.

`aichat/speech.py` keeps one worker per environment (`aichat/speech_worker.py`, JSON lines on
stdin and stdout), started on first use, attached to a job object, offline, without the Tool's
token or any provider key in its environment. The worker reserves the budget of the model it
holds and keeps it loaded. Speech models are entries of `speech-catalog.json` (kinds `stt` and
`tts`), installed by the same `model_install` path as the chat weights. `aichat/voices.py`
holds the voice library (`data/voices`) and the speech settings (`data/settings/speech.json`).

Live dictation: the window appends the microphone to `data/inputs/dictation/live-<id>.pcm`
and starts `transcribe_live`, which reads it every 0.15 s, closes a sentence at a pause of
0.6 s (or at its quietest point after 20 s), transcribes a closed sentence once and the open
one again whenever half a second of new audio has arrived, and publishes `DictationPartial`
events that the window writes into the message box. `<name>.done` ends the job, which returns
the whole text and deletes the live file.

Progressive reading: `speak` with `progressive` writes each sentence to `data/speech/pieces`
and publishes a `SpeechPiece` event; the window queues it on one output stream and deletes
the file. The first piece is held to about 110 characters so the voice starts quickly.
Cancelling writes a cancel file the worker checks between sentences, so the model stays
loaded.

Operations: `transcribe`, `transcribe_live`, `speak` (a text, or a stored message of a conversation, cached in
`data/speech`), `voice_list`, `voice_add`, `voice_delete`, `speech_settings`, `speech_status`,
`speech_engine_install`, `speech_engine_remove`, `speech_unload`.

### Phonon with ZML

In **Speech settings**, select **Phonon (ZML)** as the transcription engine.
Choose a configured Phonon model or let AIChat select one for the language.
The CLI and MCP `transcribe` operation accept `asr_engine: "zml"` for a single
request. Use `speech_settings` with `asr_engine` and `stt_zml_model` to save
preferences. PyTorch CPU is the default. Phonon ZML supports the same **Show the
words while I speak** setting. Enable it for Phonon ZML to warm up one native
session and follow audio windows until recording stops. Partial and final
words go into the message box. AIChat stores the live settings for PyTorch and
ZML separately. ZML defaults to a single transcription after recording.

Set `CYTOOLS_PHONON_ZML_CONFIG` to an absolute JSON path in the environment
starting AIChat. AIChat reads the same configuration as CyTools Subtitle.
Each app can use its own configuration and prepared weight copies.
The configuration contains `python`, `launcher` (the
`libraries/phonon/transcribe.py` entry point), `probe` (the compiled
`phonon_asr`), `tokenizer`, `backend` (`cpu` or `cuda`), `expected_pjrt`,
`expected_device`, and `models` keyed by `phonon-2`, `phonon-2.5` or
`phonon-2.5-en`, with `encoder` and `tdt` paths for each. All file paths
are absolute. Live dictation requires a Phonon binary with the `stream-live`
mode and the matching Python launcher. See the Phonon README in [zml_lib](https://github.com/MrMybal/zml_lib)
for the native target and conversion commands. The CLI accepts this request
in its `--params-file`.

```json
{"audio":"D:/clips/dictee.wav","asr_engine":"zml","model":"phonon-2.5"}
```

For CUDA, optional `gpu_index` selects which device the scheduler budgets,
defaulting to index 0. Match it to the device selected by the local CUDA
environment and `expected_device`. AIChat reserves 4 GiB of RAM for the job's
worker plus 8 GiB of VRAM on CUDA. The result records the verified PJRT and
device. Run with a job workspace on a drive other than C: on Windows.

The Windows x64 CLI matched three independent calls to Phonon 2.5 on
Colab L4, including a 40-second WAV processed in two segments. The
validation launcher submitted fixture hashes for the remote run. Native
Windows CUDA inference still needs validation in AIChat. Use
`libraries/phonon/validate_aichat.py` from zml_lib to compare the AIChat
CLI with the result of a direct inference on the same audio.

## Adding a provider

1. Subclass `Provider` in `aichat/providers/`. Set `kind` to `STATELESS` (the Tool sends the
   transcript every turn) or `SESSION` (the provider keeps the history and is resumed by a
   native identifier). Implement `detect`, `chat`, and `list_models` when it has a catalogue.
2. Register it in `Registry._build`.
3. Add its id to `PROVIDERS` in `build_manifest.py` and to `TRANSPORTS` if it introduces one,
   then regenerate the manifest.
4. Add a row to `Docs/CapabilityCoverage.md` saying whether it was executed or only wired.

`chat` receives a `ChatRequest` and an `on_delta(kind, text)` callback. Call
`request.check()` in the read loop: that is what makes cancellation work.

## Look and feel

The window is drawn with CyUI: `app/cyui.py` is an unchanged copy of the library's Python
port (MIT, see `LICENCES/SOURCES.txt`). Colours come from `cyui.palette()` roles, sizes from
`cyui.dp()`; the theme and the density are chosen in **Options** and applied by
`ui_common.apply_style()`. Replace the file with a newer copy of the library rather than
editing it here.

## Interface strings

Write the English literal in the code, inside `tr(...)` or `label(...)`, then add the French
to `locales/aichat-fr.json` and run:

```powershell
runtime\python\Scripts\python.exe app\scripts\merge_translations.py         # merge
runtime\python\Scripts\python.exe app\scripts\merge_translations.py --check # report only
```

`--check` exits non-zero when an interface literal has no entry. Identifiers, paths, model
names, prompts and anything the user typed are never translated.

## Tests

```powershell
runtime\python\Scripts\python.exe -m pytest app\tests -q
runtime\python\Scripts\python.exe app\tests\acceptance_local.py --engine cuda
runtime\python\Scripts\python.exe app\tests\acceptance_http.py --engine cuda
runtime\python\Scripts\python.exe app\tests\acceptance_mcp.py --provider codex --model ""
runtime\python\Scripts\python.exe app\tests\acceptance_update.py
runtime\python\Scripts\python.exe app\scripts\build_release.py --check
runtime\python\Scripts\python.exe app\desktop.py --smoke-test --smoke-tab Providers
runtime\python\Scripts\python.exe app\desktop.py --smoke-test --smoke-send "Say hello"
```

The pytest suite uses fixtures only: no provider is contacted and no model is loaded. The
acceptance scripts run against the installed providers, engines and weights, and write
their evidence to `data/reports/`.

`--smoke-tab NAME` renders one tab and saves a screenshot of it; hello_imgui can only return
the window as it was when the loop ended, which is why proving four panels render takes four
runs.

## Importing weights another CyTool already has

```powershell
runtime\python\Scripts\python.exe app\scripts\import_models.py --from ..\CyTools_PersonaRP --list
runtime\python\Scripts\python.exe app\scripts\import_models.py --from ..\CyTools_PersonaRP --models hermes-3-3b dolphin3-8b
```

It copies the file, never links it: two Tools sharing one file stop being independent, and
uninstalling a model in one would break the other. Each copy is verified against the SHA-256
this catalogue pins before it is recorded as installed, and is then registered in the model
library so it shares one identifier space with the files you add yourself.

Licence acceptance is carried over only when the source Tool recorded that this user really
accepted it; otherwise `--accept-licenses` is required and means you accept them here.

## Updating the pinned llama.cpp release

`app/engine-assets.json` pins a release tag with the published size and SHA-256 of each
asset. To move to a newer build, read the new assets from the GitHub release API and replace
the entries. The Tool will not download a build whose digest it cannot check beforehand, so
editing the tag alone is not enough.

## Publishing an application release

The expected asset is the `.zip` built by `scripts/build_release.py`: an `app/` directory with
`CyTool.json` and a `release.json` declaring `runtimeAbi`, and beside it `LICENSE` and
`LICENCES/`. The updater refuses an archive without its notices and deploys them with `app/`.
Bump `RUNTIME_ABI` in `aichat/maintenance.py` whenever a release stops being loadable by the
runtime already installed: it was bumped for 0.1.1, which needs CyToolsCore 0.12.0 in
`runtime/python`. Configure the repository in the Updates tab: the Tool never guesses one.

## Updating an installation and going back

The update stream replaces `app/` and the licence files, never `runtime/python`. Moving to a
release with another `runtimeAbi` therefore takes one more step, in this order:

```powershell
git pull                                                             # or unpack the new sources
runtime\python\Scripts\python.exe -m pip install --find-links app/packages -r app\requirements.txt
runtime\python\Scripts\python.exe -m pytest app\tests -q
```

To go back, check out the previous commit and run the same `pip install`: the requirement
file of that commit pins the SDK it was verified against. An update applied from the
Updates tab is undone by *Roll back*, which restores the kept `app/`, `LICENSE` and
`LICENCES/`. `data/` is untouched in both directions.

A checksum published beside a release is not an independent signature. What the Tool verifies
is the size, the digest when the release carries one, the containment of the archive, the
Tool identity, the runtime ABI and that the staged code compiles — never by importing it.


## Application icon

The logo source is assets/branding/logo.png. build_icon.ps1 derives the 16-256 px Windows ICO and assets/app_settings/icon.png for Hello ImGui. build_launcher.ps1 embeds the ICO in the launcher. branding.py selects assets independently of the working directory and assigns this Tool its own Windows taskbar identity.

## Modular interface

CyUI 1.2.0 provides the selected shared interface modules. See [integration and maintenance](Docs/CyUIMigration.md) for the module map, preserved application behavior and validation limits.

CyUI: MIT ([upstream license](https://github.com/MrMybal/CyUI/blob/main/LICENSE)); the complete text is included in LICENCES/CyUI-MIT.txt.


## Native distribution

Windows x64 source installation uses the pinned native platform wheel:

```powershell
python -m pip install "cytools-core==0.12.0" --find-links app/packages
```

The same wheel and SHA-256 are included in `app/packages/native-core.json`.
For an offline upgrade use the private interpreter to install that wheel with `--no-deps`.
Do not use a source ZIP as if it contained compiled native binaries. On Linux/macOS,
build Core Native/ with CMake and a compatible CyMCPSDK checkout first; those platforms
have not been validated by this Windows migration.

After testing and committing source changes, compile the launcher with the existing
`app/build_launcher` script. Build a fresh Windows package with:

```powershell
python app/scripts/build_native_release.py --python runtime/python/Scripts/python.exe
```

The build Python needs `packaging` (or pip); the product interpreter is supplied
explicitly by `--python`. The builder reads committed application sources, verifies
the official Python archive, selects the tested base dependencies, includes the
native Core library and notices, and excludes user data and optional model engines.
No GitHub workflow is required.
