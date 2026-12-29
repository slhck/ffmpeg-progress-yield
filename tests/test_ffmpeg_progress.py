#!/usr/bin/env pytest
import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncGenerator, Generator
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../"))

from ffmpeg_progress_yield import FfmpegProgress  # noqa: E402

_TEST_ASSET = os.path.join(os.path.dirname(__file__), "test.mp4")


def count_ffmpeg_processes():
    """Count the number of running ffmpeg processes."""
    try:
        result = subprocess.run(
            ["pgrep", "-c", "ffmpeg"], capture_output=True, text=True
        )
        return int(result.stdout.strip()) if result.returncode == 0 else 0
    except (subprocess.CalledProcessError, ValueError):
        return 0


class TestLibrary:
    cmd = [
        "ffmpeg",
        "-i",
        _TEST_ASSET,
        "-c:v",
        "libx264",
        "-vf",
        "scale=1920x1080",
        "-preset",
        "fast",
        "-f",
        "null",
        "/dev/null",
    ]

    unknown_dur_cmd = [
        "ffmpeg",
        "-re",
        "-f",
        "lavfi",
        "-i",
        "testsrc=d=10",
        "-t",
        "5",
        "-f",
        "null",
        "/dev/null",
    ]

    def test_library(self):
        ff = FfmpegProgress(TestLibrary.cmd)
        elapsed = 0
        for progress in ff.run_command_with_progress():
            print(f"{progress}/100")
            assert progress >= elapsed
            elapsed = progress
        # assert that we get 100% progress
        assert elapsed == 100

    def test_unknown_dur(self):
        ff = FfmpegProgress(TestLibrary.unknown_dur_cmd)
        progresses = set([0.0])
        for progress in ff.run_command_with_progress():
            progresses.add(progress)
        # assert that we get only 0 and 100% progress since we have no implicit duration
        assert list(progresses) == [0, 100]

    def test_manual_dur(self):
        ff = FfmpegProgress(TestLibrary.unknown_dur_cmd)
        progresses = set([0.0])
        for progress in ff.run_command_with_progress(duration_override=5):
            progresses.add(progress)
        # assert that we get more than just 0 and 100
        assert len(progresses) > 2

    def test_getting_stderr(self):
        ff = FfmpegProgress(TestLibrary.cmd)
        for progress in ff.run_command_with_progress():
            print(f"{progress}/100")
            if progress > 0 and ff.stderr is not None:
                assert len(ff.stderr) > 0
                break

    def test_quit(self):
        ff = FfmpegProgress(TestLibrary.cmd)
        proc = None
        for progress in ff.run_command_with_progress():
            print(f"{progress}/100")
            if progress > 0:
                proc = ff.process
                ff.quit()
                break
        # expect that no ffmpeg process is running after this test after sleeping for 1 second
        assert proc is not None
        proc.wait()
        assert proc.returncode == -9

    def test_quit_gracefully(self):
        ff = FfmpegProgress(TestLibrary.cmd)
        proc = None
        for progress in ff.run_command_with_progress():
            print(f"{progress}/100")
            if progress > 0 and ff.process is not None:
                proc = ff.process
                ff.quit_gracefully()
                break
        # expect that no ffmpeg process is running after this test after sleeping for 1 second
        assert proc is not None
        assert proc.returncode == 0

    def test_stderr_callback(self):
        def stderr_callback(line):
            print(line)

        ff = FfmpegProgress(TestLibrary.cmd)
        ff.set_stderr_callback(stderr_callback)
        for progress in ff.run_command_with_progress():
            print(f"{progress}/100")
            if progress > 0:
                break

    def test_progress_with_loglevel_error(self):
        cmd = TestLibrary.cmd + ["-loglevel", "error"]
        ff = FfmpegProgress(cmd)
        for progress in ff.run_command_with_progress():
            print(f"{progress}/100")
            if progress > 0:
                assert 0 < progress < 100
                break

    def test_stderr_without_progress(self):
        ff = FfmpegProgress(TestLibrary.cmd, exclude_progress=True)
        for progress in ff.run_command_with_progress():
            print(f"{progress}/100")
            if progress > 0 and ff.stderr is not None:
                assert len(ff.stderr) > 0
                break
        assert ff.stderr is not None
        assert "out_time=" not in ff.stderr

    def test_stderr_with_progress(self):
        ff = FfmpegProgress(TestLibrary.cmd, exclude_progress=False)
        for progress in ff.run_command_with_progress():
            print(f"{progress}/100")
            if progress > 0 and ff.stderr is not None:
                assert len(ff.stderr) > 0
                break
        assert ff.stderr is not None
        assert "out_time=" in ff.stderr

    def test_context_manager(self):
        """Test that context manager works and cleans up processes."""
        initial_count = count_ffmpeg_processes()

        with FfmpegProgress(TestLibrary.cmd) as ff:
            for progress in ff.run_command_with_progress():
                print(f"{progress}/100")
                if progress > 50:  # Exit early to test cleanup
                    break

        final_count = count_ffmpeg_processes()
        assert final_count <= initial_count

    def test_context_manager_with_exception(self):
        """Test that context manager cleans up even when exceptions occur."""
        initial_count = count_ffmpeg_processes()

        try:
            with FfmpegProgress(TestLibrary.cmd) as ff:
                for progress in ff.run_command_with_progress():
                    print(f"{progress}/100")
                    if progress > 0:
                        raise ValueError("Test exception")
        except ValueError:
            pass  # Expected exception

        final_count = count_ffmpeg_processes()
        assert final_count <= initial_count

    def test_automatic_cleanup_on_exception(self):
        """Test that processes are cleaned up automatically when exceptions occur."""
        initial_count = count_ffmpeg_processes()

        try:
            ff = FfmpegProgress(TestLibrary.cmd)
            for progress in ff.run_command_with_progress():
                print(f"{progress}/100")
                if progress > 0:
                    raise ValueError("Test exception")
        except ValueError:
            pass  # Expected exception

        final_count = count_ffmpeg_processes()
        assert final_count <= initial_count


