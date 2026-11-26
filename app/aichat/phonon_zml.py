"""Run the local zml_lib Phonon launcher for one AIChat recording."""
from contextlib import contextmanager
import json
import math
import os
import queue
import signal
import subprocess
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import psutil
from cytools_core import CyToolError

from .resident import attach_job_object

CONFIG_ENV = 'CYTOOLS_PHONON_ZML_CONFIG'
MODELS = ('phonon-2.5', 'phonon-2.5-en', 'phonon-2')
TIMEOUT = 900
ENVIRONMENT = {
    'PATH', 'PATHEXT', 'SYSTEMROOT', 'WINDIR', 'SYSTEMDRIVE', 'COMSPEC', 'PROGRAMFILES',
    'PROGRAMFILES(X86)', 'PROGRAMDATA', 'LOCALAPPDATA', 'USERPROFILE', 'HOME', 'LANG',
    'LC_ALL', 'LD_LIBRARY_PATH', 'CUDA_PATH', 'CUDA_HOME', 'CUDA_VISIBLE_DEVICES',
    'CUDA_MODULE_LOADING', 'CUDA_CACHE_DISABLE', 'NVIDIA_VISIBLE_DEVICES',
    'NVIDIA_TF32_OVERRIDE', 'XLA_FLAGS', 'IREE_PJRT_COMPILER_LIB_PATH',
    'IREE_PJRT_IREE_COMPILER_OPTIONS', 'ZML_CPU_PJRT_DLL', 'ZML_CUDA_PJRT_DLL',
}


def local_file(value):
    path = Path(value)
    if not path.is_absolute() or not path.is_file():
        raise ValueError(f'Expected an existing absolute file path: {path}')
    return str(path)


def configuration():
    if not os.environ.get(CONFIG_ENV):
        raise CyToolError('MissingDependency', f'Set {CONFIG_ENV} to the local Phonon ZML configuration.')
    try:
        value = json.loads(Path(local_file(os.environ[CONFIG_ENV])).read_text(encoding='utf-8-sig'))
        config = {name: local_file(value[name]) for name in ('python', 'launcher', 'probe', 'tokenizer')}
        for name in ('backend', 'expected_pjrt', 'expected_device'):
            config[name] = value[name]
        if config['backend'] not in ('cpu', 'cuda'):
            raise ValueError('AIChat Phonon ZML supports cpu and cuda.')
        if any(not isinstance(config[name], str) or not config[name].strip()
               for name in ('expected_pjrt', 'expected_device')):
            raise ValueError('expected_pjrt and expected_device must be nonempty strings.')
        index = value.get('gpu_index', 0)
        if type(index) is not int or index < 0:
            raise ValueError('gpu_index must be a nonnegative integer.')
        config['gpu_index'] = str(index)
        models = value['models']
        if not isinstance(models, dict):
            raise ValueError('models must be an object keyed by model id.')
        config['models'] = {identifier: models[identifier] for identifier in MODELS if identifier in models}
        return config
    except (KeyError, OSError, TypeError, ValueError) as exc:
        raise CyToolError('InvalidConfiguration', f'Invalid {CONFIG_ENV}: {exc}') from exc


def model_files(config, identifier):
    if identifier not in config['models']:
        raise CyToolError('MissingModel', f'Phonon ZML weights for {identifier} are not configured.')
    try:
        return {part: local_file(config['models'][identifier][part]) for part in ('encoder', 'tdt')}
    except (KeyError, OSError, TypeError, ValueError) as exc:
        raise CyToolError('MissingModel', f'Phonon ZML weights for {identifier}: {exc}') from exc


def status():
    try:
        config = configuration()
    except CyToolError as exc:
        return {'models': [], 'reason': str(exc)}
    installed = []
    for identifier in config['models']:
        try:
            model_files(config, identifier)
        except CyToolError:
            continue
        installed.append(identifier)
    return {'models': installed, 'backend': config['backend'], 'device': config['expected_device']}


def selected_model(config, requested, language):
    if requested:
        return requested, model_files(config, requested)
    language = language.lower().split('-')[0]
    order = ('phonon-2.5-en', 'phonon-2', 'phonon-2.5') if language == 'en' else MODELS
    if language not in ('', 'auto', 'en'):
        order = ('phonon-2.5',)
    for identifier in order:
        try:
            return identifier, model_files(config, identifier)
        except CyToolError:
            continue
    raise CyToolError('MissingModel', 'Configure prepared Phonon ZML weights for the requested language.')


