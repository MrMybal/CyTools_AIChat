"""Test the AIChat Phonon routing with an offline launcher fixture."""
import json
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

import psutil
import pytest

from .test_aichat import APP, _speech_like, _wav, client, run, runtime, workspace


LAUNCHER = r"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import wave

parser = argparse.ArgumentParser()
for flag in ("scratch", "probe", "encoder", "tdt", "tokenizer",
             "backend", "expected-pjrt", "expected-device"):
    parser.add_argument("--" + flag, required=True)
modes = parser.add_mutually_exclusive_group(required=True)
modes.add_argument("--audio")
modes.add_argument("--live", action="store_true")
args = parser.parse_args()
assert os.environ["HF_HUB_OFFLINE"] == "1"
assert os.environ["ZML_CPU_PJRT_DLL"] == "test-pjrt-path"
assert "CYTOOLS_TOKEN" not in os.environ and "OPENAI_API_KEY" not in os.environ and "HF_TOKEN" not in os.environ
assert Path(os.environ["TEMP"]) == Path(args.scratch)

encoder = Path(args.encoder)
mode = encoder.read_text(encoding="utf-8")


def transcribe(audio_path):
    assert Path(audio_path).name != "original.wav"
    with wave.open(audio_path, "rb") as audio:
        seconds = audio.getnframes() / audio.getframerate()
    if mode == "cancel":
        child = subprocess.Popen([sys.executable, "-B", "-c", "import time; time.sleep(60)"])
        encoder.with_suffix(".pid").write_text(str(child.pid), encoding="ascii")
        time.sleep(60)
    if mode == "exit":
        sys.exit("fixture launcher error")
    return {
        "text": "Bonjour, bienvenue.", "seconds": seconds,
        "placement": {"backend": args.backend, "pjrt": args.expected_pjrt if mode != "mismatch" else "other",
                      "device": args.expected_device, "shards": 1},
    }


if args.live:
    with encoder.with_suffix(".starts").open("a", encoding="ascii") as starts:
        starts.write(str(os.getpid()) + "\n")
    print(json.dumps({"event": "ready", "loadSeconds": .05}), flush=True)
    windows = 0
    for line in sys.stdin:
        answer = transcribe(json.loads(line)["audio"])
        assert answer["seconds"] <= 20
        with encoder.with_suffix(".segments").open("a", encoding="ascii") as sizes:
            sizes.write(str(answer["seconds"]) + "\n")
        print(json.dumps(dict(answer, event="transcription")), flush=True)
        windows += 1
    print(json.dumps({"event": "closed", "windows": windows}), flush=True)
else:
    print(json.dumps(transcribe(args.audio)))