class TestProgress:
    def test_progress(self):
        cmd = [
            "python3",
            "-m",
            "ffmpeg_progress_yield",
            "ffmpeg",
            "-i",
            _TEST_ASSET,
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-f",
            "null",
            "/dev/null",
        ]
        # Force fallback format for reliable testing
        env = os.environ.copy()
        env["FFMPEG_PROGRESS_NO_TQDM"] = "1"
        ret = subprocess.run(cmd, capture_output=True, universal_newlines=True, env=env)

        # Check for fallback format (X/100) in stdout
        assert "0/100" in ret.stdout
        assert "100.0/100" in ret.stdout or "100/100" in ret.stdout


class TestAsyncLibrary:
    cmd = TestLibrary.cmd

    @pytest.mark.asyncio
    async def test_async_library(self):
        ff = FfmpegProgress(TestAsyncLibrary.cmd)
        elapsed = 0
        async for progress in ff.async_run_command_with_progress():
            print(f"{progress}/100")
            assert progress >= elapsed
            elapsed = progress
        # assert that we get 100% progress
        assert elapsed == 100

    @pytest.mark.asyncio
    async def test_async_quit(self):
        ff = FfmpegProgress(TestAsyncLibrary.cmd)
        proc = None
        async for progress in ff.async_run_command_with_progress():
            print(f"{progress}/100")
            if progress > 0:
                proc = ff.process
                await ff.async_quit()
                break
        assert proc is not None
        await proc.wait()
        assert proc.returncode != 0

    @pytest.mark.asyncio
    async def test_async_quit_gracefully(self):
        ff = FfmpegProgress(TestAsyncLibrary.cmd)
        proc = None
        async for progress in ff.async_run_command_with_progress():
            print(f"{progress}/100")
            if progress > 0 and ff.process is not None:
                proc = ff.process
                await ff.async_quit_gracefully()
                break
        assert proc is not None
        assert proc.returncode == 0

    @pytest.mark.asyncio
    async def test_async_context_manager(self):
        """Test that async context manager works and cleans up processes."""
        initial_count = count_ffmpeg_processes()

        async with FfmpegProgress(TestAsyncLibrary.cmd) as ff:
            async for progress in ff.async_run_command_with_progress():
                print(f"{progress}/100")
                if progress > 50:  # Exit early to test cleanup
                    break

        # Give cleanup a moment
        await asyncio.sleep(0.5)
        final_count = count_ffmpeg_processes()
        assert final_count <= initial_count

    @pytest.mark.asyncio
    async def test_async_context_manager_with_exception(self):
        """Test that async context manager cleans up even when exceptions occur."""
        initial_count = count_ffmpeg_processes()

        try:
            async with FfmpegProgress(TestAsyncLibrary.cmd) as ff:
                async for progress in ff.async_run_command_with_progress():
                    print(f"{progress}/100")
                    if progress > 0:
                        raise ValueError("Test exception")
        except ValueError:
            pass  # Expected exception

        # Give cleanup a moment
        await asyncio.sleep(0.5)
        final_count = count_ffmpeg_processes()
        assert final_count <= initial_count

    @pytest.mark.asyncio
    async def test_async_automatic_cleanup_on_exception(self):
        """Test that async processes are cleaned up automatically when exceptions occur."""
        initial_count = count_ffmpeg_processes()

        try:
            ff = FfmpegProgress(TestAsyncLibrary.cmd)
            async for progress in ff.async_run_command_with_progress():
                print(f"{progress}/100")
                if progress > 0:
                    raise ValueError("Test exception")
        except ValueError:
            pass  # Expected exception

        # Give cleanup a moment
        await asyncio.sleep(0.5)
        final_count = count_ffmpeg_processes()
        assert final_count <= initial_count


