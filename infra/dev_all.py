#!/usr/bin/env python3
"""在同一个终端启动 VoxAgent 的本地服务并汇总日志。"""

from __future__ import annotations

import argparse
import ctypes
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WINDOWS_JDK17 = Path("C:/Program Files/Java/jdk-17")

RESET = "\033[0m"
BOLD_YELLOW = "\033[1;33m"
BOLD_BLUE = "\033[1;34m"
BOLD_CYAN = "\033[1;36m"
BOLD_MAGENTA = "\033[1;35m"
BOLD_GREEN = "\033[1;32m"
BOLD_RED = "\033[1;31m"

_PRINT_LOCK = threading.Lock()


@dataclass(slots=True)
class ManagedService:
    """受管理子进程的配置和运行句柄。"""

    name: str
    color: str
    cmd: list[str]
    cwd: Path
    env: dict[str, str]
    proc: subprocess.Popen[bytes] | None = None


def _enable_windows_ansi_and_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    if os.name != "nt":
        return

    try:
        kernel32 = ctypes.windll.kernel32
        enable_vt_processing = 0x0004
        for std_handle_id in (-11, -12):  # STD_OUTPUT_HANDLE（标准输出）和 STD_ERROR_HANDLE（标准错误）
            handle = kernel32.GetStdHandle(std_handle_id)
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | enable_vt_processing)
    except Exception:
        pass


def _decode_line(raw: bytes) -> str:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("gb18030", errors="replace")
    return text.rstrip("\r\n")


def _log(tag: str, color: str, message: str) -> None:
    prefix = f"{color}[{tag:<14}]{RESET}"
    with _PRINT_LOCK:
        print(f"{prefix} {message}", flush=True)


def _resolve_executable(*candidates: str) -> str:
    for name in candidates:
        found = shutil.which(name)
        if found:
            return found
    raise FileNotFoundError(
        f"找不到可执行命令 ({' / '.join(candidates)})，请确认已安装并加入 PATH。"
    )


def _run_preflight_command(tag: str, color: str, cmd: list[str], cwd: Path) -> int:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    assert proc.stdout is not None
    for raw_line in iter(proc.stdout.readline, b""):
        _log(tag, color, _decode_line(raw_line))
    return proc.wait()


def _prepare_call_control_env(base_env: dict[str, str]) -> dict[str, str]:
    env = base_env.copy()
    configured_java_home = env.get("CALL_CONTROL_JAVA_HOME", "").strip()
    java_home_path: Path | None = None

    if configured_java_home:
        candidate = Path(configured_java_home)
        if candidate.is_dir():
            java_home_path = candidate
    elif os.name == "nt" and DEFAULT_WINDOWS_JDK17.is_dir():
        java_home_path = DEFAULT_WINDOWS_JDK17

    if java_home_path is not None:
        env["JAVA_HOME"] = str(java_home_path)
        bin_dir = str(java_home_path / "bin")
        env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"

    utf8_jvm_flags = "-Dfile.encoding=UTF-8 -Dsun.stdout.encoding=UTF-8 -Dsun.stderr.encoding=UTF-8"
    existing_opts = env.get("JAVA_TOOL_OPTIONS", "").strip()
    if "-Dfile.encoding=" not in existing_opts:
        env["JAVA_TOOL_OPTIONS"] = f"{existing_opts} {utf8_jvm_flags}".strip()

    return env


def _build_services() -> list[ManagedService]:
    base_env = os.environ.copy()
    base_env["PYTHONUTF8"] = "1"
    base_env["PYTHONUNBUFFERED"] = "1"
    base_env["FORCE_COLOR"] = "1"

    mvn_bin = (
        _resolve_executable("mvn.cmd", "mvn")
        if os.name == "nt"
        else _resolve_executable("mvn")
    )
    npm_bin = (
        _resolve_executable("npm.cmd", "npm")
        if os.name == "nt"
        else _resolve_executable("npm")
    )

    call_control_env = _prepare_call_control_env(base_env)

    return [
        ManagedService(
            name="call-control",
            color=BOLD_CYAN,
            cmd=[
                mvn_bin,
                "-f",
                str(REPO_ROOT / "apps" / "call-control" / "pom.xml"),
                "spring-boot:run",
            ],
            cwd=REPO_ROOT,
            env=call_control_env,
        ),
        ManagedService(
            name="voice-agent",
            color=BOLD_MAGENTA,
            cmd=[
                sys.executable,
                "-m",
                "uv",
                "run",
                "--directory",
                str(REPO_ROOT / "apps" / "voice-agent"),
                "voice-agent",
                "dev",
            ],
            cwd=REPO_ROOT,
            env=base_env.copy(),
        ),
        ManagedService(
            name="dialer-console",
            color=BOLD_GREEN,
            cmd=[
                npm_bin,
                "--prefix",
                str(REPO_ROOT / "apps" / "dialer-console"),
                "run",
                "dev",
            ],
            cwd=REPO_ROOT,
            env=base_env.copy(),
        ),
    ]


