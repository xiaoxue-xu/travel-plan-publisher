#!/usr/bin/env python3
"""Materialize traceable image candidates into verified local publish assets.

The remote URL remains provenance only.  Downstream publishers must consume the
local ``asset_ref`` and upload the bytes through the destination platform's
native file/attachment API.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import re
import socket
import struct
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ALLOWED_RIGHTS_STATUSES = {
    "user_owned",
    "licensed",
    "provider_permitted",
    "user_directed_private_use",
}
PUBLISH_SCOPES = {"notion", "feishu", "markdown"}
MIME_EXTENSIONS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}


class ImageAssetError(ValueError):
    """Raised when an image cannot become a safe, verifiable publish asset."""


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _u24le(value: bytes) -> int:
    return value[0] | (value[1] << 8) | (value[2] << 16)


def _jpeg_dimensions(data: bytes) -> tuple[int, int]:
    position = 2
    while position + 4 <= len(data):
        if data[position] != 0xFF:
            position += 1
            continue
        while position < len(data) and data[position] == 0xFF:
            position += 1
        if position >= len(data):
            break
        marker = data[position]
        position += 1
        if marker in {0x01, *range(0xD0, 0xD9)}:
            continue
        if position + 2 > len(data):
            break
        segment_length = int.from_bytes(data[position : position + 2], "big")
        if segment_length < 2 or position + segment_length > len(data):
            break
        if marker in {
            0xC0,
            0xC1,
            0xC2,
            0xC3,
            0xC5,
            0xC6,
            0xC7,
            0xC9,
            0xCA,
            0xCB,
            0xCD,
            0xCE,
            0xCF,
        }:
            if segment_length < 7:
                break
            height = int.from_bytes(data[position + 3 : position + 5], "big")
            width = int.from_bytes(data[position + 5 : position + 7], "big")
            return width, height
        position += segment_length
    raise ImageAssetError("JPEG 缺少可解析的尺寸标记")


def _webp_dimensions(data: bytes) -> tuple[int, int]:
    position = 12
    while position + 8 <= len(data):
        chunk_type = data[position : position + 4]
        chunk_size = int.from_bytes(data[position + 4 : position + 8], "little")
        payload = data[position + 8 : position + 8 + chunk_size]
        if len(payload) != chunk_size:
            break
        if chunk_type == b"VP8X" and len(payload) >= 10:
            return _u24le(payload[4:7]) + 1, _u24le(payload[7:10]) + 1
        if chunk_type == b"VP8L" and len(payload) >= 5 and payload[0] == 0x2F:
            packed = int.from_bytes(payload[1:5], "little")
            return (packed & 0x3FFF) + 1, ((packed >> 14) & 0x3FFF) + 1
        if chunk_type == b"VP8 " and len(payload) >= 10 and payload[3:6] == b"\x9d\x01\x2a":
            width = int.from_bytes(payload[6:8], "little") & 0x3FFF
            height = int.from_bytes(payload[8:10], "little") & 0x3FFF
            return width, height
        position += 8 + chunk_size + (chunk_size % 2)
    raise ImageAssetError("WebP 缺少可解析的尺寸标记")


def inspect_image_bytes(data: bytes) -> dict[str, Any]:
    """Return content-derived metadata; transport headers are never trusted."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        if data[12:16] != b"IHDR":
            raise ImageAssetError("PNG 缺少 IHDR")
        if b"IEND" not in data[-20:]:
            raise ImageAssetError("PNG 缺少完整 IEND")
        width, height = struct.unpack(">II", data[16:24])
        mime_type = "image/png"
    elif data.startswith(b"\xff\xd8"):
        if b"\xff\xd9" not in data[-32:]:
            raise ImageAssetError("JPEG 缺少完整 EOI")
        width, height = _jpeg_dimensions(data)
        mime_type = "image/jpeg"
    elif data.startswith((b"GIF87a", b"GIF89a")) and len(data) >= 10:
        if b";" not in data[-8:]:
            raise ImageAssetError("GIF 缺少完整 trailer")
        width, height = struct.unpack("<HH", data[6:10])
        mime_type = "image/gif"
    elif data.startswith(b"RIFF") and len(data) >= 16 and data[8:12] == b"WEBP":
        if int.from_bytes(data[4:8], "little") + 8 > len(data):
            raise ImageAssetError("WebP RIFF 字节数不完整")
        width, height = _webp_dimensions(data)
        mime_type = "image/webp"
    else:
        raise ImageAssetError("文件内容不是受支持的 PNG/JPEG/GIF/WebP 图片")
    if width <= 0 or height <= 0:
        raise ImageAssetError("图片尺寸必须大于 0")
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "mime_type": mime_type,
        "bytes": len(data),
        "width": width,
        "height": height,
    }