@pytest.mark.parametrize(
    "options",
    [
        ["-v", "error"],
        ["-loglevel", "warning"],
        ["-v", "quiet"],
        ["-v", "24"],
        ["-loglevel", "level+fatal"],
        ["-v", "warning", "-loglevel", "+repeat"],
    ],
)
def test_progress_when_duration_log_is_suppressed(options):
    ff = FfmpegProgress(
        ["ffmpeg", *options, "-i", _TEST_ASSET, "-t", "0.2", "-f", "null", "-"]
    )

    progress = list(ff.run_command_with_progress())

    assert progress[0] == 0
    assert any(0 < value < 100 for value in progress)
    assert progress[-1] == 100


def test_info_loglevel_overrides_earlier_error_loglevel(monkeypatch):
    def unexpected_probe(*args):
        pytest.fail("ffprobe should not run when FFmpeg logs its input duration")

    monkeypatch.setattr(FfmpegProgress, "_probe_duration", unexpected_probe)
    ff = FfmpegProgress(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-v",
            "info",
            "-i",
            _TEST_ASSET,
            "-t",
            "0.2",
            "-f",
            "null",
            "-",
        ]
    )

    assert any(0 < value < 100 for value in ff.run_command_with_progress())


def test_fractional_duration_from_ffmpeg_output():
    ff = FfmpegProgress(["ffmpeg", "-i", "input.wav"], dry_run=True)
    stderr = ["Input #0, wav, from 'input.wav':"]

    ff._process_output("Duration: 00:00:02.89, start: 0.000000", stderr, None)

    assert ff.total_dur == 2890
    assert ff._process_output("out_time=00:00:01.445000", stderr, None) == 50.0


def test_duration_in_metadata_does_not_consume_an_input():
    ff = FfmpegProgress(["ffmpeg", "-i", "a", "-i", "b"], dry_run=True)
    stderr = []
    for line in (
        "title : Duration: N/A",
        "title : Duration: 00:00:25.00",
        "[info]   Duration: N/A, start: 0.000000",
        "22:01:02.345 [info]   Duration: 00:00:02.89, start: 0.000000",
    ):
        ff._process_output(line, stderr, None)
    assert ff.current_input_idx == 2
    assert ff.total_dur == 2890