def _stream_output(service: ManagedService) -> None:
    proc = service.proc
    if proc is None or proc.stdout is None:
        return
    try:
        for raw_line in iter(proc.stdout.readline, b""):
            _log(service.name, service.color, _decode_line(raw_line))
    except Exception as exc:
        _log("system", BOLD_RED, f"读取 {service.name} 日志流异常: {exc}")


def _terminate_service(service: ManagedService) -> None:
    proc = service.proc
    if proc is None or proc.poll() is not None:
        return

    if proc.stdin is not None:
        try:
            proc.stdin.close()
        except Exception:
            pass

    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass


def main(argv: list[str] | None = None) -> int:
    _enable_windows_ansi_and_utf8()

    parser = argparse.ArgumentParser(
        description="Start Docker infrastructure and all VoxAgent services in a single terminal."
    )
    parser.add_argument(
        "--skip-infra",
        action="store_true",
        help="Skip running `docker compose up -d --wait` before starting application services.",
    )
    args = parser.parse_args(argv)

    env_file = REPO_ROOT / ".env"
    if not env_file.is_file():
        _log(
            "system",
            BOLD_RED,
            "未找到根目录 .env 文件！请先执行 `Copy-Item .env.example .env` 并填入 API Key。",
        )
        return 1

    if not args.skip_infra:
        docker_bin = (
            _resolve_executable("docker.exe", "docker")
            if os.name == "nt"
            else _resolve_executable("docker")
        )
        _log("system", BOLD_YELLOW, "正在启动并等待基础容器健康检查 (LiveKit / MySQL / Redis)...")
        rc = _run_preflight_command(
            "infra",
            BOLD_BLUE,
            [docker_bin, "compose", "up", "-d", "--wait"],
            REPO_ROOT,
        )
        if rc != 0:
            _log("system", BOLD_RED, f"基础容器启动失败 (exit={rc})，请确认 Docker Desktop 已运行。")
            return rc

    if not (REPO_ROOT / "apps" / "voice-agent" / ".venv").is_dir():
        _log("system", BOLD_YELLOW, "首次初始化 voice-agent 虚拟环境 (uv sync)...")
        rc = _run_preflight_command(
            "voice-agent",
            BOLD_MAGENTA,
            [sys.executable, "-m", "uv", "sync", "--directory", str(REPO_ROOT / "apps" / "voice-agent")],
            REPO_ROOT,
        )
        if rc != 0:
            return rc

    if not (REPO_ROOT / "apps" / "dialer-console" / "node_modules").is_dir():
        npm_bin = (
            _resolve_executable("npm.cmd", "npm")
            if os.name == "nt"
            else _resolve_executable("npm")
        )
        _log("system", BOLD_YELLOW, "首次安装 dialer-console 前端依赖 (npm ci)...")
        rc = _run_preflight_command(
            "dialer-console",
            BOLD_GREEN,
            [npm_bin, "--prefix", str(REPO_ROOT / "apps" / "dialer-console"), "ci"],
            REPO_ROOT,
        )
        if rc != 0:
            return rc

    try:
        services = _build_services()
    except FileNotFoundError as exc:
        _log("system", BOLD_RED, str(exc))
        return 1

    stop_requested = False

    def _request_stop(_signum: int, _frame: object) -> None:
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGINT, _request_stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _request_stop)

    _log(
        "system",
        BOLD_YELLOW,
        "正在单终端并行启动 call-control (:8080)、voice-agent、dialer-console (:5173)... 按 Ctrl+C 全部停止",
    )

    threads: list[threading.Thread] = []
    popen_kwargs: dict[str, object] = {}
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True

    try:
        for svc in services:
            svc.proc = subprocess.Popen(
                svc.cmd,
                cwd=str(svc.cwd),
                env=svc.env,
                stdin=subprocess.PIPE,  # 保持标准输入管道打开，让 Vite 开发服务器持续运行。
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                **popen_kwargs,  # type: ignore[arg-type]
            )
            reader = threading.Thread(
                target=_stream_output,
                args=(svc,),
                name=f"log-{svc.name}",
                daemon=True,
            )
            reader.start()
            threads.append(reader)

        while not stop_requested:
            for svc in services:
                if svc.proc is not None:
                    exit_code = svc.proc.poll()
                    if exit_code is not None:
                        _log(
                            "system",
                            BOLD_RED,
                            f"服务 {svc.name} 已退出 (exit={exit_code})，正在停止其余服务...",
                        )
                        return exit_code if exit_code != 0 else 1
            time.sleep(0.25)

        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        _log("system", BOLD_YELLOW, "正在关闭所有应用进程 (Docker 基础容器保持运行，如需关闭可执行 make down)...")
        for svc in reversed(services):
            _terminate_service(svc)
        for reader in threads:
            reader.join(timeout=1.5)
        _log("system", BOLD_YELLOW, "全部应用服务已停止。")


if __name__ == "__main__":
    raise SystemExit(main())
