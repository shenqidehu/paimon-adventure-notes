"""组装「派蒙的冒险笔记」v0.1 预览版发布物（仅本地；不联网、不上传、不打 tag）。

用户 2027-01-01 已批准发布（见 docs/plans/V0.1-RELEASE-REPORT.md）：本脚本产出发布物到
``dist/``；git tag ``v0.1.0-preview`` 与 GitHub Release 附件由人工/发布步骤完成，脚本不接触网络。

输入（均需事先构建好，见 docs/releases/RELEASE-NOTES-v0.1-preview.md）：
- Android release APK：``android/build/q1-android-<version>-release.apk``
- Windows 桌面端 exe：``target/release/q1-desktop.exe``
- Python 3.12 embeddable 运行时 + 服务端运行期依赖：``.cache/preview-build/python``
- 自建演示数据（q1.db + files）：``.cache/demo-build/demo-data``
- 服务端源码：``server/app``（复制时不带 __pycache__ / *.pyc）

输出（``dist/``，gitignore、不入库）：
- ``paimon-adventure-notes-<version>-windows-x64.zip``（便携目录的压缩包）
- ``paimon-adventure-notes-<version>-android-arm64.apk``
- ``SHA256SUMS-<version>.txt``
- ``RELEASE-NOTES-v0.1-preview.md``（从 docs/releases/ 复制）

用法（仓库根）：
    ./.venv/Scripts/python.exe tools/release/build_preview.py --build-id 20270101
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BUILD_ID = "20270101"
PREVIEW_TAG = "v0.1.0-preview"

START_SERVER_BAT = r"""@echo off
chcp 65001 >nul
setlocal
set "ROOT=%~dp0"
set "Q1_DB_PATH=%ROOT%demo-data\q1.db"
set "Q1_FILES_DIR=%ROOT%demo-data\files"
title 派蒙的冒险笔记 · 本地服务端（演示数据）
echo 派蒙的冒险笔记 · 本地服务端（演示数据）
echo   地址：http://127.0.0.1:8000
echo   数据：%Q1_DB_PATH%
echo 关闭本窗口即停止服务端。
"%ROOT%python\python.exe" -m uvicorn app.main:app --app-dir "%ROOT%server" --host 127.0.0.1 --port 8000
if errorlevel 1 pause
"""

START_DEMO_BAT = r"""@echo off
chcp 65001 >nul
setlocal
set "ROOT=%~dp0"
echo [1/2] 启动本地服务端（演示数据）...
start "Q1 本地服务端" /min cmd /c ""%ROOT%start-server.bat""
set /a n=0
:wait
curl -s -o nul -m 1 http://127.0.0.1:8000/api/v1/health && goto ready
set /a n+=1
if %n% GEQ 40 goto fail
timeout /t 1 /nobreak >nul
goto wait
:ready
echo [2/2] 打开桌面端（控制中心）...
start "" "%ROOT%q1-desktop.exe"
exit /b 0
:fail
echo 服务端启动超时：请查看任务栏里最小化的「本地服务端」窗口，确认 8000 端口未被占用。
pause
exit /b 1
"""

USAGE_TXT = """派蒙的冒险笔记 · v0.1 预览版（Windows x64 便携包）— 使用说明
================================================================

这是 v0.1 预览版（2027-01-01 用户批准发布）：全部内容为自建演示数据，不含真实题库、教辅内容或个人信息。
桌面端启动时默认自动接入本地数据（探测/拉起本机服务端；便携包用包内 demo-data 演示库并自动登录演示账号；
仓库源码布局用 server/data/q1.db 本地库，需自行登录/注册）；也可先双击 start-demo.bat 再开桌面端。
桌面端 exe 已做 Authenticode 代码签名（自签名预览证书）；公钥证书在包内 q1-preview-codesign.cer。

1. 启动
   - 双击 start-demo.bat：会先最小化启动本地服务端（演示数据，端口 8000），等它就绪后打开桌面端。
   - 也可以先双击 start-server.bat 单独启动服务端，再双击 q1-desktop.exe。
   - 如果 8000 端口被占用，请先关闭占用程序（或自行用 --port 指定其它端口启动
     start-server.bat 里的 uvicorn 命令，并在桌面端设置里填对应地址）。
   - 首次启动 Windows 防火墙可能询问是否允许本地访问：仅本机回环（127.0.0.1）使用即可。

2. 演示账号（仅演示口令，非真实凭据；数据库是自建的演示库）
   - 管理员：demo_admin / demo-admin-2027
   - 普通成员：demo_member / demo-member-2027
   桌面端「设置 → 服务端连接」里填 http://127.0.0.1:8000 与演示账号即可登录。
   也可以自己注册新账号（演示库中首个注册账号为管理员；请勿使用真实常用密码）。