def test_unknown_duration_before_looped_image(tmp_path):
    # The first input is unbounded and reports Duration: N/A. The second
    # input is looped, so its reported single-frame duration isn't the
    # output duration. The last (finite) input determines -shortest.
    image = tmp_path / "image.ppm"
    image.write_bytes(b"P6\n16 16\n255\n" + bytes([0, 128, 255]) * 256)
    ff = FfmpegProgress(
        [
            "ffmpeg",
            "-hide_banner",
            "-stats_period",
            "0.001",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=16x16:r=25",
            "-f",
            "image2",
            "-loop",
            "1",
            "-i",
            str(image),
            "-i",
            _TEST_ASSET,
            "-map",
            "0:v",
            "-map",
            "1:v",
            "-map",
            "2:v",
            "-shortest",
            "-f",
            "null",
            "-",
        ]
    )

    progress = list(ff.run_command_with_progress())
    assert ff.total_dur == 10000
    assert progress[0] == 0 and progress[-1] == 100
    assert any(0 < value < 100 for value in progress)


def test_fractional_progress_with_an_exact_duration():
    ff = FfmpegProgress(["ffmpeg", "-i", "input.wav"], dry_run=True)
    ff.total_dur = 890

    assert ff._process_output("out_time=00:00:00.445000", [], 0.89) == 50.0
    assert ff._process_output("out_time=00:00:00.890000", [], 0.89) == 100.0


def test_zero_reported_duration_does_not_divide_by_zero():
    ff = FfmpegProgress(["ffmpeg", "-i", "input.wav"], dry_run=True)
    stderr = ["Input #0, wav, from 'input.wav':"]

    ff._process_output("Duration: 00:00:00.00, start: 0.000000", stderr, None)

    assert ff._process_output("out_time=00:00:00.002000", stderr, None) is None


@pytest.mark.parametrize("loglevel", ["info", "error"])
def test_reuse_progress_instance(loglevel):
    ff = FfmpegProgress(
        [
            "ffmpeg",
            "-loglevel",
            loglevel,
            "-i",
            _TEST_ASSET,
            "-c",
            "copy",
            "-f",
            "null",
            "-",
        ]
    )

    for override, expected_duration in [
        (None, 10000),
        (None, 10000),
        (0, 10000 if loglevel == "error" else None),
        (20, 20000),
        (None, 10000),
    ]:
        progress = list(ff.run_command_with_progress(duration_override=override))
        assert progress[0] == 0
        assert progress[-1] == 100
        assert ff.total_dur == expected_duration
        assert ff.process is None


@pytest.mark.asyncio
@pytest.mark.parametrize("loglevel", ["info", "error"])
async def test_async_reuse_progress_instance(loglevel):
    ff = FfmpegProgress(
        [
            "ffmpeg",
            "-loglevel",
            loglevel,
            "-i",
            _TEST_ASSET,
            "-c",
            "copy",
            "-f",
            "null",
            "-",
        ]
    )

    for override, expected_duration in [
        (None, 10000),
        (None, 10000),
        (0, 10000 if loglevel == "error" else None),
        (20, 20000),
        (None, 10000),
    ]:
        progress = [
            value
            async for value in ff.async_run_command_with_progress(
                duration_override=override
            )
        ]
        assert progress[0] == 0
        assert progress[-1] == 100
        assert ff.total_dur == expected_duration
        assert ff.process is None


_CANCEL_CMD = [
    "ffmpeg",
    "-hide_banner",
    "-re",
    "-f",
    "lavfi",
    "-i",
    "testsrc=size=32x32:rate=10",
    "-t",
    "5",
    "-f",
    "null",
    "-",
]