"""


@pytest.fixture
def zml_launcher(tmp_path, monkeypatch):
    launcher = tmp_path / "launcher.py"
    launcher.write_text(LAUNCHER, encoding="utf-8")
    config = tmp_path / "phonon.json"
    encoder = tmp_path / "encoder.safetensors"
    encoder.write_text("ok", encoding="utf-8")
    weights = {"encoder": str(encoder), "tdt": str(launcher)}
    config.write_text(json.dumps({
        "python": sys.executable, "launcher": str(launcher), "probe": str(launcher),
        "tokenizer": str(launcher), "backend": "cpu", "expected_pjrt": "cpu",
        "expected_device": "cpu:0", "models": {"phonon-2.5": weights, "phonon-2.5-en": weights},
    }), encoding="utf-8")
    monkeypatch.setenv("CYTOOLS_PHONON_ZML_CONFIG", str(config))
    monkeypatch.setenv("ZML_CPU_PJRT_DLL", "test-pjrt-path")
    monkeypatch.setenv("OPENAI_API_KEY", "test-placeholder")
    monkeypatch.setenv("HF_TOKEN", "test-placeholder")
    return encoder


def test_configured_selection_and_persisted_engine(runtime, zml_launcher, tmp_path):
    original = _wav(tmp_path / "outside" / "original.wav")
    actor, session = client(runtime)
    info = run(runtime, actor, session, "speech_status", {})["outputs"]
    assert info["settings"]["asrEngine"] == "pytorch"
    assert info["zml"]["models"] == ["phonon-2.5", "phonon-2.5-en"]

    english = run(runtime, actor, session, "transcribe", {
        "audio": str(original), "asr_engine": "zml", "language": "en",
    })
    assert english["state"] == "Completed", english.get("error")
    assert english["outputs"]["model"] == "phonon-2.5-en"
    changed = run(runtime, actor, session, "speech_settings", {
        "asr_engine": "zml", "stt_zml_model": "phonon-2.5",
    })
    assert changed["outputs"]["settings"]["sttZmlModel"] == "phonon-2.5"
    french = run(runtime, actor, session, "transcribe", {"audio": str(original)})
    assert french["state"] == "Completed", french.get("error")
    assert french["outputs"]["text"] == "Bonjour, bienvenue."
    assert french["outputs"]["model"] == "phonon-2.5"
    assert french["outputs"]["asrEngine"] == "zml"
    assert french["outputs"]["placement"] == {"backend": "cpu", "pjrt": "cpu", "device": "cpu:0", "shards": 1}
    assert not list(Path(french["workspace"]).rglob("phonon-*"))
    assert original.is_file()
    assert "worker:speech-phonon-zml" not in runtime.ledger.snapshot()["reservations"]
    assert not runtime.aichat_speech.workers["stt"].health()["running"]


def test_bad_model_process_placement_and_stream_path(runtime, zml_launcher, tmp_path, monkeypatch):
    audio = _wav(tmp_path / "original.wav")
    actor, session = client(runtime)
    params = {"audio": str(audio), "asr_engine": "zml"}
    missing = run(runtime, actor, session, "transcribe", params | {"model": "phonon-2"})
    assert missing["error"]["code"] == "MissingModel"
    for mode in ("mismatch", "exit"):
        zml_launcher.write_text(mode, encoding="utf-8")
        failed = run(runtime, actor, session, "transcribe", params)
        assert failed["error"]["code"] == "BackendError", failed
        assert not list(Path(failed["workspace"]).rglob("phonon-*"))
        assert "worker:speech-phonon-zml" not in runtime.ledger.snapshot()["reservations"]
    live = run(runtime, actor, session, "transcribe_live", {
        "asr_engine": "zml", "stream": "../live-test.pcm", "rate": 16000,
    })
    assert live["error"]["code"] == "InvalidParameters"
    monkeypatch.delenv("CYTOOLS_PHONON_ZML_CONFIG")
    missing = run(runtime, actor, session, "transcribe", params)
    assert missing["error"]["code"] == "MissingDependency"


@pytest.mark.parametrize("attach", [True, False])
def test_cancellation_stops_native_descendant(runtime, zml_launcher, tmp_path, monkeypatch, attach):
    if not attach:
        import os
        from aichat import phonon_zml

        if os.name != "nt":
            pytest.skip("Windows process-tree fallback")

        def denied(pid):
            error = PermissionError("An enclosing job refused assignment")
            error.winerror = 5
            raise error

        monkeypatch.setattr(phonon_zml, "attach_job_object", denied)
    zml_launcher.write_text("cancel", encoding="utf-8")
    actor, session = client(runtime)
    job = runtime.submit(actor, session, "transcribe", {
        "audio": str(_wav(tmp_path / "original.wav")), "asr_engine": "zml",
    })["jobId"]
    pid_file = zml_launcher.with_suffix(".pid")
    deadline = time.monotonic() + 15
    while not pid_file.is_file() and time.monotonic() < deadline:
        current = runtime.get_job(actor, job)
        assert current["state"] != "Failed", current.get("error")
        time.sleep(0.05)
    PID = int(pid_file.read_text(encoding="ascii"))
    descendant = psutil.Process(PID)
    runtime.cancel(actor, job)
    cancelled = runtime.wait(actor, job, timeout=20)
    assert cancelled["state"] == "Cancelled", cancelled
    assert not descendant.is_running() or descendant.status() == psutil.STATUS_ZOMBIE
    assert not list(Path(cancelled["workspace"]).rglob("phonon-*"))
    assert "worker:speech-phonon-zml" not in runtime.ledger.snapshot()["reservations"]


def test_native_cli_runs_selected_engine(zml_launcher, tmp_path, monkeypatch):
    monkeypatch.delenv("CYTOOLS_TOKEN", raising=False)
    media = _wav(tmp_path / "original.wav")
    params = tmp_path / "request.json"
    params.write_text(json.dumps({"audio": str(media), "asr_engine": "zml"}), encoding="utf-8")
    command = [sys.executable, "-B", str(APP / "tool.py"), "--data-dir", str(tmp_path / "cli"),
               "invoke", "transcribe", "--params-file", str(params), "--timeout", "35"]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=45)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Bonjour, bienvenue." in result.stdout and '"asrEngine":"zml"' in result.stdout.replace(" ", "")


def test_cuda_reserves_the_configured_index(runtime, zml_launcher, tmp_path, monkeypatch):
    config_path = tmp_path / "phonon.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config.update(backend="cuda", expected_pjrt="iree_cuda", expected_device="RTX 3090", gpu_index=1)
    config_path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setitem(runtime.ledger.capacity, "vramBytes", {"0": 16 * 1024 ** 3, "1": 1024 ** 3})
    actor, session = client(runtime)
    args = {"audio": str(_wav(tmp_path / "original.wav")), "asr_engine": "zml"}
    insufficient = run(runtime, actor, session, "transcribe", args)
    assert insufficient["error"]["code"] == "InsufficientResources"

    monkeypatch.setitem(runtime.ledger.capacity, "vramBytes", {"1": 9 * 1024 ** 3})
    complete = run(runtime, actor, session, "transcribe", args)
    assert complete["state"] == "Completed", complete.get("error")
    assert complete["outputs"]["placement"] == {
        "backend": "cuda", "pjrt": "iree_cuda", "device": "RTX 3090", "shards": 1,
    }
    assert "worker:speech-phonon-zml" not in runtime.ledger.snapshot()["reservations"]


@pytest.mark.parametrize("live", [True, False, None])
def test_window_dispatches_selected_zml_dictation(live):
    from gui.state import Interface

    calls = []
    recorder = SimpleNamespace(recording=False, rate=16000,
                               start=lambda *a, **k: calls.append(("start", k["live"])) or True,
                               stop=lambda **opts: calls.append(("stop", opts)) or "recorded.wav")
    interface = SimpleNamespace(recorder=recorder, speech_jobs={}, microphone=None,
                                speech_settings={"asrEngine": "zml", "liveDictation": True,
                                                 **({"liveZmlDictation": live} if live is not None else {})},
                                dictation_key=lambda tab: f"dictation-{tab.id}")

    def submit(key, operation, parameters, **details):
        interface.speech_jobs[key] = details
        calls.append((operation, parameters, details))

    interface.submit_speech = submit
    tab = SimpleNamespace(id="test", error="", input="draft")
    Interface.start_dictation(interface, tab)
    Interface.stop_dictation(interface, tab)
    if live:
        assert calls[0][1].suffix == ".pcm"
        assert calls[1] == ("transcribe_live", {"stream": calls[0][1].name, "rate": 16000, "asr_engine": "zml"},
                            {"tab": "test", "purpose": "live"})
        assert calls[2:] == [("stop", {"keep": False})]
    else:
        assert calls[:2] == [("start", None), ("stop", {})]
        assert calls[-1] == ("transcribe", {"audio": "recorded.wav", "asr_engine": "zml"},
                             {"tab": "test", "purpose": "dictation"})
    assert tab.input == "draft"


def live_capture(seconds=2.0, silence=0.0):
    import numpy as np
    from aichat import paths

    folder = paths.INPUTS / "dictation"
    folder.mkdir(parents=True, exist_ok=True)
    stream = folder / "live-phonon-test.pcm"
    done = stream.with_name(stream.name + ".done")
    samples = np.concatenate((_speech_like(seconds), np.zeros(round(silence * 16000), dtype=np.float32)))
    stream.write_bytes((samples * 32767).astype("<i2").tobytes())
    return stream, done


def partials(runtime, actor, job):
    return [event["data"] for event in runtime.events(actor, 0)["events"]
            if event["type"] == "DictationPartial" and event["jobId"] == job]


def test_zml_live_partial_and_final_share_one_launcher(runtime, zml_launcher):
    stream, done = live_capture(2.0, silence=0.8)
    actor, session = client(runtime)
    job = runtime.submit(actor, session, "transcribe_live", {
        "stream": stream.name, "rate": 16000, "asr_engine": "zml",
    })["jobId"]
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if any(e["committed"] and not e["final"] for e in partials(runtime, actor, job)):
            break
        time.sleep(.05)
    else:
        pytest.fail(f"No partial transcription: {runtime.get_job(actor, job)}")
    with stream.open("ab") as output:
        output.write((_speech_like(2.0) * 32767).astype("<i2").tobytes())
    done.touch()
    result = runtime.wait(actor, job, timeout=15)
    assert result["state"] == "Completed", result.get("error")
    assert result["outputs"]["text"] == "Bonjour, bienvenue. Bonjour, bienvenue."
    assert result["outputs"]["placement"]["device"] == "cpu:0"
    assert partials(runtime, actor, job)[-1]["final"]
    starts = zml_launcher.with_suffix(".starts").read_text().splitlines()
    assert len(starts) == 1 and not psutil.pid_exists(int(starts[0]))
    assert not stream.exists() and not done.exists()
    assert "worker:speech-phonon-zml" not in runtime.ledger.snapshot()["reservations"]


def test_finished_backlog_uses_bounded_windows(runtime, zml_launcher):
    stream, done = live_capture(seconds=42.0)
    done.touch()
    actor, session = client(runtime)
    result = run(runtime, actor, session, "transcribe_live", {
        "stream": stream.name, "rate": 16000, "asr_engine": "zml",
    })
    assert result["state"] == "Completed", result.get("error")
    windows = list(map(float, zml_launcher.with_suffix(".segments").read_text().splitlines()))
    assert len(windows) >= 3 and all(0 < seconds <= 20 for seconds in windows)
    assert sum(windows) == pytest.approx(42)


def test_live_device_mismatch_blocks_publication(runtime, zml_launcher):
    zml_launcher.write_text("mismatch", encoding="utf-8")
    stream, done = live_capture()
    done.touch()
    actor, session = client(runtime)
    result = run(runtime, actor, session, "transcribe_live", {
        "stream": stream.name, "rate": 16000, "asr_engine": "zml",
    })
    assert result["error"]["code"] == "BackendError"
    assert not partials(runtime, actor, result["jobId"])
    assert not stream.exists() and not done.exists()


def test_cancel_live_during_inference(runtime, zml_launcher):
    zml_launcher.write_text("cancel", encoding="utf-8")
    stream, done = live_capture()
    actor, session = client(runtime)
    job = runtime.submit(actor, session, "transcribe_live", {
        "stream": stream.name, "rate": 16000, "asr_engine": "zml",
    })["jobId"]
    marker = zml_launcher.with_suffix(".pid")
    deadline = time.monotonic() + 12
    while not marker.is_file() and time.monotonic() < deadline:
        time.sleep(.05)
    child = psutil.Process(int(marker.read_text()))
    runtime.cancel(actor, job)
    result = runtime.wait(actor, job, timeout=15)
    assert result["state"] == "Cancelled", result
    assert not child.is_running() or child.status() == psutil.STATUS_ZOMBIE
    assert not stream.exists() and not done.exists()
    assert "worker:speech-phonon-zml" not in runtime.ledger.snapshot()["reservations"]
