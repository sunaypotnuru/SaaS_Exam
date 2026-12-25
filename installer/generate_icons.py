from __future__ import annotations

import struct
import sys
from pathlib import Path
from typing import List, Tuple


def _pack_ico(png_blobs: List[bytes], sizes: List[int]) -> bytes:
    count = len(png_blobs)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    entries = []
    for size, blob in zip(sizes, png_blobs):
        dim = 0 if size >= 256 else size
        entries.append(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset))
        offset += len(blob)
    return header + b"".join(entries) + b"".join(png_blobs)


def _is_non_white(rgb: int) -> bool:
    r = (rgb >> 16) & 0xFF
    g = (rgb >> 8) & 0xFF
    b = rgb & 0xFF
    return r < 245 or g < 245 or b < 245


def _crop_to_non_white_rect(img, y_start: int = 0, y_end: int | None = None) -> Tuple[int, int, int, int]:
    w = img.width()
    h = img.height()
    y1_lim = h if y_end is None else min(h, y_end)
    min_x, min_y, max_x, max_y = w, h, -1, -1
    for y in range(max(0, y_start), y1_lim):
        for x in range(w):
            if _is_non_white(img.pixel(x, y)):
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
    if max_x < min_x or max_y < min_y:
        return (0, 0, w, h)
    return (min_x, min_y, max_x - min_x + 1, max_y - min_y + 1)


def _split_emblem_and_full(img):
    from PySide6.QtGui import QImage

    rgb = img.convertToFormat(QImage.Format.Format_RGB32)
    w, h = rgb.width(), rgb.height()
    row_has_ink = []
    for y in range(h):
        ink = False
        for x in range(0, w, 2):
            if _is_non_white(rgb.pixel(x, y)):
                ink = True
                break
        row_has_ink.append(ink)

    bands = []
    in_band = False
    start = 0
    for y, ink in enumerate(row_has_ink):
        if ink and not in_band:
            in_band = True
            start = y
        elif not ink and in_band:
            in_band = False
            bands.append((start, y - 1))
    if in_band:
        bands.append((start, h - 1))

    full_box = _crop_to_non_white_rect(rgb)
    full_img = rgb.copy(*full_box)
    if len(bands) >= 2 and (bands[0][1] - bands[0][0]) >= h * 0.25:
        emb_box = _crop_to_non_white_rect(rgb, bands[0][0], bands[0][1] + 1)
        emblem_img = rgb.copy(*emb_box)
    else:
        emblem_img = full_img
    return emblem_img, full_img


