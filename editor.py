"""Raise the target workspace window, then open a Codex conversation URI."""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import time
import uuid
from ctypes import wintypes as w
from pathlib import Path, PureWindowsPath


class EditorError(RuntimeError):
    pass


def local_workspace(value: str) -> Path | None:
    if value.startswith("\\\\?\\UNC\\"):
        value = "\\\\" + value[8:]
    elif value.startswith("\\\\?\\"):
        value = value[4:]
    path = Path(value)
    return path if value and path.is_absolute() and path.is_dir() else None


def chat_uri(thread_id: str):
    try:
        safe_id = str(uuid.UUID(thread_id))
    except ValueError as exc:
        raise EditorError("这条会话没有可用的聊天链接。") from exc
    return f"vscode://openai.chatgpt/local/{safe_id}"


def window_match(windows: list[tuple[int, str]], workspace: str, *, ancestors=True) -> int | None:
    if not workspace:
        return None
    parts = list(PureWindowsPath(workspace).parts)
    for part in reversed(parts[1:] if ancestors else parts[-1:]):
        matches = []
        for handle, title in windows:
            segments = re.split(r" [–—-] ", title.casefold())
            # Prefer the workspace segment to the name of the editor tab.
            workspace_labels = segments[1:-1] if len(segments) >= 3 else segments[:-1]
            if part.casefold() in workspace_labels:
                matches.append(handle)
        if len(matches) > 1:
            return None
        if matches:
            return matches[0]
    return None


def code_exe() -> str | None:
    which = shutil.which("Code.exe") or shutil.which("code")
    guesses = [Path(which)] if which else []
    if which:
        guesses.append(Path(which).parent.parent / "Code.exe")
    for folder in (os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles"),
                   os.environ.get("ProgramFiles(x86)")):
        if folder:
            guesses += [Path(folder) / "Programs/Microsoft VS Code/Code.exe",
                        Path(folder) / "Microsoft VS Code/Code.exe"]
    try:
        import winreg
        for scope in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(scope, r"Software\Microsoft\Windows\CurrentVersion\App Paths\Code.exe") as key:
                    guesses.append(Path(winreg.QueryValue(key, None)))
            except OSError:
                pass
    except ImportError:
        pass
    return next((str(x) for x in guesses if x.suffix.lower() == ".exe" and x.is_file()), None)


if os.name == "nt":
    _user = ctypes.WinDLL("user32", use_last_error=True)
    _callback = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    _user.EnumWindows.argtypes = (_callback, w.LPARAM)
    _user.GetWindowTextW.argtypes = (w.HWND, w.LPWSTR, ctypes.c_int)
    _user.IsWindowVisible.argtypes = (w.HWND,)
    _user.IsIconic.argtypes = (w.HWND,)
    _user.ShowWindowAsync.argtypes = (w.HWND, ctypes.c_int)
    _user.SetForegroundWindow.argtypes = (w.HWND,)
    _user.GetForegroundWindow.restype = w.HWND


def code_windows() -> list[tuple[int, str]]:
    result = []
    if os.name != "nt":
        return result

    @_callback
    def receive(handle, _):
        if _user.IsWindowVisible(handle):
            title = ctypes.create_unicode_buffer(2048)
            _user.GetWindowTextW(handle, title, len(title))
            if title.value.casefold().endswith("visual studio code"):
                result.append((handle, title.value))
        return True

    _user.EnumWindows(receive, 0)
    return result


def code_start(exe: str, *args: str):
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in ("ELECTRON_RUN_AS_NODE", "VSCODE_IPC_HOOK_CLI")}
    try:
        subprocess.Popen([exe, *args], env=env, cwd=str(Path(exe).parent), stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as exc:
        raise EditorError("无法启动 VS Code。") from exc


def foreground(handle: int) -> bool:
    if _user.IsIconic(handle):
        _user.ShowWindowAsync(handle, 9)
    _user.SetForegroundWindow(handle)
    for _ in range(10):
        if _user.GetForegroundWindow() == handle:
            return True
        time.sleep(0.05)
    return False


def open_chat(thread_id: str, cwd: str, *, target_window: int | None = None) -> str:
    if os.name != "nt":
        raise EditorError("聊天跳转目前支持 Windows。")
    uri, exe = chat_uri(thread_id), code_exe()
    ws, windows = local_workspace(cwd), code_windows()
    handle = target_window
    if not exe:
        if windows and ws:
            raise EditorError("找不到 VS Code 程序。请将 VS Code 添加到 PATH 后再试。")
        try:
            os.startfile(uri)
        except OSError as exc:
            raise EditorError("找不到 VS Code。请安装 VS Code 和 Codex 扩展。") from exc
        return "已发送链接 · 若 VS Code 提示，请选择「打开」"

    if ws:
        handle = handle or window_match(windows, str(ws))
        if handle is None:
            before = {handle for handle, _ in windows}
            code_start(exe, "--new-window", "--", str(ws))
            until = time.monotonic() + 10
            while handle is None and time.monotonic() < until:
                time.sleep(0.15)
                windows = code_windows()
                fresh = [(h, t) for h, t in windows if h not in before]
                handle = window_match(fresh, str(ws), ancestors=False)
                if handle is None and len(fresh) == 1 and _user.GetForegroundWindow() == fresh[0][0]:
                    handle = fresh[0][0]
        if handle is None or not foreground(handle):
            raise EditorError("工作区已请求打开。请切到对应 VS Code 窗口后重试。")
    code_start(exe, "--open-url", "--", uri)
    return "已发送链接 · 若 VS Code 提示，请选择「打开」"
