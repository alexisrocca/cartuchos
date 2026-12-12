# covers.py
#
# Copyright 2022-2024 kramo
# Copyright 2023 Geoffrey Coulaud
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Game covers on disk: where they live, how images become covers.

Everything here works on files and pixbufs only, so it can run in any thread.
Views find out about a new cover because the game is updated afterwards.

Static covers are TIFF files. They used to be compressed with WebP, which
newer image loaders (GNOME 49's glycin) cannot read: covers failed to import
and the GNOME search provider dropped every game that had one. JPEG
compression is as small, and every loader reads it; covers with transparency
are compressed losslessly instead.
"""

import logging
import os
from pathlib import Path
from shutil import copyfile
from typing import NamedTuple, Optional

from gi.repository import Gdk, GdkPixbuf, Gio, GLib
from PIL import Image, ImageSequence, UnidentifiedImageError

from cartridges import shared

STATIC, ANIMATED = ".tiff", ".gif"
COVER_WIDTH, COVER_HEIGHT = 300, 450  # per unit of display scale
ANIMATED_SIZE = (200, 300)
JPEG_QUALITY = 92


class ImageSize(NamedTuple):
    width: float = 0
    height: float = 0

    @property
    def aspect_ratio(self) -> float:
        return self.width / self.height

    def scaled(self, factor: float) -> "ImageSize":
        return ImageSize(self.width * factor, self.height * factor)

    def fit_scale(self, inside: "ImageSize") -> float:
        """The largest scale at which this size fits inside the other one."""
        return min(inside.width / self.width, inside.height / self.height)


def cover_size() -> ImageSize:
    """Covers are shown large in the carousel: 300x450 per scale unit of the
    sharpest monitor (600x900 on a 2x screen, Steam's own size)."""
    scale = 1
    if display := Gdk.Display.get_default():
        monitors = display.get_monitors()
        scale = max((monitors.get_item(i).get_scale_factor() for i in range(monitors.get_n_items())),
                    default=1)
    return ImageSize(COVER_WIDTH * scale, COVER_HEIGHT * scale)


# ------------------------------------------------------------------ paths --

def path_for(game_id: str, suffix: str) -> Path:
    return shared.covers_dir / f"{game_id}{suffix}"


def find(game_id: str) -> Optional[Path]:
    """The cover of a game, animated first."""
    for suffix in (ANIMATED, STATIC):
        if (path := path_for(game_id, suffix)).is_file():
            return path
    return None


def delete(game_id: str) -> None:
    for suffix in (ANIMATED, STATIC):
        path_for(game_id, suffix).unlink(missing_ok=True)


def save(game_id: str, cover_path: Optional[Path]) -> None:
    """Make an already converted image the cover of a game (None removes it)."""
    if not cover_path:
        delete(game_id)
        return
    suffix = ANIMATED if Path(cover_path).suffix == ANIMATED else STATIC
    target = path_for(game_id, suffix)
    shared.covers_dir.mkdir(parents=True, exist_ok=True)
    # Copied next to it, then swapped in: views never read half a cover
    tmp = target.with_name(f".{target.name}.saving")
    try:
        copyfile(cover_path, tmp)
        os.replace(tmp, target)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
    path_for(game_id, STATIC if suffix == ANIMATED else ANIMATED).unlink(missing_ok=True)


# ------------------------------------------------------------- conversion --

def _tmp(suffix: str) -> Path:
    return Path(Gio.File.new_tmp(f"XXXXXX{suffix}")[0].get_path())


def has_transparency(image: Image.Image) -> bool:
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        alpha = image.convert("RGBA").getchannel("A")
        return alpha.getextrema()[0] < 255
    return False


def write_static(image: Image.Image, path: Path, high_quality: bool = False) -> None:
    """Write a static cover: JPEG-compressed TIFF, lossless with transparency."""
    if high_quality or has_transparency(image):
        image.convert("RGBA").save(path, format="TIFF", compression="tiff_adobe_deflate")
    else:
        image.convert("RGB").save(path, format="TIFF", compression="jpeg", quality=JPEG_QUALITY)


def convert(
    cover_path: Optional[Path] = None,
    pixbuf: Optional[GdkPixbuf.Pixbuf] = None,
    resize: bool = True,
    high_quality: Optional[bool] = None,
) -> Optional[Path]:
    """Turn an image (a file or a pixbuf) into a cover file, in a temporary path."""
    if high_quality is None:
        high_quality = shared.schema.get_boolean("high-quality-images")

    if pixbuf is not None:
        cover_path = _tmp(".png")
        pixbuf.savev(str(cover_path), "png", [], [])
    if cover_path is None:
        return None

    try:
        with Image.open(cover_path) as image:
            if getattr(image, "is_animated", False):
                frames = [frame.copy().resize(ANIMATED_SIZE) if resize else frame.copy()
                          for frame in ImageSequence.Iterator(image)]
                result = _tmp(ANIMATED)
                frames[0].save(result, save_all=True, append_images=frames[1:], loop=0)
                return result
            if resize:
                image = image.convert("RGBA").resize(tuple(map(int, cover_size())), Image.Resampling.LANCZOS)
            result = _tmp(STATIC)
            write_static(image, result, high_quality)
            return result
    except UnidentifiedImageError:
        # Formats only GTK reads (SVG, for one): through a PNG first.
        try:
            png = _tmp(".png")
            Gdk.Texture.new_from_filename(str(cover_path)).save_to_png(str(png))
        except GLib.Error:
            return None
        return convert(png, resize=resize, high_quality=high_quality)


def load_pixbuf(image_path: Path) -> GdkPixbuf.Pixbuf:
    """An image as a pixbuf, also for formats GdkPixbuf can't open itself
    (WebP-compressed TIFFs on GNOME 49 and later): through a PNG."""
    try:
        return GdkPixbuf.Pixbuf.new_from_file(str(image_path))
    except GLib.Error:
        pass
    with Image.open(image_path) as image:
        png = _tmp(".png")
        image.convert("RGBA").save(png)
    return GdkPixbuf.Pixbuf.new_from_file(str(png))


def is_stretchable(source: ImageSize, cover: ImageSize, max_stretch: float = 0.12) -> bool:
    """Whether an image can fill the cover without distorting it noticeably."""
    if source.aspect_ratio < cover.aspect_ratio:  # taller than the cover
        return True
    resized_height = cover.width / source.aspect_ratio
    return 1 - resized_height / cover.height <= max_stretch


BLUR_SIZE = ImageSize(2, 2)


def composite(image_path: Path, scale: float = 1, blur_size: ImageSize = BLUR_SIZE) -> GdkPixbuf.Pixbuf:
    """The image fitted into a cover over a blurred copy of itself, or just the
    image if it can be stretched to fill the cover.

    :param scale: size of the image relative to the cover side it fits
    :param blur_size: size the background is shrunk to (the blur strength)
    """
    source = load_pixbuf(image_path)
    source_size = ImageSize(source.get_width(), source.get_height())
    size = cover_size()

    if scale == 1 and is_stretchable(source_size, size):
        return source

    background = (
        source.scale_simple(int(blur_size.width), int(blur_size.height), GdkPixbuf.InterpType.BILINEAR)
        .scale_simple(int(size.width), int(size.height), GdkPixbuf.InterpType.BILINEAR)
    )
    factor = scale * source_size.fit_scale(size)
    fitted = source_size.scaled(factor)
    x, y = (size.width - fitted.width) / 2, (size.height - fitted.height) / 2
    source.composite(background, int(x), int(y), int(fitted.width), int(fitted.height),
                     x, y, factor, factor, GdkPixbuf.InterpType.BILINEAR, 255)
    return background


def cover_from_image(image_path: Path) -> Optional[Path]:
    """A cover file for any image a user picks: animations kept, the rest
    fitted into the cover shape."""
    try:
        with Image.open(image_path) as image:
            if getattr(image, "is_animated", False):
                return convert(Path(image_path))
    except UnidentifiedImageError:
        pass
    try:
        return convert(pixbuf=composite(Path(image_path)))
    except (GLib.Error, OSError, UnidentifiedImageError) as error:
        logging.warning("Could not make a cover of %s: %s", image_path, error)
        return None


# -------------------------------------------------------------- migration --

def is_webp_tiff(path: Path) -> bool:
    try:
        with Image.open(path) as image:
            return image.format == "TIFF" and image.info.get("compression") == "webp"
    except (OSError, UnidentifiedImageError):
        return False


def migrate_webp_covers() -> int:
    """Rewrite the covers saved with WebP compression in the format every
    loader reads. Returns how many were rewritten."""
    if not shared.covers_dir.is_dir():
        return 0
    rewritten = 0
    for path in shared.covers_dir.glob(f"*{STATIC}"):
        if not is_webp_tiff(path):
            continue
        # Written next to it, then swapped in: the library may be reading it
        tmp = path.with_name(f".{path.stem}.migrating{STATIC}")
        try:
            with Image.open(path) as image:
                image.load()
                write_static(image, tmp)
            os.replace(tmp, path)
            rewritten += 1
        except OSError as error:
            tmp.unlink(missing_ok=True)
            logging.warning("Could not rewrite the cover %s: %s", path.name, error)
    if rewritten:
        logging.info("Rewrote %d WebP covers", rewritten)
    return rewritten
