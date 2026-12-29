import asyncio
import os
import re
import subprocess
import types
import weakref
from contextlib import contextmanager
from threading import Lock
from typing import Any, AsyncIterator, Callable, Iterator, List, Optional, Union


def to_ms(**kwargs: Union[float, int, str]) -> int:
    hour = int(kwargs.get("hour", 0))
    minute = int(kwargs.get("min", 0))
    sec = int(kwargs.get("sec", 0))
    ms = int(kwargs.get("ms", 0))

    return (hour * 60 * 60 * 1000) + (minute * 60 * 1000) + (sec * 1000) + ms


def _timestamp_ms(timestamp: re.Match[str]) -> int:
    # Duration uses hundredths while out_time carries microseconds.
    fraction_ms = timestamp["fraction"][:3].ljust(3, "0")
    return to_ms(
        hour=timestamp["hour"],
        min=timestamp["min"],
        sec=timestamp["sec"],
        ms=fraction_ms,
    )


_TIMESTAMP = r"(?P<hour>\d{2}):(?P<min>\d{2}):(?P<sec>\d{2})\.(?P<fraction>\d+)"


class FfmpegProgress:
    # Allow FFmpeg's time and log level prefixes, but ignore metadata values.
    DUR_REGEX = re.compile(
        r"^[\d:. -]*(?:\[info\]\s+)?Duration: (?:N/A|" + _TIMESTAMP + ")"
    )
    TIME_REGEX = re.compile(r"out_time=" + _TIMESTAMP)
    PROGRESS_REGEX = re.compile(r"[a-z0-9_]+=.+")

    def __init__(
        self,
        cmd: List[str],
        dry_run: bool = False,
        exclude_progress: bool = False,
        ffprobe_path: str = "ffprobe",
    ) -> None:
        """Initialize the FfmpegProgress class.

        Args:
            cmd (List[str]): A list of command line elements, e.g. ["ffmpeg", "-i", ...]
            dry_run (bool, optional): Only show what would be done. Defaults to False.
            exclude_progress (bool, optional): Exclude progress lines from output. Defaults to False.
            ffprobe_path (str, optional): Path to ffprobe executable. Defaults to "ffprobe".
        """
        self.cmd = cmd
        self.stderr: Union[str, None] = None
        self.dry_run = dry_run
        self.exclude_progress = exclude_progress
        self.ffprobe_path = ffprobe_path
        self.process: Any = None
        self._start_lock = Lock()
        self._spawning = False
        self.stderr_callback: Union[Callable[[str], None], None] = None
        self.base_popen_kwargs = {
            "stdin": subprocess.PIPE,  # Apply stdin isolation by creating separate pipe.
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "universal_newlines": False,
        }

        self.cmd_with_progress = (
            [self.cmd[0]] + ["-progress", "-", "-nostats"] + self.cmd[1:]
        )
        self.inputs_with_options = FfmpegProgress._get_inputs_with_options(self.cmd)

        self.current_input_idx: int = 0
        self.total_dur: Union[None, int] = None
        # Skip probing duration in dry-run mode to avoid running ffprobe
        if not self.dry_run and self._suppresses_duration_log(self.cmd):
            self.total_dur = self._probe_duration(self.cmd)
        self._probed_duration = self.total_dur

        # Set up cleanup on garbage collection as a fallback
        self._cleanup_ref = weakref.finalize(self, self._cleanup_process, None)

    @staticmethod
    def _cleanup_process(process: Any) -> None:
        """Clean up a process if it's still running."""
        if process is not None and hasattr(process, "poll"):
            try:
                if process.poll() is None:  # Process is still running
                    process.kill()
                    if hasattr(process, "wait"):
                        try:
                            process.wait(timeout=1.0)
                        except subprocess.TimeoutExpired:
                            pass  # Process didn't terminate gracefully, but we killed it
            except Exception:
                pass  # Ignore any errors during cleanup

    def __del__(self) -> None:
        """Fallback cleanup when object is garbage collected."""
        if hasattr(self, "process") and self.process is not None:
            self._cleanup_process(self.process)

    def __enter__(self) -> "FfmpegProgress":
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit - ensures process cleanup."""
        if self.process is not None:
            try:
                if hasattr(self.process, "poll") and self.process.poll() is None:
                    self.quit()
            except Exception:
                pass  # Ignore errors during cleanup

    async def __aenter__(self) -> "FfmpegProgress":
        """Async context manager entry."""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit - ensures process cleanup."""
        if self.process is not None:
            try:
                if (
                    hasattr(self.process, "returncode")
                    and self.process.returncode is None
                ):
                    await self.async_quit()
            except Exception:
                pass  # Ignore errors during cleanup

    def _process_output(
        self,
        stderr_line: str,
        stderr: List[str],
        duration_override: Union[float, None],
    ) -> Union[float, None]:
        """
        Process the output of the ffmpeg command.

        Args:
            stderr_line (str): The line of stderr output.
            stderr (List[str]): The list of stderr output.
            duration_override (Union[float, None]): The duration of the video in seconds.

        Returns:
            Union[float, None]: The progress in percent.
        """

        if self.stderr_callback:
            process = self.process
            self.stderr_callback(stderr_line)
            # The callback can stop this run and start another one.
            if self.process is not process:
                return None

        stderr.append(stderr_line.strip())
        self.stderr = "\n".join(
            filter(
                lambda line: not (
                    self.exclude_progress and self.PROGRESS_REGEX.match(line)
                ),
                stderr,
            )
        )

        progress: Union[float, None] = None
        # assign the total duration if it was found. this can happen multiple times for multiple inputs,
        # in which case we have to determine the overall duration by taking the min/max (dependent on -shortest being present)
        if (
            duration_override is None
            and self.current_input_idx < len(self.inputs_with_options)
            and (current_dur_match := self.DUR_REGEX.match(stderr_line))
        ):
            input_options = self.inputs_with_options[self.current_input_idx]
            self.current_input_idx += 1
            # Unknown durations still consume an input's options.
            if current_dur_match["hour"] is None:
                return None
            current_dur_ms = _timestamp_ms(current_dur_match)
            # if the previous line had "image2", it's a single image and we assume a really short intrinsic duration (4ms),
            # but if it's a loop, we assume infinity
            if (
                len(stderr) > 1
                and "image2" in stderr[-2]
                and "-loop 1" in " ".join(input_options)
            ):
                current_dur_ms = 2**64
            if "-shortest" in self.cmd:
                self.total_dur = (
                    min(self.total_dur, current_dur_ms)
                    if self.total_dur is not None
                    else current_dur_ms
                )
            else:
                self.total_dur = (
                    max(self.total_dur, current_dur_ms)
                    if self.total_dur is not None
                    else current_dur_ms
                )

        if (progress_time := self.TIME_REGEX.search(stderr_line)) and self.total_dur:
            elapsed_time = _timestamp_ms(progress_time)
            progress = min(max(round(elapsed_time / self.total_dur * 100, 2), 0), 100)

        return progress

    def _probe_duration(self, cmd: List[str]) -> Optional[int]:
        """
        Get the duration via ffprobe from input media file
        when the FFmpeg log level hides the input duration.

        Args:
            cmd (List[str]): A list of command line elements, e.g. ["ffmpeg", "-i", ...]

        Returns:
            Optional[int]: The duration in milliseconds.
        """
        file_names = []
        for i, arg in enumerate(cmd):
            if arg == "-i":
                file_name = cmd[i + 1]

                # filter for filenames that we can probe, i.e. regular files
                if os.path.isfile(file_name):
                    file_names.append(file_name)

        if len(file_names) == 0:
            return None

        durations = []

        for file_name in file_names:
            try:
                output = subprocess.check_output(
                    [
                        self.ffprobe_path,
                        "-loglevel",
                        "error",
                        "-hide_banner",
                        "-show_entries",
                        "format=duration",
                        "-of",
                        "default=noprint_wrappers=1:nokey=1",
                        file_name,
                    ],
                    universal_newlines=True,
                )
                durations.append(int(float(output.strip()) * 1000))
            except Exception:
                # TODO: add logging
                return None

        return max(durations) if "-shortest" not in cmd else min(durations)

    @staticmethod
    def _suppresses_duration_log(cmd: List[str]) -> bool:
        info_level = 32
        levels = {
            "quiet": -8,
            "panic": 0,
            "fatal": 8,
            "error": 16,
            "warning": 24,
            "info": info_level,
            "verbose": 40,
            "debug": 48,
            "trace": 56,
        }
        level = info_level
        for option, value in zip(cmd[1:], cmd[2:]):
            if option not in ("-loglevel", "-v"):
                continue
            # FFmpeg accepts flags like "level+warning" and leaves the
            # verbosity unchanged for flag-only updates like "+repeat".
            name = value.rsplit("+", 1)[-1]
            if name in levels:
                level = levels[name]
            else:
                try:
                    level = int(name)
                except ValueError:
                    continue
        return level < info_level

    @staticmethod
    def _get_inputs_with_options(cmd: List[str]) -> List[List[str]]:
        """
        Collect all inputs with their options.
        For example, input is:

            ffmpeg -i input1.mp4 -i input2.mp4 -i input3.mp4 -filter_complex ...

        Output is:

            [
                ["-i", "input1.mp4"],
                ["-i", "input2.mp4"],
                ["-i", "input3.mp4"],
            ]

        Another example:

            ffmpeg -f lavfi -i color=c=black:s=1920x1080 -loop 1 -i image.png -filter_complex ...

        Output is:

            [
                ["-f", "lavfi", "-i", "color=c=black:s=1920x1080"],
                ["-loop", "1", "-i", "image.png"],
            ]
        """
        inputs = []
        prev_index = 0
        for i, arg in enumerate(cmd):
            if arg == "-i":
                inputs.append(cmd[prev_index : i + 2])
                prev_index = i + 2

        return inputs

    def _reset_progress(self, duration_override: Union[float, None]) -> None:
        """Start each invocation with fresh parsing state and duration."""
        self.current_input_idx = 0
        self.stderr = None
        self.total_dur = (
            int(duration_override * 1000)
            if duration_override
            else self._probed_duration
        )

    @contextmanager
    def _starting_run(self) -> Iterator[None]:
        """Reserve the instance before spawning, including across an async await."""
        with self._start_lock:
            if self.process is not None or self._spawning:
                raise RuntimeError(
                    "FFmpeg is already running on this instance; stop or close "
                    "the previous run before starting another."
                )
            self._spawning = True
        try:
            yield
        finally:
            with self._start_lock:
                self._spawning = False

    def run_command_with_progress(
        self, popen_kwargs=None, duration_override: Union[float, None] = None
    ) -> Iterator[float]:
        """
        Run an ffmpeg command, trying to capture the process output and calculate
        the duration / progress.
        Yields the progress in percent.

        Args:
            popen_kwargs (dict, optional): A dict to specify extra arguments to the popen call, e.g. { creationflags: CREATE_NO_WINDOW }
            duration_override (float, optional): The duration in seconds. If not specified, it will be calculated from the ffmpeg output.

        Raises:
            RuntimeError: If the command fails or another run is active.

        Yields:
            Iterator[float]: A generator that yields the progress in percent.
        """
        if self.dry_run:
            yield from [0, 100]
            return

        with self._starting_run():
            self._reset_progress(duration_override)

            base_popen_kwargs = self.base_popen_kwargs.copy()
            if popen_kwargs is not None:
                base_popen_kwargs.update(popen_kwargs)

            process = subprocess.Popen(self.cmd_with_progress, **base_popen_kwargs)  # type: ignore
            self.process = process

            # Update the cleanup finalizer with the actual process
            self._cleanup_ref.detach()
            self._cleanup_ref = weakref.finalize(self, self._cleanup_process, process)

        try:
            yield 0

            stderr: List[str] = []
            while self.process is process:
                if process.stdout is None:
                    continue

                stderr_line: str = (
                    process.stdout.readline().decode("utf-8", errors="replace").strip()
                )

                if self.process is not process:
                    return
                if stderr_line == "" and process.poll() is not None:
                    break

                progress = self._process_output(stderr_line, stderr, duration_override)
                if self.process is not process:
                    return
                if progress is not None:
                    yield progress

            if self.process is not process:
                return
            if process.returncode != 0:
                raise RuntimeError(f"Error running command {self.cmd}: {self.stderr}")

            yield 100
        finally:
            # Ensure process cleanup even if an exception occurs
            if self.process is process:
                try:
                    if process.poll() is None:  # Process is still running
                        process.kill()
                        try:
                            process.wait(timeout=1.0)
                        except subprocess.TimeoutExpired:
                            pass  # Process didn't terminate gracefully, but we killed it
                except Exception:
                    pass  # Ignore any errors during cleanup
                finally:
                    if self.process is process:
                        self.process = None
                        # Detach the finalizer since we've cleaned up manually
                        self._cleanup_ref.detach()

    async def async_run_command_with_progress(
        self, popen_kwargs=None, duration_override: Union[float, None] = None
    ) -> AsyncIterator[float]:
        """
        Asynchronously run an ffmpeg command, trying to capture the process output and calculate
        the duration / progress.
        Yields the progress in percent.

        Args:
            popen_kwargs (dict, optional): A dict to specify extra arguments to the popen call, e.g. { creationflags: CREATE_NO_WINDOW }
            duration_override (float, optional): The duration in seconds. If not specified, it will be calculated from the ffmpeg output.

        Raises:
            RuntimeError: If the command fails or another run is active.
        """
        if self.dry_run:
            yield 0
            yield 100
            return

        with self._starting_run():
            self._reset_progress(duration_override)

            base_popen_kwargs = self.base_popen_kwargs.copy()
            if popen_kwargs is not None:
                base_popen_kwargs.update(popen_kwargs)

            # Remove stdout and stderr from base_popen_kwargs as we're setting them explicitly
            base_popen_kwargs.pop("stdout", None)
            base_popen_kwargs.pop("stderr", None)

            process = await asyncio.create_subprocess_exec(
                *self.cmd_with_progress,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                **base_popen_kwargs,  # type: ignore
            )

            self.process = process

            # Update the cleanup finalizer with the actual process
            self._cleanup_ref.detach()
            self._cleanup_ref = weakref.finalize(self, self._cleanup_process, process)

        try:
            yield 0

            stderr: List[str] = []
            while self.process is process:
                if process.stdout is None:
                    continue

                stderr_line: Union[bytes, None] = await process.stdout.readline()
                if self.process is not process:
                    return
                if not stderr_line:
                    # Process has finished, check the return code
                    await process.wait()
                    if self.process is not process:
                        return
                    if process.returncode != 0:
                        raise RuntimeError(
                            f"Error running command {self.cmd}: {self.stderr}"
                        )
                    break
                stderr_line_str = stderr_line.decode("utf-8", errors="replace").strip()

                progress = self._process_output(
                    stderr_line_str, stderr, duration_override
                )
                if self.process is not process:
                    return
                if progress is not None:
                    yield progress

            if self.process is process:
                yield 100
        finally:
            if self.process is process:
                try:
                    await self._async_cleanup_process(process)
                finally:
                    if self.process is process:
                        self.process = None
                        self._cleanup_ref.detach()

    @staticmethod
    async def _async_cleanup_process(process: Any) -> None:
        """Stop the specified child without touching a subsequent run."""
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass  # The child exited between checking and killing it.
            await process.wait()

    def quit_gracefully(self) -> None:
        """
        Quit the ffmpeg process by sending 'q'

        Raises:
            RuntimeError: If no process is found.
        """
        if self.process is None:
            raise RuntimeError("No process found. Did you run the command?")

        process = self.process
        self.process = None
        try:
            process.communicate(input=b"q")
        finally:
            self._cleanup_process(process)

    def quit(self) -> None:
        """
        Quit the ffmpeg process by sending SIGKILL.

        Raises:
            RuntimeError: If no process is found.
        """
        if self.process is None:
            raise RuntimeError("No process found. Did you run the command?")

        process = self.process
        self.process = None
        process.kill()

    async def async_quit_gracefully(self) -> None:
        """
        Quit the ffmpeg process by sending 'q' asynchronously.
        If shutdown fails or is cancelled, kill the child before returning.

        Raises:
            RuntimeError: If no process is found.
        """
        if self.process is None:
            raise RuntimeError("No process found. Did you run the command?")

        process = self.process
        self.process = None
        try:
            process.stdin.write(b"q")
            await process.stdin.drain()
            await process.wait()
        finally:
            await self._async_cleanup_process(process)

    async def async_quit(self) -> None:
        """
        Quit the ffmpeg process by sending SIGKILL asynchronously.

        Raises:
            RuntimeError: If no process is found.
        """
        if self.process is None:
            raise RuntimeError("No process found. Did you run the command?")

        process = self.process
        self.process = None
        process.kill()
        await process.wait()

    def set_stderr_callback(self, callback: Callable[[str], None]) -> None:
        """
        Set a callback function to be called on stderr output.
        The callback function must accept a single string argument.
        Note that this is called on every line of stderr output, so it can be called a lot.
        Also note that stdout/stderr are joined into one stream, so you might get stdout output in the callback.

        Args:
            callback (Callable[[str], None]): A callback function that accepts a single string argument.
        """
        if (
            not callable(callback)
            or not isinstance(callback, types.FunctionType)
            or len(callback.__code__.co_varnames) != 1
        ):
            raise ValueError(
                "Callback must be a function that accepts only one argument"
            )

        self.stderr_callback = callback