def decode_response(report, config):
    placement = report['placement']
    if ((placement['backend'], placement['pjrt'], placement['shards']) !=
            (config['backend'], config['expected_pjrt'], 1)
            or config['expected_device'].casefold() not in placement['device'].casefold()):
        raise ValueError(f'Unexpected model placement: {placement}')
    seconds, text = report['seconds'], report['text']
    if not isinstance(text, str) or not math.isfinite(seconds) or seconds <= 0:
        raise ValueError('Invalid transcription or audio duration.')
    return text.strip(), seconds, placement


class LiveLauncher:
    def __init__(self, context, process, log, identifier, config):
        self.context, self.process, self.log = context, process, log
        self.identifier, self.config = identifier, config
        self.replies = queue.Queue()
        self.placement = None
        self.windows = 0
        threading.Thread(target=self._read, name='phonon-live-replies', daemon=True).start()
        answer = self._receive('ready', 200)
        self.load_seconds = answer.get('loadSeconds')
        if not isinstance(self.load_seconds, (int, float)) or not 0 <= self.load_seconds < math.inf:
            raise CyToolError('BackendError', 'Invalid Phonon ZML startup timing.')

    def _read(self):
        try:
            while line := self.process.stdout.readline(1 << 20):
                self.replies.put(line)
                if not line.endswith('\n'):
                    break
        except OSError:
            pass
        finally:
            self.replies.put(None)

    def _receive(self, event, timeout):
        deadline = time.monotonic() + timeout
        while True:
            self.context.cancellation.check()
            try:
                line = self.replies.get(timeout=0.1)
                break
            except queue.Empty:
                if time.monotonic() >= deadline:
                    raise CyToolError('Timeout', f'Phonon ZML did not return {event}.')
        self.context.cancellation.check()
        if line is None:
            raise CyToolError('BackendError', f'Phonon ZML stopped before returning {event}.',
                              details=self.log.read_text(encoding='utf-8', errors='replace')[-3000:])
        try:
            answer = json.loads(line)
            if not line.endswith('\n') or answer['event'] != event:
                raise ValueError(f'Expected {event}')
        except (KeyError, TypeError, ValueError) as exc:
            raise CyToolError('BackendError', f'Invalid Phonon ZML live response: {exc}') from exc
        return answer

    def transcribe(self, audio):
        self.context.cancellation.check()
        try:
            self.process.stdin.write(json.dumps({'audio': str(audio)}) + '\n')
            self.process.stdin.flush()
        except OSError as exc:
            raise CyToolError('BackendError', 'The Phonon ZML stream stopped accepting audio.') from exc
        try:
            text, _, placement = decode_response(self._receive('transcription', 120), self.config)
            if self.placement is not None and placement != self.placement:
                raise ValueError('The Phonon output device changed during dictation.')
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise CyToolError('BackendError', f'Invalid Phonon ZML live result: {exc}') from exc
        self.placement = placement
        self.windows += 1
        return text

    def finish(self):
        self.process.stdin.close()
        answer = self._receive('closed', 30)
        if answer.get('windows') != self.windows:
            raise CyToolError('BackendError', 'Phonon ZML returned an incorrect number of windows.')
        try:
            code = self.process.wait(timeout=5)
        except subprocess.TimeoutExpired as exc:
            raise CyToolError('Timeout', 'Phonon ZML did not release the live session.') from exc
        if code:
            raise CyToolError('BackendError', f'Phonon ZML exited with status {code}.')


