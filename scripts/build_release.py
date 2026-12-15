import glob
import io
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile


def run_cmd(cmd, cwd=None):
    print(f"Running: {' '.join(cmd)}")
    subprocess.run(cmd, cwd=cwd, check=True, shell=True)


def ignore_files(_, contents):
    return [x for x in contents if x in ("__pycache__", ".pytest_cache", "venv", "tests") or x.startswith("whisperme.db")]


def zip_dir(src_dir, zip_path, unix_sh=False):
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(src_dir):
            for f in files:
                fp = os.path.join(root, f)
                arc = os.path.relpath(fp, src_dir)
                if unix_sh and f.endswith(".sh"):
                    zi = zipfile.ZipInfo.from_file(fp, arc)
                    zi.create_system = 3
                    zi.external_attr = 0o100755 << 16
                    zf.writestr(zi, open(fp, "rb").read().replace(b"\r\n", b"\n"))
                else:
                    zf.write(fp, arc)


def archive_unix_app(src_dir, zip_path):
    return zip_dir(src_dir, zip_path, unix_sh=True)


def main():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    release_dir = os.path.join(base_dir, "release")
    app_win, app_unix = os.path.join(release_dir, "whisperMe_Windows"), os.path.join(release_dir, "whisperMe_Unix")
    shutil.rmtree(release_dir, ignore_errors=True)
    os.makedirs(app_win, exist_ok=True)
    os.makedirs(app_unix, exist_ok=True)

    fe_dir = os.path.join(base_dir, "frontend")
    run_cmd(["npm", "install"], cwd=fe_dir)
    run_cmd(["npm", "run", "build"], cwd=fe_dir)

    for app_dir in (app_win, app_unix):
        for sub in ("backend", "scripts", "assets"):
            src = os.path.join(base_dir, sub)
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(app_dir, sub), ignore=ignore_files)
        shutil.copytree(os.path.join(fe_dir, "dist"), os.path.join(app_dir, "frontend", "dist"))
        for f in ("README.md", "VERSION", "LICENSE"):
            fp = os.path.join(base_dir, f)
            if os.path.exists(fp):
                shutil.copy2(fp, app_dir)

    for f in ("start.bat", "stop.bat", "whisperMe.lnk"):
        if os.path.exists(os.path.join(base_dir, f)):
            shutil.copy2(os.path.join(base_dir, f), app_win)
    for f in ("start.sh", "start.command"):
        if os.path.exists(os.path.join(base_dir, f)):
            shutil.copy2(os.path.join(base_dir, f), app_unix)

    py_dest = os.path.join(app_win, "python")
    os.makedirs(py_dest, exist_ok=True)
    py_url = "https://www.python.org/ftp/python/3.12.4/python-3.12.4-embed-amd64.zip"
    with urllib.request.urlopen(urllib.request.Request(py_url, headers={"User-Agent": "Mozilla/5.0"})) as r:
        with zipfile.ZipFile(io.BytesIO(r.read())) as z:
            z.extractall(py_dest)
    for pth in glob.glob(os.path.join(py_dest, "*._pth")):
        open(pth, "w", encoding="utf-8").write(open(pth, encoding="utf-8").read().replace("#import site", "import site"))

    temp_deps = os.path.join(base_dir, "temp_deps")
    site_pkgs = os.path.join(temp_deps, "site-packages")
    shutil.rmtree(temp_deps, ignore_errors=True)
    os.makedirs(site_pkgs, exist_ok=True)

    run_cmd([sys.executable, "-m", "pip", "install", "-r", os.path.join(base_dir, "backend", "requirements.txt"), "-t", site_pkgs, "--extra-index-url", "https://download.pytorch.org/whl/cpu"])
    for rel in (("torch", "include"), ("torch", "test"), ("numpy", "tests")):
        shutil.rmtree(os.path.join(site_pkgs, *rel), ignore_errors=True)
    for lib in glob.glob(os.path.join(site_pkgs, "torch", "lib", "*.lib")):
        try: os.remove(lib)
        except OSError: pass
    for p in glob.glob(os.path.join(site_pkgs, "**", "__pycache__"), recursive=True):
        shutil.rmtree(p, ignore_errors=True)

    os.makedirs(os.path.join(app_win, "deps"), exist_ok=True)
    with tarfile.open(os.path.join(app_win, "deps", "Dependencies.tar.gz"), "w:gz") as tar:
        tar.add(site_pkgs, arcname="site-packages")

    zip_dir(app_win, os.path.join(release_dir, "whisperMe-Windows.zip"))
    zip_dir(app_unix, os.path.join(release_dir, "whisperMe-macOS.zip"), unix_sh=True)

    models_dir = os.path.join(base_dir, "models")
    if os.path.exists(models_dir):
        with zipfile.ZipFile(os.path.join(release_dir, "whisperMe-Models-Expansion-Pack.zip"), "w", zipfile.ZIP_DEFLATED) as zf:
            for root, _, files in os.walk(models_dir):
                for f in files:
                    if f not in (".DS_Store", ".gitkeep"):
                        fp = os.path.join(root, f)
                        zf.write(fp, os.path.join("models", os.path.relpath(fp, models_dir)))

    for d in (temp_deps, app_win, app_unix):
        shutil.rmtree(d, ignore_errors=True)
    print("Build and release completed successfully!")


if __name__ == "__main__":
    main()
