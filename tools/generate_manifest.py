#!/usr/bin/env python3
import hashlib
import json
import re
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path
from zipfile import BadZipFile, ZipFile


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_DIR = ROOT / "public"
FIRMWARE_DIR = PUBLIC_DIR / "firmware"
OUTPUT_PATH = PUBLIC_DIR / "manifest.json"

MCUBOOT_MAGIC = 0x96F3B83D


def main() -> int:
    FIRMWARE_DIR.mkdir(parents=True, exist_ok=True)

    packages = []
    errors = []
    for package_path in sorted(FIRMWARE_DIR.glob("*.zip")):
        try:
            packages.append(read_package(package_path))
        except Exception as exc:
            errors.append({
                "file": package_path.name,
                "error": str(exc),
            })

    manifest = {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "devices": group_by_device(packages),
    }
    if errors:
        manifest["errors"] = errors

    OUTPUT_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(f"Wrote {OUTPUT_PATH} with {len(packages)} package(s)")
    if errors:
        print(f"Skipped {len(errors)} invalid package(s)", file=sys.stderr)
        return 1
    return 0


def read_package(package_path: Path) -> dict:
    package_bytes = package_path.read_bytes()
    package_sha256 = hashlib.sha256(package_bytes).hexdigest()

    try:
        with ZipFile(package_path) as archive:
            package_manifest = json.loads(archive.read("manifest.json"))
            manifest_file = select_manifest_file(package_manifest)
            image_name = manifest_file["file"]
            image_data = archive.read(image_name)
    except KeyError as exc:
        raise ValueError(f"missing entry: {exc}") from exc
    except BadZipFile as exc:
        raise ValueError("invalid zip package") from exc

    board_name = normalize_board_name(package_manifest, manifest_file)
    bootloader = bootloader_from_manifest_file(manifest_file)
    image_version = mcuboot_version(image_data) if bootloader == "MCUBOOT+XIP" else version_from_manifest(manifest_file)

    return {
        "board_name": board_name,
        "bootloader": bootloader,
        "version": image_version,
        "channel": channel_from_filename(package_path.name),
        "package": {
            "file": package_path.name,
            "url": f"firmware/{package_path.name}",
            "size": len(package_bytes),
            "sha256": package_sha256,
        },
        "image": {
            "file": image_name,
            "size": len(image_data),
            "manifest_size": manifest_file.get("size"),
            "target_slot": target_slot(manifest_file),
        },
    }


def select_manifest_file(package_manifest: dict) -> dict:
    files = package_manifest.get("files")
    if not isinstance(files, list) or not files:
        raise ValueError("manifest.json has no files")
    return files[0]


def normalize_board_name(package_manifest: dict, manifest_file: dict) -> str:
    board = manifest_file.get("board")
    if not board:
        raise ValueError("manifest file has no board")
    if package_manifest.get("format-version") == 0:
        return board.split("_")[0]
    return board


def bootloader_from_manifest_file(manifest_file: dict) -> str:
    if manifest_file.get("image_index") is not None:
        return "MCUBOOT+XIP"
    if manifest_file.get("slot") is not None:
        return "MCUBOOT"
    raise ValueError("cannot determine bootloader variant")


def target_slot(manifest_file: dict) -> int | None:
    slot = manifest_file.get("slot")
    if slot is not None:
        return int(slot)
    image_index = manifest_file.get("image_index")
    if image_index is not None:
        return int(image_index)
    return None


def version_from_manifest(manifest_file: dict) -> str:
    version = manifest_file.get("version")
    if not version:
        raise ValueError("manifest file has no version")
    return str(version)


def mcuboot_version(image_data: bytes) -> str:
    if len(image_data) < 32:
        raise ValueError("firmware image is too small")
    magic = struct.unpack_from("<I", image_data, 0)[0]
    if magic != MCUBOOT_MAGIC:
        raise ValueError("firmware image has invalid MCUboot magic")

    major = image_data[20]
    minor = image_data[21]
    revision = struct.unpack_from("<H", image_data, 22)[0]
    build = struct.unpack_from("<I", image_data, 24)[0]
    return f"{major}.{minor}.{revision}.{build}"


def channel_from_filename(filename: str) -> str:
    lower = filename.lower()
    if re.search(r"(^|[-_.])beta($|[-_.])", lower):
        return "beta"
    if re.search(r"(^|[-_.])alpha($|[-_.])", lower):
        return "alpha"
    return "stable"


def group_by_device(packages: list[dict]) -> list[dict]:
    grouped = {}
    for package in packages:
        key = (package["board_name"], package["bootloader"])
        device = grouped.setdefault(key, {
            "board_name": package["board_name"],
            "bootloader": package["bootloader"],
            "firmwares": [],
        })
        firmware = {
            "version": package["version"],
            "channel": package["channel"],
            "package": package["package"],
            "image": package["image"],
        }
        device["firmwares"].append(firmware)

    devices = list(grouped.values())
    for device in devices:
        device["firmwares"].sort(key=lambda item: version_key(item["version"]), reverse=True)
    devices.sort(key=lambda item: (item["board_name"], item["bootloader"]))
    return devices


def version_key(version: str) -> tuple[int, ...]:
    parts = []
    for part in re.split(r"[.+-]", version):
        try:
            parts.append(int(part))
        except ValueError:
            parts.append(0)
    return tuple(parts)


if __name__ == "__main__":
    raise SystemExit(main())

