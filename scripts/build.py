#!/usr/bin/env python3
"""Build and validate the official OI Wiki knowledge_pack plugin for XCPC Workstation."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

PLUGIN_ID = "oi-wiki"
PLUGIN_NAME = "OI Wiki"
PLUGIN_DESC = "OI Wiki 中文算法竞赛离线百科（CC BY-SA 4.0 + SATA，纯声明式知识包，支持全文搜索与技能树联动）"
UPSTREAM_REPO = "https://github.com/OI-wiki/OI-wiki"
HOMEPAGE = "https://github.com/lihaoze123/xcpc-plugin-oi-wiki"

# Keep 4 MiB headroom under Core's 64 MiB single-pack limit.
PACK_SOFT_LIMIT_BYTES = 60 * 1024 * 1024

SKIP_EXTENSIONS = {
    ".ai", ".aux", ".bak", ".docx", ".drawio", ".excalidraw", ".fla", ".ggb",
    ".log", ".mov", ".mp4", ".pdf", ".pptx", ".psd", ".sketch", ".tex", ".xcf",
    ".zip", ".tar", ".gz", ".xz", ".zst", ".7z",
}
SKIP_NAMES = {".DS_Store", "Thumbs.db", ".git", "node_modules"}
RASTER_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".apng", ".webp", ".bmp"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def default_calver() -> str:
    now = dt.datetime.now(dt.timezone.utc)
    return f"{now.year}.{now.month}.{now.day}"


def ensure_upstream(upstream_arg: str | None, work_dir: Path) -> Path:
    if upstream_arg:
        p = Path(upstream_arg).resolve()
        if not (p / "docs").is_dir():
            raise SystemExit(f"Upstream directory missing docs/: {p}")
        return p
    target = work_dir / "upstream"
    if target.exists():
        shutil.rmtree(target)
    subprocess.run(
        ["git", "clone", "--depth", "1", UPSTREAM_REPO + ".git", str(target)],
        check=True,
    )
    return target


def copy_clean_tree(src_root: Path, dst_root: Path) -> int:
    total = 0
    for dirpath, dirnames, filenames in os.walk(src_root, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in SKIP_NAMES and not (Path(dirpath) / d).is_symlink()
        )
        rel_dir = Path(dirpath).relative_to(src_root)
        out_dir = dst_root / rel_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        for fn in sorted(filenames):
            if fn in SKIP_NAMES:
                continue
            src = Path(dirpath) / fn
            if src.is_symlink() or not src.is_file():
                continue
            if src.suffix.lower() in SKIP_EXTENSIONS:
                continue
            dst = out_dir / fn
            shutil.copy2(src, dst)
            total += dst.stat().st_size
    return total


def spill_media_if_needed(
    pack_dir: Path,
    version: str,
    out_dir: Path,
) -> tuple[str | None, str | None, int]:
    """If pack_dir exceeds PACK_SOFT_LIMIT_BYTES, move largest raster images into companion media archive."""
    all_files: list[tuple[int, Path]] = []
    total = 0
    for p in pack_dir.rglob("*"):
        if p.is_file():
            sz = p.stat().st_size
            total += sz
            all_files.append((sz, p))

    if total <= PACK_SOFT_LIMIT_BYTES:
        return None, None, total

    rasters = [
        (sz, p) for sz, p in all_files
        if p.suffix.lower() in RASTER_EXTENSIONS
    ]
    rasters.sort(key=lambda x: x[0], reverse=True)

    spilled: list[Path] = []
    for sz, p in rasters:
        if total <= PACK_SOFT_LIMIT_BYTES:
            break
        spilled.append(p)
        total -= sz

    if not spilled:
        raise SystemExit(
            f"pack/ size ({total} bytes) still exceeds soft limit ({PACK_SOFT_LIMIT_BYTES} bytes) with no raster images left to spill"
        )

    media_name = f"{PLUGIN_ID}-media.kpack.tar.zst"
    media_path = out_dir / media_name
    media_files: dict[str, str] = {}

    # Stage media tree and compress with zstd
    stage_media = out_dir / "_media_stage"
    if stage_media.exists():
        shutil.rmtree(stage_media)
    stage_media.mkdir(parents=True)

    for p in sorted(spilled):
        rel = p.relative_to(pack_dir).as_posix()
        media_files[rel] = sha256_file(p)
        dst = stage_media / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), str(dst))

    lines = [
        f'pack_id = "{PLUGIN_ID}"',
        f'version = "{version}"',
        "",
        "[files]",
    ]
    for rel, digest in sorted(media_files.items()):
        lines.append(f'"{rel}" = "{digest}"')
    (stage_media / "media.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")

    tar_path = out_dir / f"{PLUGIN_ID}-media.kpack.tar"
    with tarfile.open(tar_path, "w") as tf:
        for p in sorted(stage_media.rglob("*")):
            if p.is_file():
                tf.add(p, arcname=p.relative_to(stage_media).as_posix())
    subprocess.run(["zstd", "-q", "-f", "-19", str(tar_path), "-o", str(media_path)], check=True)
    tar_path.unlink(missing_ok=True)
    shutil.rmtree(stage_media)

    return media_name, sha256_file(media_path), total


def main() -> None:
    parser = argparse.ArgumentParser(description="Build OI Wiki knowledge_pack plugin")
    parser.add_argument("--upstream", help="Path to existing OI-wiki checkout")
    parser.add_argument("--version", default=default_calver(), help="SemVer/CalVer version (default: YYYY.M.D)")
    parser.add_argument("--out", default="dist", help="Output directory")
    parser.add_argument("--xcpc-bin", default=os.environ.get("XCPC_BIN", "xcpc"), help="Path to xcpc CLI binary")
    parser.add_argument("--skip-xcpc", action="store_true", help="Skip xcpc plugin check/pack")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    out_dir = (repo_root / args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    upstream = ensure_upstream(args.upstream, out_dir)
    stage_dir = out_dir / "stage"
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    pack_dir = stage_dir / "pack"
    docs_dst = pack_dir / "docs"
    docs_dst.mkdir(parents=True)

    print(f"[build] copying OI-wiki docs from {upstream} ...")
    copied_bytes = copy_clean_tree(upstream / "docs", docs_dst)
    print(f"[build] copied {copied_bytes / 1024 / 1024:.2f} MiB of clean docs/assets")

    mkdocs_src = upstream / "mkdocs.yml"
    if mkdocs_src.is_file():
        shutil.copy2(mkdocs_src, pack_dir / "mkdocs.yml")

    license_src = upstream / "LICENSE"
    if license_src.is_file():
        shutil.copy2(license_src, pack_dir / "LICENSE")
    else:
        shutil.copy2(repo_root / "LICENSE", pack_dir / "LICENSE")
    shutil.copy2(repo_root / "LICENSE", stage_dir / "LICENSE")

    media_name, media_sha, final_bytes = spill_media_if_needed(pack_dir, args.version, out_dir)
    print(f"[build] final pack/ size: {final_bytes / 1024 / 1024:.2f} MiB (companion media: {media_name or 'none'})")

    pack_toml_lines = [
        f'pack_id = "{PLUGIN_ID}"',
        f'name = "{PLUGIN_NAME}"',
        f'version = "{args.version}"',
        f'description = "{PLUGIN_DESC}"',
        f'upstream_repo = "{UPSTREAM_REPO}"',
        'license = "CC-BY-SA-4.0"',
        'layout_flavor = "mkdocs"',
        'docs_dir = "docs"',
        'snippets_base_paths = ["docs"]',
        "sata_notice = true",
    ]
    if media_name and media_sha:
        pack_toml_lines.append(f'companion_media_pack = "{media_name}"')
        pack_toml_lines.append(f'companion_media_sha256 = "{media_sha}"')
    pack_toml_lines.extend([
        "",
        "[attribution]",
        f'title = "{PLUGIN_NAME}"',
        'author = "OI Wiki Contributors"',
        f'source = "{UPSTREAM_REPO}"',
        'license_url = "https://creativecommons.org/licenses/by-sa/4.0/"',
        "",
    ])
    (pack_dir / "pack.toml").write_text("\n".join(pack_toml_lines), encoding="utf-8")

    manifest_toml = f'''id = "{PLUGIN_ID}"
name = "{PLUGIN_NAME}"
version = "{args.version}"
description = "{PLUGIN_DESC}"
author = "XCPC Workstation"
homepage = "{HOMEPAGE}"
capabilities = ["knowledge_pack"]

[[knowledge_packs]]
id = "{PLUGIN_ID}"
name = "{PLUGIN_NAME}"
path = "pack"
license = "CC-BY-SA-4.0"
upstream_repo = "{UPSTREAM_REPO}"
'''
    (stage_dir / "manifest.toml").write_text(manifest_toml, encoding="utf-8")

    if args.skip_xcpc:
        return

    print(f"[check] {args.xcpc_bin} plugin check {stage_dir}")
    check_out = subprocess.check_output(
        [args.xcpc_bin, "plugin", "check", str(stage_dir), "--json"],
        text=True,
    )
    check_data = json.loads(check_out)
    if not check_data.get("ok"):
        raise SystemExit(f"xcpc plugin check failed:\n{check_out}")

    zip_path = out_dir / f"{PLUGIN_ID}-{args.version}.zip"
    print(f"[pack]  {zip_path}")
    pack_out = subprocess.check_output(
        [args.xcpc_bin, "plugin", "pack", str(stage_dir), "-o", str(zip_path), "--json"],
        text=True,
    )
    pack_data = json.loads(pack_out)
    zip_sha = sha256_file(zip_path)
    zip_mb = zip_path.stat().st_size / 1024 / 1024
    print(f"[done]  {zip_path.name} ({zip_mb:.2f} MiB) sha256={zip_sha}")
    print(json.dumps({
        "id": PLUGIN_ID,
        "version": args.version,
        "zip": str(zip_path),
        "sha256": zip_sha,
        "companion_media_pack": media_name,
        "companion_media_sha256": media_sha,
        "pack_report": pack_data,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