def inspect_image_file(path: Path) -> dict[str, Any]:
    try:
        return inspect_image_bytes(path.read_bytes())
    except OSError as exc:
        raise ImageAssetError(f"无法读取图片资产: {path}: {exc}") from exc


def resolve_asset_path(packet_root: Path, asset_ref: str) -> Path:
    """Resolve a packet-relative asset without allowing path escape or URLs."""
    reference = str(asset_ref or "").strip()
    parsed = urllib.parse.urlparse(reference)
    if not reference or parsed.scheme or parsed.netloc:
        raise ImageAssetError("asset_ref 需要是工作包目录内的相对本地路径")
    relative = Path(reference)
    if relative.is_absolute() or ".." in relative.parts:
        raise ImageAssetError("asset_ref 不能是绝对路径或逃出工作包目录")
    root = packet_root.resolve()
    resolved = (root / relative).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ImageAssetError("asset_ref 逃出工作包目录") from exc
    return resolved


def _normalized_rights(image: dict[str, Any], platform: str | None = None) -> dict[str, Any]:
    rights = image.get("publication_rights")
    if not isinstance(rights, dict):
        raise ImageAssetError("发布图片需要 publication_rights 授权记录")
    status = str(rights.get("status") or "").strip()
    basis = str(rights.get("basis") or "").strip()
    confirmed_at = str(rights.get("confirmed_at") or "").strip()
    scopes = {str(value) for value in rights.get("scopes", [])}
    if status not in ALLOWED_RIGHTS_STATUSES or not basis or not confirmed_at:
        raise ImageAssetError("图片授权状态或授权依据不足，只可作调研参考")
    if platform and platform not in scopes:
        raise ImageAssetError(f"图片授权范围不包含 {platform}")
    if not scopes or not scopes.issubset(PUBLISH_SCOPES):
        raise ImageAssetError("publication_rights.scopes 需要使用 notion/feishu/markdown")
    return {
        "status": status,
        "basis": basis,
        "confirmed_at": confirmed_at,
        "scopes": sorted(scopes),
    }


def validate_asset_contract(
    image: dict[str, Any],
    packet_root: Path,
    platform: str | None = None,
) -> tuple[Path, dict[str, Any]]:
    _normalized_rights(image, platform)
    asset_ref = str(image.get("asset_ref") or "").strip()
    path = resolve_asset_path(packet_root, asset_ref)
    if not path.is_file():
        raise ImageAssetError(f"图片资产不存在: {asset_ref}")
    actual = inspect_image_file(path)
    expected = image.get("asset")
    if not isinstance(expected, dict):
        raise ImageAssetError("发布图片需要 asset 哈希、MIME、字节数与尺寸契约")
    for field in ("sha256", "mime_type", "bytes", "width", "height"):
        if expected.get(field) != actual[field]:
            raise ImageAssetError(f"asset.{field} 与本地文件不一致: {asset_ref}")
    return path, actual


def _validate_remote_url(value: str, allow_private_network: bool = False) -> None:
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ImageAssetError("source_url 需要是不含凭证的 HTTP(S) 地址")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except OSError as exc:
        raise ImageAssetError(f"source_url 域名无法解析: {parsed.hostname}") from exc
    if allow_private_network:
        return
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if any(
            (
                ip.is_private,
                ip.is_loopback,
                ip.is_link_local,
                ip.is_multicast,
                ip.is_reserved,
                ip.is_unspecified,
            )
        ):
            raise ImageAssetError("source_url 不能访问本地或私有网络地址")


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, allow_private_network: bool) -> None:
        self.allow_private_network = allow_private_network
        super().__init__()

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        absolute = urllib.parse.urljoin(req.full_url, newurl)
        _validate_remote_url(absolute, self.allow_private_network)
        return super().redirect_request(req, fp, code, msg, headers, absolute)


