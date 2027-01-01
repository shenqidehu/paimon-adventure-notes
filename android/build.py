#!/usr/bin/env python3
"""S3 Android 构建脚本：Rust + egui/eframe（NativeActivity），无 Java / Gradle / DEX。

流程（全部本机工具，无 JDK）：
  1. ``cargo ndk``（cargo-ndk + NDK r28c clang）编译 ``q1-android`` cdylib → jniLibs/<abi>/libq1_android.so
  2. ``aapt2 link`` 编译 AndroidManifest → 未签名 APK（无 classes.dex，hasCode=false）
  3. Python zipfile 以 STORED 方式写入 lib/<abi>/libq1_android.so
  4. ``zipalign -f -P 16 4``（16KB 页对齐）
  5. 纯 Rust ``apksigner 1.0.2`` 签名（PKCS#12 keystore；v2/v3）并 verify

用法（仓库根或任意目录）：
  python android/build.py
  python android/build.py --release --abi arm64-v8a
  python android/build.py --skip-build
  python android/build.py --version 0.1.0-preview --version-code 2

说明：
- ``--skip-build`` 复用 ``android/build/jniLibs/<abi>/libq1_android.so``；脚本在
  ``jniLibs/native-profile.json`` 记录每个 ABI 的 .so 是 debug 还是 release 编出来的，
  请求的 profile 与记录不一致时直接报错（避免把 debug 的 .so 当 release 打包）。
- 签名后脚本内建三项自检：APK 条目白名单（无 classes.dex，只允许 AndroidManifest.xml /
  resources.arsc / META-INF/* / lib/<abi>/libq1_android.so）、``zipalign -c -P 16 4``、
  ``apksigner verify --verbose --print-certs``；最后打印 APK 的 SHA-256。
- 默认对 Rust 编译加 ``--remap-path-prefix``：把 ``~/.cargo/registry/src`` 与仓库根从 .so 的
  字符串里改写成 ``cargo-registry`` / ``q1-workspace``，避免构建产物泄露本机用户名/目录
  （设置 ``Q1_ANDROID_NO_REMAP=1`` 可关闭）。

环境变量（可选）：
  ANDROID_HOME / ANDROID_SDK_ROOT   Android SDK 根目录（默认 %LOCALAPPDATA%\\Android\\Sdk）
  Q1_ANDROID_KEYSTORE               已有 PKCS#12 keystore 路径（默认 android/keystore/q1-preview.p12，不存在则本地生成）
  Q1_ANDROID_KEYSTORE_PASS          该 keystore 的密码（首次自动生成时写入本地 android/keystore/keystore-pass.txt）
  Q1_ANDROID_KEY_ALIAS              key alias（默认 q1-preview）
  Q1_ANDROID_NO_REMAP=1             关闭 .so 路径重映射（默认开启：把本机用户目录/仓库根改写成中性前缀）

注意：
- 预览签名材料（android/keystore/）仅本地、已 gitignore，绝不入库；发布说明需注明“非正式签名/侧载”。
- 本轮已知工具限制（2026-12-31 探针）：apksigner 1.0.2 的 ``--key/--cert`` PEM 模式对 OpenSSL 3.5 生成的
  PKCS#8/PKCS#1/EC 私钥均报 “Not an RSA, EC, or DSA private key”；因此这里使用 ``--ks`` PKCS#12 keystore。
- 本脚本只在 Windows（Git Bash 或 PowerShell 均可运行 python）上验证；路径交给原生 exe 时一律用 Windows 形式。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ANDROID_DIR = ROOT / "android"
BUILD_DIR = ANDROID_DIR / "build"
JNI_DIR = BUILD_DIR / "jniLibs"
KEY_DIR = ANDROID_DIR / "keystore"
MANIFEST = ANDROID_DIR / "AndroidManifest.xml"
# 启动图标资源（mipmap-*/ic_launcher.png；主图标 cel-shading-curious，见 assets/icons/README.md）。
# 有 res/ 时先 `aapt2 compile --dir res` 再在 `aapt2 link` 时带入编译产物（zip）。
RES_DIR = ANDROID_DIR / "res"

DEFAULT_VERSION = "0.1.0-dev"
MIN_SDK = 26
PREFERRED_NDK = "28.2.13676358"
PREFERRED_BUILD_TOOLS = "36.1.0"
PREFERRED_PLATFORM = "36"
LIB_NAME = "q1_android"
LIB_FILE = f"lib{LIB_NAME}.so"
DEFAULT_KEY_ALIAS = "q1-preview"
DEFAULT_KEYSTORE_NAME = "q1-preview.p12"
PASS_FILE_NAME = "keystore-pass.txt"
PROFILE_RECORD_NAME = "native-profile.json"
SUPPORTED_ABIS = ("arm64-v8a", "x86_64", "armeabi-v7a")


def _print_cmd(cmd: list[str]) -> None:
    shown = [re.sub(r"^pass:.+$", "pass:***", part) for part in cmd]
    print("+ " + " ".join(shown), flush=True)


def run(cmd: list, *, env: dict[str, str] | None = None, cwd: Path | None = None) -> None:
    argv = [str(c) for c in cmd]
    _print_cmd(argv)
    result = subprocess.run(argv, env=env, cwd=str(cwd) if cwd else None)
    if result.returncode != 0:
        raise SystemExit(f"command failed (exit {result.returncode}): {' '.join(argv[:2])}")


def _version_key(name: str) -> tuple:
    parts = re.findall(r"\d+", name)
    return tuple(int(p) for p in parts) if parts else (0,)


def find_sdk(explicit: str | None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    for env_name in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        value = os.environ.get(env_name)
        if value:
            candidates.append(Path(value))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "Android" / "Sdk")
    candidates.append(Path.home() / "AppData" / "Local" / "Android" / "Sdk")
    for path in candidates:
        if (path / "platforms").is_dir() and (path / "build-tools").is_dir() and (path / "ndk").is_dir():
            return path.resolve()
    raise SystemExit("Android SDK not found; set ANDROID_HOME or pass --sdk")


def find_ndk(sdk: Path) -> Path:
    ndk_root = sdk / "ndk"
    preferred = ndk_root / PREFERRED_NDK
    if preferred.is_dir():
        return preferred
    dirs = sorted((p for p in ndk_root.iterdir() if p.is_dir()), key=lambda p: _version_key(p.name))
    if not dirs:
        raise SystemExit(f"no NDK found under {ndk_root}")
    return dirs[-1]


def find_build_tools(sdk: Path) -> Path:
    bt_root = sdk / "build-tools"
    preferred = bt_root / PREFERRED_BUILD_TOOLS
    if preferred.is_dir():
        return preferred
    dirs = sorted((p for p in bt_root.iterdir() if p.is_dir()), key=lambda p: _version_key(p.name))
    if not dirs:
        raise SystemExit(f"no build-tools found under {bt_root}")
    return dirs[-1]


def find_platform_jar(sdk: Path) -> Path:
    p_root = sdk / "platforms"
    candidates = [
        p
        for p in p_root.iterdir()
        if p.is_dir()
        and p.name.startswith("android-")
        and "-ext" not in p.name
        and "canary" not in p.name.lower()
        and (p / "android.jar").is_file()
    ]
    if not candidates:
        raise SystemExit(f"no Android platform with android.jar found under {p_root}")
    preferred = p_root / f"android-{PREFERRED_PLATFORM}"
    chosen = preferred if preferred in candidates else sorted(candidates, key=lambda p: _version_key(p.name))[-1]
    return chosen / "android.jar"


def find_executable(name: str, *extra: Path) -> Path:
    found = shutil.which(name)
    if found:
        return Path(found)
    for path in extra:
        if path.is_file():
            return path
    raise SystemExit(f"required tool not found on PATH: {name}")


def cargo_env(sdk: Path, ndk: Path) -> dict[str, str]:
    env = os.environ.copy()
    # cargo-ndk 在 ~/.cargo/bin；host 构建脚本（prost/build.rs 等）需要 MinGW 的 gcc/as/dlltool，
    # winlibs 装在 ~/.local/mingw64。两者都前置到 PATH，脚本不依赖调用者先 export PATH。
    extra_bins = [Path.home() / ".cargo" / "bin", Path.home() / ".local" / "mingw64" / "bin"]
    prefix = [str(p) for p in extra_bins if p.is_dir()]
    if prefix:
        env["PATH"] = os.pathsep.join(prefix) + os.pathsep + env.get("PATH", "")
    # cargo-ndk 是 Windows 程序：必须给 Windows 路径（不要 MSYS 的 /c/... 形式）。
    env["ANDROID_HOME"] = str(sdk)
    env["ANDROID_SDK_ROOT"] = str(sdk)
    env["ANDROID_NDK_HOME"] = str(ndk)
    env["ANDROID_NDK_ROOT"] = str(ndk)
    # 路径重映射（发布物隐私）：依赖 crate 的 panic 位置 / file!() 字符串与本工程 target 下
    # build script 生成文件的路径会原样进入 .so 的 .rodata（如 C:\Users\<本机用户>\.cargo\registry\...、
    # <仓库根>\target\...）。用 rustc 的 --remap-path-prefix 把它们改写成中性前缀。
    # 注意：本机依赖缓存位于 ~/.cargo/registry/src；Q1_ANDROID_NO_REMAP=1 可关闭（保留原始路径便于调试）。
    if os.environ.get("Q1_ANDROID_NO_REMAP") != "1":
        cargo_registry_src = Path.home() / ".cargo" / "registry" / "src"
        remap = [
            f"--remap-path-prefix={cargo_registry_src}=cargo-registry",
            f"--remap-path-prefix={ROOT}=q1-workspace",
        ]
        existing = env.get("RUSTFLAGS", "").strip()
        env["RUSTFLAGS"] = (existing + " " + " ".join(remap)).strip()
    return env


def build_rust(abis: list[str], release: bool, sdk: Path, ndk: Path) -> None:
    cargo = find_executable("cargo", Path.home() / ".cargo" / "bin" / "cargo.exe")
    env = cargo_env(sdk, ndk)
    for abi in abis:
        cmd = [
            cargo,
            "ndk",
            "-t",
            abi,
            "--platform",
            str(MIN_SDK),
            "-o",
            str(JNI_DIR),
            "build",
            "--lib",
            "-p",
            "q1-android",
        ]
        if release:
            cmd.append("--release")
        run(cmd, env=env, cwd=ROOT)
        record_native_profile(abi, release)


def _read_profile_record() -> dict:
    path = JNI_DIR / PROFILE_RECORD_NAME
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    abis = data.get("abis") if isinstance(data, dict) else None
    return abis if isinstance(abis, dict) else {}


def record_native_profile(abi: str, release: bool) -> None:
    """记录每个 ABI 的 .so 由哪个 profile 编出（只给 --skip-build 防呆用，不进 APK）。"""
    so = JNI_DIR / abi / LIB_FILE
    record = _read_profile_record()
    record[abi] = {
        "profile": "release" if release else "debug",
        "bytes": so.stat().st_size,
    }
    (JNI_DIR / PROFILE_RECORD_NAME).write_text(
        json.dumps({"abis": record}, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def check_reusable_native(abis: list[str], profile: str) -> None:
    """--skip-build：确认已有 .so 存在，且记录的构建 profile 与本次请求一致。"""
    recorded = _read_profile_record()
    for abi in abis:
        so = JNI_DIR / abi / LIB_FILE
        if not so.is_file():
            raise SystemExit(
                f"--skip-build: missing native library {so} (run without --skip-build first)"
            )
        entry = recorded.get(abi)
        got = entry.get("profile") if isinstance(entry, dict) else None
        if got is None:
            print(
                f"warning: --skip-build: no profile record for {abi}; reusing {so} as-is",
                file=sys.stderr,
                flush=True,
            )
        elif got != profile:
            flag = "--release" if profile == "release" else "(no --release)"
            raise SystemExit(
                f"--skip-build: {so} was built as '{got}', but this invocation targets '{profile}'; "
                f"rerun without --skip-build {flag} to rebuild it"
            )
        else:
            print(f"reusing {so} ({so.stat().st_size:,} bytes, profile={got})", flush=True)


def verify_apk_contents(apk: Path, abis: list[str]) -> list[str]:
    """APK 内容白名单自检：纯原生 APK 只应有 manifest/resources/签名文件/各 ABI 的 .so，无 DEX。"""
    allowed_exact = {"AndroidManifest.xml", "resources.arsc"}
    allowed_libs = {f"lib/{abi}/{LIB_FILE}" for abi in abis}
    with zipfile.ZipFile(apk) as zf:
        names = zf.namelist()
        dex = [n for n in names if n.endswith(".dex")]
        if dex:
            raise SystemExit(f"APK must not contain DEX: {dex}")
        for name in names:
            if (
                name in allowed_exact
                or name in allowed_libs
                or name.startswith("META-INF/")
                or name.startswith("res/")  # 应用图标等编译后的资源（PNG / XML）
            ):
                continue
            raise SystemExit(f"unexpected APK entry: {name}")
        for required in sorted(allowed_exact | allowed_libs):
            if required not in names:
                raise SystemExit(f"missing APK entry: {required}")
    return names


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _openssl() -> Path:
    found = shutil.which("openssl")
    if found:
        return Path(found)
    for candidate in (
        Path(r"C:\Program Files\Git\usr\bin\openssl.exe"),
        Path(r"C:\Program Files\Git\mingw64\bin\openssl.exe"),
    ):
        if candidate.is_file():
            return candidate
    raise SystemExit(
        "openssl not found (only needed once to create the local preview keystore); "
        "set Q1_ANDROID_KEYSTORE to an existing PKCS#12 keystore instead"
    )


def ensure_keystore(args: argparse.Namespace) -> tuple[Path, str, str]:
    env_p12 = os.environ.get("Q1_ANDROID_KEYSTORE")
    env_pass = os.environ.get("Q1_ANDROID_KEYSTORE_PASS")
    alias = args.key_alias or os.environ.get("Q1_ANDROID_KEY_ALIAS") or DEFAULT_KEY_ALIAS
    if args.keystore:
        p12 = Path(args.keystore).resolve()
    elif env_p12:
        p12 = Path(env_p12).resolve()
    else:
        p12 = KEY_DIR / DEFAULT_KEYSTORE_NAME

    if p12.is_file():
        if env_pass:
            return p12, env_pass, alias
        if args.ks_pass:
            return p12, args.ks_pass, alias
        pass_file = p12.with_name(PASS_FILE_NAME)
        if pass_file.is_file():
            return p12, pass_file.read_text(encoding="utf-8").strip(), alias
        raise SystemExit(
            "keystore password missing: set Q1_ANDROID_KEYSTORE_PASS "
            "(or place keystore-pass.txt next to the .p12, or pass --ks-pass)"
        )

    # 第一次：本地生成自签名预览 key + PKCS#12 keystore（android/keystore/ 已 gitignore）。
    KEY_DIR.mkdir(parents=True, exist_ok=True)
    p12 = KEY_DIR / DEFAULT_KEYSTORE_NAME
    key = KEY_DIR / "q1-preview.key"
    cert = KEY_DIR / "q1-preview.crt"
    pass_file = KEY_DIR / PASS_FILE_NAME
    password = env_pass or args.ks_pass or secrets.token_urlsafe(24)
    openssl = _openssl()
    print("== creating local preview keystore (android/keystore/, gitignored) ==", flush=True)
    run(
        [
            openssl,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            key,
            "-out",
            cert,
            "-days",
            "3650",
            "-subj",
            f"/CN=Q1 Preview ({alias})/O=Q1/C=CN",
            "-addext",
            "keyUsage=digitalSignature",
            "-addext",
            "extendedKeyUsage=codeSigning",
        ]
    )
    if not env_pass and not args.ks_pass:
        pass_file.write_text(password, encoding="utf-8")
        passout = f"file:{pass_file}"
    else:
        passout = f"pass:{password}"
    run(
        [
            openssl,
            "pkcs12",
            "-export",
            "-inkey",
            key,
            "-in",
            cert,
            "-name",
            alias,
            "-out",
            p12,
            "-passout",
            passout,
        ]
    )
    print(f"keystore: {p12}", flush=True)
    return p12, password, alias


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build the Rust-native Android APK without Java/Gradle/Kotlin."
    )
    parser.add_argument(
        "--release", action="store_true", help="build Rust with --release (slower; much smaller lib)"
    )
    parser.add_argument(
        "--abi",
        action="append",
        dest="abis",
        choices=list(SUPPORTED_ABIS),
        help="Android ABI (repeatable; default arm64-v8a)",
    )
    parser.add_argument(
        "--skip-build",
        action="store_true",
        help="reuse existing android/build/jniLibs/<abi>/libq1_android.so",
    )
    parser.add_argument(
        "--version", default=DEFAULT_VERSION, help=f"versionName override (default {DEFAULT_VERSION})"
    )
    parser.add_argument(
        "--version-code", type=int, default=1, help="versionCode override (default 1)"
    )
    parser.add_argument("--sdk", default=None, help="Android SDK root (default ANDROID_HOME)")
    parser.add_argument(
        "--keystore", default=None, help="PKCS#12 keystore path (default Q1_ANDROID_KEYSTORE or android/keystore/q1-preview.p12)"
    )
    parser.add_argument(
        "--ks-pass", default=None, help="keystore password (prefer the env var; avoid shell history)"
    )
    parser.add_argument("--key-alias", default=None, help=f"key alias (default {DEFAULT_KEY_ALIAS})")
    args = parser.parse_args()

    abis = args.abis or ["arm64-v8a"]
    profile = "release" if args.release else "debug"
    sdk = find_sdk(args.sdk)
    ndk = find_ndk(sdk)
    bt = find_build_tools(sdk)
    jar = find_platform_jar(sdk)
    aapt2 = bt / ("aapt2.exe" if os.name == "nt" else "aapt2")
    if not aapt2.is_file():
        raise SystemExit(f"aapt2 missing: {aapt2}")
    print(f"SDK: {sdk}\nNDK: {ndk.name}\nbuild-tools: {bt.name}\nplatform jar: {jar}", flush=True)

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    if args.skip_build:
        check_reusable_native(abis, profile)
    else:
        build_rust(abis, args.release, sdk, ndk)

    for abi in abis:
        so = JNI_DIR / abi / LIB_FILE
        if not so.is_file():
            raise SystemExit(f"missing native library: {so} (run without --skip-build?)")

    # 中间文件按 profile 命名：debug 与 release 的中间产物互不覆盖。
    unsigned = BUILD_DIR / f"unsigned-{profile}.apk"
    aligned = BUILD_DIR / f"aligned-{profile}.apk"
    final = BUILD_DIR / f"q1-android-{args.version}-{profile}.apk"
    if unsigned.exists():
        unsigned.unlink()

    compiled_res: Path | None = None
    if RES_DIR.is_dir():
        compiled_res = BUILD_DIR / f"res-{profile}.zip"
        if compiled_res.exists():
            compiled_res.unlink()
        run([aapt2, "compile", "--dir", str(RES_DIR), "-o", str(compiled_res)])
        print(f"compiled res: {RES_DIR} -> {compiled_res.name}", flush=True)

    link_args = [
        aapt2,
        "link",
        "-o",
        str(unsigned),
        "-I",
        str(jar),
        "--manifest",
        str(MANIFEST),
        "--version-name",
        args.version,
        "--version-code",
        str(args.version_code),
        # manifest 里已有 versionName/versionCode，必须加 --replace-version 才会被上面的参数覆盖。
        "--replace-version",
    ]
    if compiled_res is not None:
        link_args.append(str(compiled_res))
    run(
        link_args
    )
    with zipfile.ZipFile(unsigned, "a", compression=zipfile.ZIP_STORED) as zf:
        for abi in abis:
            so = JNI_DIR / abi / LIB_FILE
            zf.write(so, f"lib/{abi}/{LIB_FILE}")
            print(f"packed lib/{abi}/{LIB_FILE} ({so.stat().st_size:,} bytes)", flush=True)

    p12, password, alias = ensure_keystore(args)

    zipalign = bt / ("zipalign.exe" if os.name == "nt" else "zipalign")
    run([zipalign, "-f", "-P", "16", "4", str(unsigned), str(aligned)])

    apksigner = find_executable(
        "apksigner", Path.home() / ".cargo" / "bin" / "apksigner.exe"
    )
    run(
        [
            apksigner,
            "sign",
            "--ks",
            str(p12),
            "--ks-pass",
            f"pass:{password}",
            "--ks-key-alias",
            alias,
            "--out",
            str(final),
            str(aligned),
        ]
    )
    run([apksigner, "verify", "--verbose", "--print-certs", str(final)])
    names = verify_apk_contents(final, abis)
    print(f"APK contents OK: {len(names)} entries, no classes.dex ({final.name})", flush=True)
    run([zipalign, "-c", "-P", "16", "4", str(final)])
    print("zipalign check (-c -P 16 4): OK", flush=True)
    print(f"\nAPK: {final} ({final.stat().st_size:,} bytes)", flush=True)
    print(f"SHA-256: {sha256_file(final)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