@pytest.mark.parametrize("graceful", [False, True])
def test_stop_then_resume_progress(graceful):
    ff = FfmpegProgress(_CANCEL_CMD)
    progress = ff.run_command_with_progress(duration_override=5)
    assert isinstance(progress, Generator)
    try:
        assert next(progress) == 0
        process = ff.process
        if graceful:
            ff.quit_gracefully()
        else:
            ff.quit()
        process.wait(timeout=5)
        assert list(progress) == []
        assert ff.process is None
    finally:
        progress.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("graceful", [False, True])
async def test_async_stop_then_resume_progress(graceful):
    ff = FfmpegProgress(_CANCEL_CMD)
    progress = ff.async_run_command_with_progress(duration_override=5)
    assert isinstance(progress, AsyncGenerator)
    try:
        assert await anext(progress) == 0
        process = ff.process
        if graceful:
            await asyncio.wait_for(ff.async_quit_gracefully(), timeout=5)
        else:
            await ff.async_quit()
        assert process.returncode is not None
        assert [value async for value in progress] == []
        assert ff.process is None
    finally:
        await progress.aclose()


def test_stop_progress_from_another_thread():
    ff = FfmpegProgress(_CANCEL_CMD)
    reading = Event()
    resume = Event()

    def callback(line):
        reading.set()
        if not resume.wait(timeout=5):
            raise TimeoutError("test thread did not resume")

    ff.set_stderr_callback(callback)
    with ThreadPoolExecutor(max_workers=1) as executor:
        result = executor.submit(
            lambda: list(ff.run_command_with_progress(duration_override=5))
        )
        try:
            assert reading.wait(timeout=5)
            process = ff.process
            ff.quit()
            process.wait(timeout=5)
        finally:
            resume.set()
        assert result.result(timeout=5) == [0]
        assert ff.process is None


def test_cancelled_iterator_does_not_consume_next_run():
    ff = FfmpegProgress(_CANCEL_CMD)
    old = ff.run_command_with_progress(duration_override=5)
    assert isinstance(old, Generator)
    assert next(old) == 0
    first = ff.process
    ff.quit()
    first.wait(timeout=5)

    new = ff.run_command_with_progress(duration_override=5)
    assert isinstance(new, Generator)
    try:
        assert next(new) == 0
        second = ff.process
        assert list(old) == []
        assert ff.process is second
        assert second.poll() is None
    finally:
        old.close()
        new.close()


@pytest.mark.asyncio
async def test_timed_out_graceful_stop_reaps_process():
    ff = FfmpegProgress([_CANCEL_CMD[0], "-nostdin", *_CANCEL_CMD[1:]])
    progress = ff.async_run_command_with_progress(duration_override=5)
    assert isinstance(progress, AsyncGenerator)
    assert await anext(progress) == 0
    process = ff.process
    try:
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(ff.async_quit_gracefully(), timeout=0.25)
        assert process.returncode is not None
        assert ff.process is None
        assert [value async for value in progress] == []
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
        await progress.aclose()


def test_failed_graceful_stop_reaps_process(monkeypatch):
    ff = FfmpegProgress(_CANCEL_CMD)
    progress = ff.run_command_with_progress(duration_override=5)
    assert isinstance(progress, Generator)
    assert next(progress) == 0
    process = ff.process

    def fail(**kwargs):
        raise BrokenPipeError

    monkeypatch.setattr(process, "communicate", fail)
    try:
        with pytest.raises(BrokenPipeError):
            ff.quit_gracefully()
        assert process.poll() is not None
        assert list(progress) == []
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        progress.close()


def test_restart_from_stderr_callback_keeps_new_run_state():
    ff = FfmpegProgress(["ffmpeg", "-i", _TEST_ASSET, "-c", "copy", "-f", "null", "-"])
    new = ff.run_command_with_progress()
    assert isinstance(new, Generator)

    def restart(line):
        if "Duration:" in line and ff.process is first:
            ff.quit()
            first.wait(timeout=5)
            next(new)

    ff.set_stderr_callback(restart)
    old = ff.run_command_with_progress()
    assert isinstance(old, Generator)
    try:
        assert next(old) == 0
        first = ff.process
        assert list(old) == []
        assert ff.current_input_idx == 0
        assert ff.stderr is None
        assert ff.total_dur is None
        assert list(new)[-1] == 100
    finally:
        old.close()
        new.close()