def download_image(
    source_url: str,
    *,
    timeout: float = 20.0,
    max_bytes: int = 15 * 1024 * 1024,
    allow_private_network: bool = False,
) -> tuple[bytes, str]:
    _validate_remote_url(source_url, allow_private_network)
    opener = urllib.request.build_opener(_SafeRedirectHandler(allow_private_network))
    request = urllib.request.Request(
        source_url,
        headers={"User-Agent": "travel-plan-image-materializer/1.0", "Accept": "image/*"},
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            final_url = response.geturl()
            _validate_remote_url(final_url, allow_private_network)
            data = response.read(max_bytes + 1)
    except (OSError, urllib.error.URLError, urllib.error.HTTPError) as exc:
        raise ImageAssetError(f"图片下载失败: {source_url}: {exc}") from exc
    if len(data) > max_bytes:
        raise ImageAssetError(f"图片超过 {max_bytes} 字节上限")
    inspect_image_bytes(data)
    return data, final_url


def _slug(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-._")
    return cleaned or fallback


def _rights_from_args(args: argparse.Namespace) -> dict[str, Any] | None:
    if not args.rights_basis:
        return None
    return {
        "status": args.rights_basis,
        "basis": args.rights_note or f"运行时明确选择 {args.rights_basis}",
        "confirmed_at": args.rights_confirmed_at or datetime.now(timezone.utc).isoformat(),
        "scopes": sorted(set(args.scope)),
    }


def materialize_packet(packet: dict[str, Any], packet_root: Path, args: argparse.Namespace) -> dict[str, Any]:
    records = packet.get("places_database", {}).get("records", [])
    resolved_packet_root = packet_root.resolve()
    assets_root = (resolved_packet_root / args.assets_dir).resolve()
    try:
        assets_root.relative_to(resolved_packet_root)
    except ValueError as exc:
        raise ImageAssetError("--assets-dir 需要位于输出工作包目录内") from exc
    rights_override = _rights_from_args(args)
    for row in records:
        place_id = _slug(str(row.get("id") or ""), "PLACE")
        images = sorted(
            row.get("images", []),
            key=lambda item: (item.get("sort_order", 10**9), str(item.get("source_url") or "")),
        )
        for position, image in enumerate(images, start=1):
            if rights_override is not None:
                image["publication_rights"] = dict(rights_override)
            _normalized_rights(image)
            source_url = str(image.get("source_url") or "").strip()
            if not source_url:
                raise ImageAssetError(f"{place_id} 第 {position} 张图缺少可追溯 source_url")
            data, _final_url = download_image(
                source_url,
                timeout=args.timeout,
                max_bytes=args.max_bytes,
                allow_private_network=args.allow_private_network,
            )
            metadata = inspect_image_bytes(data)
            extension = MIME_EXTENSIONS[metadata["mime_type"]]
            filename = f"{place_id}-{position:02d}-{metadata['sha256'][:12]}{extension}"
            destination = assets_root / place_id / filename
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists() and destination.read_bytes() != data:
                raise ImageAssetError(f"资产文件冲突: {destination}")
            if not destination.exists():
                with tempfile.NamedTemporaryFile("wb", dir=destination.parent, delete=False) as handle:
                    handle.write(data)
                    temporary = Path(handle.name)
                temporary.replace(destination)
            image["asset_ref"] = destination.relative_to(resolved_packet_root).as_posix()
            image["asset"] = {
                **metadata,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
            }
            validate_asset_contract(image, resolved_packet_root)
    return packet


def _write_json_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        handle.write(content)
        temporary = Path(handle.name)
    temporary.replace(path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="将图片外链落地为可验证的本地发布资产")
    parser.add_argument("work_packet", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--assets-dir", type=Path, default=Path("assets/places"))
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--max-bytes", type=int, default=15 * 1024 * 1024)
    parser.add_argument("--scope", action="append", choices=sorted(PUBLISH_SCOPES), default=[])
    parser.add_argument("--rights-basis", choices=sorted(ALLOWED_RIGHTS_STATUSES))
    parser.add_argument("--rights-note")
    parser.add_argument("--rights-confirmed-at")
    parser.add_argument("--allow-private-network", action="store_true", help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.rights_basis and not args.scope:
        args.scope = sorted(PUBLISH_SCOPES)
    try:
        packet = json.loads(args.work_packet.read_text(encoding="utf-8"))
        if not isinstance(packet, dict):
            raise ImageAssetError("工作包顶层需要是 JSON object")
        output_root = args.output.resolve().parent
        materialized = materialize_packet(packet, output_root, args)
        _write_json_atomic(args.output, materialized)
    except (OSError, json.JSONDecodeError, ImageAssetError) as exc:
        print(json.dumps({"status": "fail", "errors": [str(exc)]}, ensure_ascii=False, sort_keys=True))
        return 1
    print(json.dumps({"status": "pass", "output": str(args.output)}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