3. 目录
   - q1-desktop.exe         Windows 控制中心（Rust 原生，无 WebView）
   - server\\app\\            本地服务端源码（FastAPI + SQLite）
   - python\\                内置 Python 3.12 运行时与服务端依赖（fastapi/uvicorn/pydantic 等）
   - demo-data\\q1.db        自建演示数据库（演示账号、自编题目/知识节点/评分细则/题型卡/新题型）
   - demo-data\\files\\      演示数据文件目录
   - start-demo.bat / start-server.bat
   - RELEASE-NOTES-v0.1-preview.md  发布说明、已知问题与数据边界
   - q1-preview-codesign.cer  桌面端签名公钥证书（仅公钥，可用于核对签名发布者）

4. 停止 / 回滚 / 清理
   - 关闭桌面端；在任务栏找到最小化的「Q1 本地服务端」窗口并关闭，即可停止服务端。
   - 整个目录可直接删除（不写注册表、不装服务；演示数据改动只发生在 demo-data\\ 内）。
   - 想恢复初始演示数据：删除 demo-data\\ 后从 zip 重新解压即可。

5. 数据与隐私
   - 全部演示内容为自编示例；服务端只监听 127.0.0.1。
   - 不预置任何 AI provider、密钥或云端地址；问派蒙等本地 AI 功能需要你自行填写
     OpenAI 兼容接口地址、模型名与密钥（仅保存在内存，不写盘、不写日志）。
   - 本项目为个人非商业开源项目（MIT），与原神、米哈游及其关联公司无关。

6. 已知限制（详见 RELEASE-NOTES）
   - 这是预览版：P1/P2 页面（手机 M-10 起、电脑 D-09 起）已按批准的效果图实现；
   - 真实 OCR、真实打印机硬件、V3.1 起的完整版功能不在本预览版内；
   - APK 为侧载预览签名；真机行为以实际设备为准。

7. 代码签名（Windows）
   - q1-desktop.exe 使用自签名代码签名证书（CN=Q1 Preview Code Signing，发布者 Teyvat Sparkle）。
   - 自签名证书不在 Windows 受信任根中，资源管理器/SmartScreen 可能显示「未知发布者」：
     这是自签名预览版的正常提示。核对方法：右键 exe → 属性 → 数字签名，应看到上述签名者；
     或在 PowerShell 运行 Get-AuthenticodeSignature .\\q1-desktop.exe 查看 SignerCertificate。
   - 信任本机预览签名：双击 q1-preview-codesign.cer → 安装证书 → 本地计算机/当前用户 →
     放入「受信任的根证书颁发机构」。仅在你确认信任本项目发布者时这样做。