class Transcriber:
    worker_id = 'speech-phonon-zml'

    def __init__(self, runtime):
        self.runtime = runtime
        self.process = None
        self.job_object = None
        self.lock = threading.RLock()
        runtime.register_worker(self.worker_id, self)

    def health(self):
        process = self.process
        return {'running': process is not None and process.poll() is None}

    def release(self, level):
        if level in ('Model', 'Worker', 'All'):
            self.stop()

    def stop(self):
        with self.lock:
            process = self.process
            if process is not None:
                if self.job_object is not None:
                    self.job_object.Close()
                    self.job_object = None
                elif os.name != 'nt':
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                elif process.poll() is None:
                    try:
                        children = psutil.Process(process.pid).children(recursive=True)
                    except psutil.NoSuchProcess:
                        children = []
                    for child in children:
                        try:
                            child.kill()
                        except psutil.NoSuchProcess:
                            pass
                    process.kill()
                    psutil.wait_procs(children, timeout=2)
                process.wait()
                for stream in (process.stdin, process.stdout, process.stderr):
                    if stream is not None:
                        try:
                            stream.close()
                        except BrokenPipeError:
                            pass
                self.process = None
            self.runtime.ledger.release('worker:' + self.worker_id)

    def _start(self, context, arguments, scratch, stdin, stderr):
        env = {key: value for key, value in os.environ.items() if key.upper() in ENVIRONMENT}
        env.update({name: str(scratch) for name in ('TMPDIR', 'TMP', 'TEMP', 'NUMBA_CACHE_DIR', 'XDG_CACHE_HOME')})
        env.update(PYTHONIOENCODING='utf-8', PYTHONNOUSERSITE='1', HF_HUB_OFFLINE='1',
                   TRANSFORMERS_OFFLINE='1', CUDA_CACHE_DISABLE='1')
        context.cancellation.check()
        try:
            self.process = subprocess.Popen(arguments, cwd=scratch, env=env, stdin=stdin,
                                            stdout=subprocess.PIPE, stderr=stderr,
                                            text=True, encoding='utf-8', errors='replace',
                                            start_new_session=os.name != 'nt',
                                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if os.name == 'nt' and self.process.poll() is None:
                try:
                    self.job_object = attach_job_object(self.process.pid)
                except Exception as exc:
                    # A short-lived launcher can exit during assignment. An enclosing Job
                    # can also refuse nesting. In that case stop() owns the process tree.
                    if self.process.poll() is None and getattr(exc, 'winerror', None) != 5:
                        raise CyToolError('BackendError', f'Cannot attach the Phonon process: {exc}') from exc
        except OSError as exc:
            raise CyToolError('BackendError', f'Cannot start Phonon ZML: {exc}') from exc
    def _run(self, context, arguments, scratch):
        self._start(context, arguments, scratch, subprocess.DEVNULL, subprocess.PIPE)
        deadline = time.monotonic() + TIMEOUT
        while True:
            context.cancellation.check()
            try:
                stdout, stderr = self.process.communicate(timeout=0.1)
                break
            except subprocess.TimeoutExpired:
                if time.monotonic() > deadline:
                    raise CyToolError('Timeout', 'Phonon ZML did not complete before its deadline.')
        context.cancellation.check()
        if self.process.returncode:
            raise CyToolError('BackendError', f'Phonon ZML exited with status {self.process.returncode}.',
                              details=stderr[-3000:].strip())
        return stdout

    @contextmanager
    def _session(self, context, model, language):
        config = configuration()
        identifier, weights = selected_model(config, model, language)
        needs = {'ramBytes': 4 * 1024 ** 3, 'cpuThreads': 0}
        if config['backend'] == 'cuda':
            needs['vramBytes'] = {config['gpu_index']: 8 * 1024 ** 3}

        work = context.path('work/phonon').parent
        with self.lock, TemporaryDirectory(prefix='phonon-', dir=work) as folder:
            scratch = Path(folder)
            context.cancellation.check()
            if not self.runtime.reserve_worker(self.worker_id, needs):
                raise CyToolError('InsufficientResources', 'Phonon ZML requires 4 GiB RAM and, on CUDA, '
                                  '8 GiB free on the configured GPU index.')
            try:
                args = [config['python'], '-B', config['launcher']]
                for key in ('probe', 'tokenizer', 'backend', 'expected_pjrt', 'expected_device'):
                    args.extend(('--' + key.replace('_', '-'), config[key]))
                for part, path in weights.items():
                    args.extend(('--' + part, path))
                args.extend(('--scratch', str(scratch)))
                yield args, scratch, identifier, config
            finally:
                self.stop()

    def transcribe(self, context, audio, model, language):
        started = time.monotonic()
        with self._session(context, model, language) as (args, scratch, identifier, config):
            context.progress(10, currentStep=f'Transcribing with {identifier} (ZML)')
            stdout = self._run(context, [*args, '--audio', str(audio)], scratch)
        try:
            text, seconds, placement = decode_response(json.loads(stdout), config)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise CyToolError('BackendError', f'Invalid Phonon ZML result: {exc}') from exc
        return {'text': text, 'model': identifier, 'audioSeconds': seconds,
                'seconds': round(time.monotonic() - started, 3), 'asrEngine': 'zml', 'placement': placement}

    @contextmanager
    def live(self, context, model, language):
        with self._session(context, model, language) as (args, scratch, identifier, config):
            context.progress(5, currentStep=f'Loading {identifier} (ZML)')
            log = scratch / 'launcher.log'
            with log.open('wb') as stderr:
                self._start(context, [*args, '--live'], scratch, subprocess.PIPE, stderr)
                launcher = LiveLauncher(context, self.process, log, identifier, config)
                yield launcher
                launcher.finish()