def test_reject_overlapping_run_without_losing_process():
    ff = FfmpegProgress(_CANCEL_CMD)
    first = ff.run_command_with_progress(duration_override=5)
    second = ff.run_command_with_progress(duration_override=10)
    assert isinstance(first, Generator)
    assert isinstance(second, Generator)
    assert next(first) == 0
    original = ff.process
    try:
        with pytest.raises(RuntimeError, match="already running"):
            next(second)
        assert ff.process is original
        assert ff.total_dur == 5000
        assert original.poll() is None
    finally:
        second.close()
        first.close()
        if original.poll() is None:
            original.kill()
            original.wait(timeout=5)
    assert ff.process is None


@pytest.mark.asyncio
async def test_reject_overlapping_async_run_without_losing_process():
    ff = FfmpegProgress(_CANCEL_CMD)
    first = ff.async_run_command_with_progress(duration_override=5)
    second = ff.async_run_command_with_progress(duration_override=10)
    assert isinstance(first, AsyncGenerator)
    assert isinstance(second, AsyncGenerator)
    assert await anext(first) == 0
    original = ff.process
    try:
        with pytest.raises(RuntimeError, match="already running"):
            await anext(second)
        assert ff.process is original
        assert ff.total_dur == 5000
        assert original.returncode is None
    finally:
        await second.aclose()
        await first.aclose()
        if original.returncode is None:
            original.kill()
            await original.wait()
    assert ff.process is None


@pytest.mark.asyncio
async def test_reject_second_run_while_async_spawn_pending(monkeypatch):
    ff = FfmpegProgress(_CANCEL_CMD)
    first = ff.async_run_command_with_progress(duration_override=5)
    second = ff.async_run_command_with_progress(duration_override=10)
    assert isinstance(first, AsyncGenerator)
    assert isinstance(second, AsyncGenerator)
    entered = asyncio.Event()
    release = asyncio.Event()
    spawn = asyncio.create_subprocess_exec

    async def delayed_spawn(*args, **kwargs):
        if not entered.is_set():
            entered.set()
            await release.wait()
        return await spawn(*args, **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", delayed_spawn)
    pending = asyncio.ensure_future(anext(first))
    await asyncio.wait_for(entered.wait(), timeout=5)
    try:
        with pytest.raises(RuntimeError, match="already running"):
            await anext(second)
    finally:
        await second.aclose()
        release.set()
        await pending
        await first.aclose()
    assert ff.process is None


def test_spawn_failure_does_not_reserve_instance(monkeypatch):
    ff = FfmpegProgress(_CANCEL_CMD)
    popen = subprocess.Popen

    def fail(*args, **kwargs):
        raise OSError("spawn failed")

    monkeypatch.setattr(subprocess, "Popen", fail)
    with pytest.raises(OSError, match="spawn failed"):
        next(ff.run_command_with_progress())
    assert ff.process is None

    monkeypatch.setattr(subprocess, "Popen", popen)
    run = ff.run_command_with_progress()
    assert isinstance(run, Generator)
    try:
        assert next(run) == 0
        assert ff.process is not None
    finally:
        run.close()


@pytest.mark.asyncio
async def test_async_spawn_failure_does_not_reserve_instance(monkeypatch):
    ff = FfmpegProgress(_CANCEL_CMD)
    spawn = asyncio.create_subprocess_exec

    async def fail(*args, **kwargs):
        raise OSError("spawn failed")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fail)
    with pytest.raises(OSError, match="spawn failed"):
        await anext(ff.async_run_command_with_progress())
    assert ff.process is None

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    run = ff.async_run_command_with_progress()
    assert isinstance(run, AsyncGenerator)
    try:
        assert await anext(run) == 0
        assert ff.process is not None
    finally:
        await run.aclose()