def generate_icons(out_dir: Path, source_logo: Path | None = None) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    png_path = out_dir / "ExamProctor.png"
    logo64_path = out_dir / "ExamProctor_logo_64.png"
    ico_path = out_dir / "ExamProctor.ico"
    repo_assets = Path(__file__).resolve().parent / "assets"

    candidates = []
    if source_logo is not None:
        candidates.append(source_logo)
    candidates.extend([
        out_dir / "examproctor-logo-source.png",
        repo_assets / "examproctor-logo-source.png",
    ])
    logo_candidate = next((c for c in candidates if c.is_file()), None)

    from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen

    _app = QGuiApplication.instance() or QGuiApplication([sys.argv[0], "-platform", "offscreen"])

    emblem_img = None
    full_img = None
    if logo_candidate is not None:
        loaded = QImage(str(logo_candidate))
        if not loaded.isNull():
            emblem_img, full_img = _split_emblem_and_full(loaded)

    def _render(size: int, use_full: bool = False) -> bytes:
        img = QImage(size, size, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        s = float(size)
        art = full_img if (use_full and full_img is not None) else emblem_img
        if art is not None:
            inset = max(0.5, s * 0.03)
            radius = max(2.0, s * 0.16)
            badge = QPainterPath()
            badge.addRoundedRect(QRectF(inset, inset, s - 2 * inset, s - 2 * inset), radius, radius)
            p.fillPath(badge, QColor("#ffffff"))
            border_pen = QPen(QColor("#cbd5e1"), max(1.0, s * 0.015))
            p.setPen(border_pen)
            p.drawPath(badge)

            pad = max(1, int(round(s * (0.08 if size <= 32 else 0.10))))
            avail = max(4, size - 2 * pad)
            scaled = art.scaled(
                avail,
                avail,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (size - scaled.width()) // 2
            y = (size - scaled.height()) // 2
            p.drawImage(x, y, scaled)
        else:
            grad = QLinearGradient(0.0, 0.0, s, s)
            grad.setColorAt(0.0, QColor("#0f172a"))
            grad.setColorAt(1.0, QColor("#1d4ed8"))
            shield = QPainterPath()
            shield.moveTo(s * 0.50, s * 0.08)
            shield.lineTo(s * 0.86, s * 0.22)
            shield.lineTo(s * 0.82, s * 0.60)
            shield.quadTo(s * 0.72, s * 0.84, s * 0.50, s * 0.94)
            shield.quadTo(s * 0.28, s * 0.84, s * 0.18, s * 0.60)
            shield.lineTo(s * 0.14, s * 0.22)
            shield.closeSubpath()
            p.fillPath(shield, grad)
            border_pen = QPen(QColor("#38bdf8"), max(1.5, s * 0.04))
            p.setPen(border_pen)
            p.drawPath(shield)
            chk_pen = QPen(QColor("#34d399"), max(2.0, s * 0.085))
            chk_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            chk_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(chk_pen)
            chk = QPainterPath()
            chk.moveTo(QPointF(s * 0.34, s * 0.52))
            chk.lineTo(QPointF(s * 0.46, s * 0.64))
            chk.lineTo(QPointF(s * 0.68, s * 0.38))
            p.drawPath(chk)
        p.end()

        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "PNG")
        return bytes(buf.data())

    png_path.write_bytes(_render(1024))
    logo64_path.write_bytes(_render(64))
    ico_sizes = [256, 128, 64, 48, 32, 24, 16]
    ico_blobs = [_render(sz) for sz in ico_sizes]
    ico_path.write_bytes(_pack_ico(ico_blobs, ico_sizes))

    banner_bmp = out_dir / "WixUIBanner.bmp"
    banner_img = QImage(493, 58, QImage.Format.Format_RGB888)
    banner_img.fill(QColor("#ffffff"))
    bp = QPainter(banner_img)
    bp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    bp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    if emblem_img is not None:
        scaled_b = emblem_img.scaled(46, 46, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        bp.drawImage(493 - scaled_b.width() - 10, (58 - scaled_b.height()) // 2, scaled_b)
    bp.end()
    banner_img.save(str(banner_bmp), "BMP")

    dialog_bmp = out_dir / "WixUIDialog.bmp"
    dialog_img = QImage(493, 312, QImage.Format.Format_RGB888)
    dialog_img.fill(QColor("#ffffff"))
    dp = QPainter(dialog_img)
    dp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    dp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    side_grad = QLinearGradient(0.0, 0.0, 164.0, 312.0)
    side_grad.setColorAt(0.0, QColor("#0f172a"))
    side_grad.setColorAt(1.0, QColor("#1e3a8a"))
    dp.fillRect(0, 0, 164, 312, side_grad)
    if full_img is not None:
        badge_path = QPainterPath()
        badge_path.addRoundedRect(QRectF(20.0, 94.0, 124.0, 124.0), 16.0, 16.0)
        dp.fillPath(badge_path, QColor("#ffffff"))
        scaled_d = full_img.scaled(108, 108, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        dp.drawImage(20 + (124 - scaled_d.width()) // 2, 94 + (124 - scaled_d.height()) // 2, scaled_d)
    dp.end()
    dialog_img.save(str(dialog_bmp), "BMP")

    print(
        f"Generated {png_path}, {logo64_path}, {ico_path}, {banner_bmp} and {dialog_bmp} "
        f"(logo={'yes' if emblem_img is not None else 'fallback'}, src={logo_candidate})"
    )


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "assets"
    generate_icons(target)
