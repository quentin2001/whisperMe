#!/usr/bin/env python3
"""whisperMe 生产模式启动器：启动后台服务器 -> 打开浏览器 -> 自身退出"""
import argparse
import atexit
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser


def create_windows_shortcut(root_dir):
    shortcut_path = os.path.join(root_dir, "whisperMe.lnk")
    if os.path.exists(shortcut_path):
        return
    icon_path = os.path.join(root_dir, "assets", "logo.ico")
    cmd_args = (
        "/c if exist venv\\\\Scripts\\\\python.exe (venv\\\\Scripts\\\\python.exe scripts\\\\launcher.py --foreground) "
        "else if exist python\\\\python.exe (python\\\\python.exe scripts\\\\launcher.py --foreground) "
        "else (python scripts\\\\launcher.py --foreground)"
    )
    ps = (
        f'$s=(New-Object -ComObject WScript.Shell).CreateShortcut("{shortcut_path}");'
        f'$s.TargetPath="cmd.exe";$s.Arguments=\'{cmd_args}\';'
        f'$s.WorkingDirectory="{root_dir}";$s.IconLocation="{icon_path}";'
        f'$s.Description="Launch whisperMe AI Podcast Workspace";$s.Save()'
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def create_mac_app_bundle(root_dir):
    app_dir = os.path.join(root_dir, "whisperMe.app")
    info_plist = os.path.join(app_dir, "Contents", "Info.plist")
    if os.path.exists(info_plist):
        return
    macos_dir = os.path.join(app_dir, "Contents", "MacOS")
    res_dir = os.path.join(app_dir, "Contents", "Resources")
    try:
        os.makedirs(macos_dir, exist_ok=True)
        os.makedirs(res_dir, exist_ok=True)
        with open(info_plist, "w", encoding="utf-8") as f:
            f.write(
                '<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                '"http://www.apple.com/DTDs/PropertyList-1.0.dtd"><plist version="1.0"><dict>'
                "<key>CFBundleExecutable</key><string>whisperMe</string><key>CFBundleIconFile</key><string>logo.icns</string>"
                "<key>CFBundleIdentifier</key><string>com.quentin.whisperme</string><key>CFBundleName</key><string>whisperMe</string>"
                "<key>CFBundlePackageType</key><string>APPL</string><key>CFBundleShortVersionString</key><string>1.0.3</string>"
                "<key>LSMinimumSystemVersion</key><string>10.10.0</string></dict></plist>"
            )
        launcher_sh = os.path.join(macos_dir, "whisperMe")
        with open(launcher_sh, "w", encoding="utf-8") as f:
            f.write(
                '#!/bin/bash\nAPP_DIR="$(cd "$(dirname "$0")/../../.." && pwd)"\ncd "$APP_DIR"\n'
                'PYTHON_BIN="python3"; [ -f "venv/bin/python" ] && PYTHON_BIN="venv/bin/python"\n'
                'osascript -e "tell application \\"Terminal\\" to do script \\"cd \'$APP_DIR\' && $PYTHON_BIN scripts/launcher.py --foreground\\""\n'
            )
        os.chmod(launcher_sh, 0o755)
        for name in ("start.sh", "start.command"):
            sf = os.path.join(root_dir, name)
            if os.path.exists(sf):
                os.chmod(sf, 0o755)
        icns = os.path.join(root_dir, "assets", "logo.icns")
        if os.path.exists(icns):
            shutil.copyfile(icns, os.path.join(res_dir, "logo.icns"))
        subprocess.run(["touch", app_dir], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


ROOT_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
if not getattr(sys, "frozen", False) and not os.path.isdir(os.path.join(ROOT_DIR, "backend")):
    ROOT_DIR = os.path.dirname(ROOT_DIR)

BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
PORT = 9101
URL = f"http://localhost:{PORT}"


def check_port_in_use(port: int) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            return s.connect_ex(("127.0.0.1", port)) == 0
    except Exception:
        return False


def find_python():
    candidates = (
        [os.path.join(ROOT_DIR, "python", "python.exe"), os.path.join(ROOT_DIR, "venv", "Scripts", "python.exe")]
        if sys.platform == "win32"
        else [os.path.join(ROOT_DIR, "python", "bin", "python3"), os.path.join(ROOT_DIR, "venv", "bin", "python")]
    )
    return next((c for c in candidates if os.path.isfile(c)), sys.executable)


def wait_for_server(timeout=30):
    start = time.time()
    while time.time() - start < timeout:
        try:
            with urllib.request.urlopen(urllib.request.Request(URL, method="GET"), timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.3)
    return False


def main():
    if sys.platform == "win32":
        create_windows_shortcut(ROOT_DIR)
        os.system("")
    elif sys.platform == "darwin":
        create_mac_app_bundle(ROOT_DIR)

    parser = argparse.ArgumentParser()
    parser.add_argument("--foreground", action="store_true", help="前台运行模式")
    args = parser.parse_args()

    banner = "\n".join([
        "  \033[38;2;233;64;87m           _     _                             __  __       \033[0m",
        "  \033[38;2;242;113;33m __      _| |__  _ ___ _ __   ___ _ __        | \\  / | ___  \033[0m",
        "  \033[38;2;242;113;33m \\ \\ /\\ / / '_ \\| / __| '_ \\ / _ \\ '__|       | |\\/| |/ _ \\ \033[0m",
        "  \033[38;2;138;35;135m   \\_/\\_/ |_| |_|_|___/ .__/ \\___|_|          |_|  |_|\\___| \033[0m",
        "  \033[3m\033[38;2;138;35;135m         A I   P o d c a s t   W o r k s p a c e     \033[0m",
        "======================================================================",
    ])
    if not args.foreground:
        print(banner)

    if check_port_in_use(PORT):
        msg = f"whisperMe 启动失败：端口 {PORT} 已被占用。如需重启，请先运行 stop.bat / stop.sh。"
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(0, msg, "whisperMe", 0x10)
            except Exception:
                pass
        print(msg)
        sys.exit(1)

    frontend_dist = os.path.join(ROOT_DIR, "frontend", "dist")
    if not os.path.isdir(frontend_dist):
        print(f"  ⚠️  前端静态文件不存在: {frontend_dist}\n     请先运行: cd frontend && npm run build")
        sys.exit(1)

    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", "NO_PROXY": "localhost,127.0.0.1"}
    logs_dir = os.path.join(ROOT_DIR, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    log_file = os.path.join(logs_dir, "whisperMe.log")
    cmd = [find_python(), "-u", "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT)]

    if args.foreground:
        atexit.register(lambda: (sys.stdout.write("\033[r\033[0m\033[999;1H\n"), sys.stdout.flush()))
        sys.stdout.write(f"\033[2J\033[H{banner}\n\033[8;r\033[8;1H")
        sys.stdout.flush()
        print("  ⏳ 正在启动服务...")
        server = subprocess.Popen(cmd, cwd=BACKEND_DIR, env=env)
    else:
        print("  ⏳ 正在启动服务...")
        with open(log_file, "a", encoding="utf-8") as log:
            kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {"start_new_session": True}
            server = subprocess.Popen(cmd, cwd=BACKEND_DIR, stdout=log, stderr=subprocess.STDOUT, env=env, **kw)

    with open(os.path.join(ROOT_DIR, ".whisperMe.pid"), "w") as f:
        f.write(str(server.pid))

    if wait_for_server():
        print(f"  🟢 服务已启动: {URL}\n  📁 日志文件:    {log_file}\n  🛑 停止方式:    运行 stop.bat 或访问 {URL}/api/shutdown\n")
        webbrowser.open(URL)
    else:
        print(f"  ❌ 启动超时，请查看日志: {log_file}")
        sys.exit(1)

    if args.foreground:
        print("\n  👉 提示: 请保持此窗口打开。按 Ctrl+C 随时停止服务...")
        try:
            server.wait()
        except KeyboardInterrupt:
            server.terminate()
            sys.stdout.write("\033[r\033[0m\033[999;1H\n")
            sys.stdout.flush()
            print("  🛑 服务已优雅退出。")
    sys.exit(0)


if __name__ == "__main__":
    main()