"""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sign_desktop_exe(exe: Path, cer: Path) -> bool:
    """用自签名预览证书给桌面端 exe 做 Authenticode 签名（pwsh 7 + sign_windows.ps1）。

    私钥只留在本机用户证书存储（Cert:\\CurrentUser\\My），脚本不导出私钥；只导出公钥 .cer。
    自签名证书不在受信任根中，`Get-AuthenticodeSignature` 的 Status 会是 UnknownError，
    但 SignerCertificate 必须存在且与证书指纹一致（脚本输出 SIGN_OK 即通过）。
    """
    script = ROOT / "tools" / "release" / "sign_windows.ps1"
    pwsh = shutil.which("pwsh.exe") or shutil.which("pwsh")
    if pwsh is None:
        print("sign: pwsh not found; cannot sign q1-desktop.exe", file=sys.stderr)
        return False
    try:
        proc = subprocess.run(
            [
                pwsh,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                "-Exe",
                str(exe),
                "-CerOut",
                str(cer),
            ],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"sign: failed to run sign_windows.ps1: {exc}", file=sys.stderr)
        return False
    out = (proc.stdout or "") + (proc.stderr or "")
    for line in out.splitlines():
        if line.startswith(("exe:", "cert:", "cer:", "sign:", "verify:", "SIGN_")):
            print("  " + line, flush=True)
    if proc.returncode != 0 or "SIGN_OK" not in out:
        print(f"sign: failed (exit={proc.returncode})", file=sys.stderr)
        return False
    return True


def copy_tree(src: Path, dst: Path, *, skip_pycache: bool = True) -> int:
    count = 0
    for path in sorted(src.rglob("*")):
        rel = path.relative_to(src)
        if skip_pycache and ("__pycache__" in rel.parts or path.suffix == ".pyc"):
            continue
        out = dst / rel
        if path.is_dir():
            out.mkdir(parents=True, exist_ok=True)
        else:
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, out)
            count += 1
    return count


def write_text(
    path: Path, text: str, *, encoding: str = "utf-8", newline: str = "\r\n"
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding=encoding, newline=newline) as fh:
        fh.write(text)


def build_zip(src_dir: Path, zip_path: Path) -> None:
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(
        zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as zf:
        for path in sorted(src_dir.rglob("*")):
            if path.is_file():
                arc = path.relative_to(src_dir.parent).as_posix()
                zf.write(path, arc)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="组装 v0.1 预览候选包（仅本地）")
    parser.add_argument(
        "--build-id", default=DEFAULT_BUILD_ID, help="构建号（如 20270101）"
    )
    parser.add_argument(
        "--apk", type=Path, default=None, help="Android release APK 路径"
    )
    parser.add_argument(
        "--desktop-exe", type=Path, default=None, help="桌面端 release exe 路径"
    )
    parser.add_argument(
        "--python-dir", type=Path, default=None, help="embeddable Python 目录"
    )
    parser.add_argument(
        "--demo-data",
        type=Path,
        default=None,
        help="演示数据目录（含 q1.db 与 files/）",
    )
    parser.add_argument(
        "--out", type=Path, default=None, help="输出目录（默认 <repo>/dist）"
    )
    parser.add_argument("--skip-zip", action="store_true", help="只组装目录，不压 zip")
    parser.add_argument(
        "--skip-sign", action="store_true", help="跳过桌面端 exe 的 Authenticode 签名"
    )
    args = parser.parse_args(argv)

    version = f"0.1.0-preview.{args.build_id}"
    apk = (
        args.apk or ROOT / "android" / "build" / f"q1-android-{version}-release.apk"
    ).resolve()
    exe = (args.desktop_exe or ROOT / "target" / "release" / "q1-desktop.exe").resolve()
    python_dir = (
        args.python_dir or ROOT / ".cache" / "preview-build" / "python"
    ).resolve()
    demo_data = (
        args.demo_data or ROOT / ".cache" / "demo-build" / "demo-data"
    ).resolve()
    out_dir = (args.out or ROOT / "dist").resolve()
    server_app = ROOT / "server" / "app"
    notes_src = ROOT / "docs" / "releases" / "RELEASE-NOTES-v0.1-preview.md"
    license_src = ROOT / "LICENSE"

    missing = [
        str(p)
        for p in (
            apk,
            exe,
            python_dir / "python.exe",
            demo_data / "q1.db",
            server_app / "main.py",
            notes_src,
            license_src,
        )
        if not p.exists()
    ]
    if missing:
        print("missing inputs:\n  " + "\n  ".join(missing), file=sys.stderr)
        return 2

    cer = ROOT / "tools" / "release" / "q1-preview-codesign.cer"
    if args.skip_sign:
        print("sign: skipped (--skip-sign)", flush=True)
    elif not sign_desktop_exe(exe, cer):
        return 3

    stage_name = f"paimon-adventure-notes-{version}-windows-x64"
    stage = out_dir / stage_name
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)

    shutil.copy2(exe, stage / "q1-desktop.exe")
    if cer.is_file():
        shutil.copy2(cer, stage / "q1-preview-codesign.cer")
    server_files = copy_tree(server_app, stage / "server" / "app")
    demo_files = copy_tree(demo_data, stage / "demo-data")
    python_files = copy_tree(python_dir, stage / "python")
    shutil.copy2(license_src, stage / "LICENSE")
    shutil.copy2(notes_src, stage / "RELEASE-NOTES-v0.1-preview.md")
    write_text(stage / "start-server.bat", START_SERVER_BAT, newline="\r\n")
    write_text(stage / "start-demo.bat", START_DEMO_BAT, newline="\r\n")
    write_text(stage / "使用说明.txt", USAGE_TXT, encoding="utf-8-sig", newline="\r\n")

    out_dir.mkdir(parents=True, exist_ok=True)
    apk_out = out_dir / f"paimon-adventure-notes-{version}-android-arm64.apk"
    shutil.copy2(apk, apk_out)

    zip_path = out_dir / f"{stage_name}.zip"
    if not args.skip_zip:
        print(f"zipping {stage_name} ...", flush=True)
        build_zip(stage, zip_path)

    # 校验和：顶层 zip（若有）与 apk，加 zip 内几个关键文件的 sha256。
    lines = [
        f"# 派蒙的冒险笔记 v0.1 预览版 {version} · SHA-256（本地构建产物；发布前请以最终发布记录为准）",
        f"# 生成日期：{args.build_id}",
        "",
        "## 发布候选文件（dist/）",
    ]
    if zip_path.exists():
        lines.append(f"{sha256_file(zip_path)}  {zip_path.name}")
    lines.append(f"{sha256_file(apk_out)}  {apk_out.name}")
    lines += ["", "## Windows 便携包内关键文件"]
    for rel in (
        "q1-desktop.exe",
        "q1-preview-codesign.cer",
        "demo-data/q1.db",
        "python/python.exe",
        "server/app/main.py",
    ):
        p = stage / rel
        if p.is_file():
            lines.append(f"{sha256_file(p)}  {rel}")
    sums_path = out_dir / f"SHA256SUMS-{version}.txt"
    write_text(sums_path, "\n".join(lines) + "\n", newline="\n")

    print(f"version: {version}")
    print(
        f"stage: {stage} (server files={server_files}, demo files={demo_files}, python files={python_files})"
    )
    if zip_path.exists():
        print(f"zip: {zip_path} ({zip_path.stat().st_size:,} bytes)")
    print(f"apk: {apk_out} ({apk_out.stat().st_size:,} bytes)")
    print(f"sums: {sums_path}")
    print("ok: true")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
