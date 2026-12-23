# SPDX-License-Identifier: GPL-3.0-or-later
"""Film base + fog exposure measurements on undemosaiced RGGB data."""

from dataclasses import dataclass
from functools import cache
from hashlib import file_digest
import json
import math
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CHANNELS = ("R", "G1", "G2", "B")
POSITIONS = ((0, 0), (0, 1), (1, 0), (1, 1))
RAW_EXTENSIONS = ("cr2", "cr3", "nef", "arw", "dng", "raf", "rw2", "orf", "pef")
PASS_MARGIN = 1 / 3
FAIL_FRACTION = 1e-4
# A channel median more than 8 EV below the clipping reference is not a usable
# film base + fog exposure (dark frame, lens cap or wrong file).
MIN_SIGNAL = 2**-8


@dataclass
class Capture:
    path: Path
    sha256: str
    body: tuple
    iso: float
    aperture: float | None
    seconds: float
    linear: np.ndarray
    code_range: np.ndarray
    white_level_fallback: bool = False


@cache
def raw_probe():
    test = subprocess.run(
        ["/usr/sbin/sysctl", "-n", "hw.optional.arm64"], capture_output=True, text=True
    )
    cpu = "arm64" if test.stdout.strip() == "1" else "x86_64"
    if getattr(sys, "frozen", False):
        cpu = platform.machine()
    base = ROOT / "tools/bin/camera41_raw_probe"
    for path in (base.with_name(f"{base.name}_{cpu}"), base):
        if path.is_file():
            slices = subprocess.run(["/usr/bin/file", "-b", str(path.resolve())],
                                    capture_output=True, text=True, check=True).stdout
            if "Mach-O" in slices and cpu in slices:
                return ("/usr/bin/arch", f"-{cpu}", str(path))
    raise FileNotFoundError(f"Camera-BW requires a {cpu} LibRaw probe in {base.parent}.")


def source_record(path):
    with path.open("rb") as stream:
        info = path.stat()
        return info.st_size, info.st_mtime_ns, file_digest(stream, "sha256").hexdigest()


def is_raw(path):
    return Path(path).suffix[1:].lower() in RAW_EXTENSIONS


def decode(path, *, preserve_negative=False):
    path = Path(path).resolve(strict=True)
    if not is_raw(path):
        raise ValueError(f"{path.name} is not a camera RAW file. Use the original RAW capture "
                         f"({', '.join(RAW_EXTENSIONS).upper()}), not a JPEG, TIFF or other export.")
    before = source_record(path)
    with TemporaryDirectory(prefix="camera-bw-") as folder:
        metadata = Path(folder) / "metadata.json"
        mosaic = Path(folder) / "mosaic.raw"
        result = subprocess.run(
            [*raw_probe(), str(path), str(metadata), str(mosaic)],
            capture_output=True, text=True, errors="replace", timeout=300,
        )
        if result.returncode:
            raise ValueError(f"{path.name}: LibRaw failed ({result.returncode}). {result.stderr.strip()}")
        data = json.loads(metadata.read_text(encoding="utf-8"))
        if data.get("schema") != "camera41.libraw-probe.v0.2" or data.get("sample_type") != "uint16_le":
            raise ValueError("Incompatible LibRaw probe metadata.")
        if data["cfa_visible_2x2"] != "RGGB":
            raise ValueError(f"{path.name}: this analysis requires an RGGB Bayer sensor. "
                             f"This RAW has the pattern {data['cfa_visible_2x2']}.")
        rw, rh = data["raw_width"], data["raw_height"]
        w, h = data["visible_width"], data["visible_height"]
        x, y = data["left_margin"], data["top_margin"]
        dimensions = (rw, rh, w, h, x, y, data["sample_count"])
        if (not all(type(n) is int for n in dimensions)
                or not (2 <= w <= rw <= 100000 and 2 <= h <= rh <= 100000)
                or min(x, y) < 0 or x + w > rw or y + h > rh
                or rw * rh != data["sample_count"] or rw * rh > 250_000_000
                or mosaic.stat().st_size != 2 * rw * rh):
            raise ValueError("Invalid LibRaw mosaic dimensions.")
        raw = np.fromfile(mosaic, dtype="<u2").reshape(rh, rw)[y:y+h, x:x+w]
    if before != source_record(path):
        raise ValueError(f"{path.name}: RAW source changed during decoding.")
    black = np.asarray(data["black_level_channels"], dtype=float)
    limit = np.asarray(data["linearity_limits"], dtype=float)
    if black.shape != (4,) or limit.shape != (4,):
        raise ValueError("Expected four LibRaw channel levels.")
    # LibRaw reports per-channel linearity limits for some cameras only.
    # Where they are absent, use its white level as the clipping reference.
    fallback = bool(np.any(limit <= 0))
    if fallback:
        white = data.get("white_level")
        if not isinstance(white, (int, float)) or not math.isfinite(white) or white <= 0:
            raise ValueError(f"{path.name}: the RAW has no linearity limit or white level.")
        limit = np.where(limit > 0, limit, float(white))
    order = [0, 1, 3, 2]
    black, limit = black[order], limit[order]
    code_range = limit - black
    if not np.all(np.isfinite(code_range) & (code_range > 0)):
        raise ValueError(f"{path.name}: the clipping reference must exceed the black level.")
    iso, seconds = data["iso"], data["shutter_seconds"]
    aperture = data.get("aperture")
    if aperture is not None and (not math.isfinite(aperture) or aperture <= 0):
        aperture = None
    if not all(math.isfinite(n) and n > 0 for n in (iso, seconds)):
        raise ValueError(f"{path.name}: RAW exposure metadata is missing or invalid.")
    linear = np.empty(raw.shape, dtype=np.float32)
    for i, (r, c) in enumerate(POSITIONS):
        plane = raw[r::2, c::2].astype(float)
        signal = plane - black[i]
        linear[r::2, c::2] = (signal if preserve_negative else np.maximum(signal, 0)) / code_range[i]
    body = tuple(data[key] for key in ("make", "model", "body_serial", "internal_body_serial"))
    return Capture(path, before[2], body, iso, aperture, seconds, linear, code_range, fallback)


def format_shutter(seconds):
    """Photographic display only; preserve measured seconds for calculations."""
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Shutter time must be finite and positive.")
    if seconds >= 1 or math.isclose(seconds, 1, rel_tol=1e-6):
        return f"{seconds:.2f} s"
    reciprocal = 1 / seconds
    integer = round(reciprocal)
    denominator = str(integer) if abs(integer / reciprocal - 1) <= .03 else f"{reciprocal:.2f}".rstrip("0").rstrip(".")
    return f"1/{denominator} s"
