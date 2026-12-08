# Author: Paramveer Singh
# FILE: core/images.py  (photo upload pipeline)
# PURPOSE: Checks and processes every uploaded photo (item photos and profile pictures).
#   validate_image_file() - rejects files that are too big, too small, or not really images
#   process_photo()       - makes the stored full-size photo + a 4:3 thumbnail for listing
#                           cards
#   process_avatar()      - makes a square 480x480 profile picture

"""
Image pipeline that keeps uploaded photos looking good:

* respects the phone's EXIF rotation, so photos are never sideways
* converts to sRGB / RGB (handles PNG transparency, CMYK, HEIC-ish modes)
* downsizes only when larger than the configured edge, using LANCZOS
* saves high-quality progressive JPEGs with 4:4:4 chroma (no colour bleed)
* creates a sharp, centre-cropped 4:3 thumbnail for listing cards
"""
import io
import os
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageFilter, ImageOps

# Formats we accept, as detected by Pillow from the file's contents (not from its file name).
# MPO is what some phone cameras save.
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "GIF", "MPO"}


# Called by the upload forms. Raises ValidationError with a friendly message, which the form
# shows next to the field.
def validate_image_file(f):
    max_mb = getattr(settings, "GEARSHARE_MAX_IMAGE_MB", 12)
    # 1) Size limit (12 MB by default, from settings).
    if f.size > max_mb * 1024 * 1024:
        raise ValidationError(f"“{f.name}” is larger than {max_mb} MB. Choose a smaller photo.")
    try:
        # 2) Open with Pillow and verify() it: a renamed .exe or a corrupt file fails here.
        pos = f.tell()
        img = Image.open(f)
        fmt = img.format
        img.verify()
        f.seek(pos)
    except Exception:
        raise ValidationError(f"“{f.name}” isn't an image we can read. Upload a JPG, PNG or WebP.")
    # 3) Must be one of the allowed formats.
    if fmt not in ALLOWED_FORMATS:
        raise ValidationError(f"“{f.name}” is a {fmt} file. Upload a JPG, PNG or WebP.")
    w, h = Image.open(f).size
    f.seek(pos)
    # 4) At least 400px on each side so photos stay sharp on listing pages.
    if min(w, h) < 400:
        raise ValidationError(f"“{f.name}” is only {w}×{h}px. Use a photo at least 400px on each side so it stays sharp.")


# Open a photo, rotate it upright using the phone's EXIF data, and convert to plain RGB.
# Transparent PNGs get a white background so they look right as JPEGs.
def _open_rgb(fileobj):
    fileobj.seek(0)
    img = Image.open(fileobj)
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        img = bg
    elif img.mode != "RGB":
        img = img.convert("RGB")
    return img


# Encode as an optimised progressive JPEG (loads top-to-bottom quickly). subsampling=0 keeps
# full colour detail.
def _to_jpeg(img, quality):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=True, progressive=True, subsampling=0)
    return buf.getvalue()


# Safe, unique file name: the original name (max 40 chars) + 8 random characters, so two
# uploads never overwrite each other.
def _name(base, suffix):
    stem = os.path.splitext(os.path.basename(base or "photo"))[0][:40] or "photo"
    return f"{stem}-{uuid.uuid4().hex[:8]}{suffix}.jpg"


# Used by ItemImage.create_from_upload() in gear/models.py.
def process_photo(fileobj, original_name=""):
    """Return (full ContentFile, thumb ContentFile, (width, height))."""
    img = _open_rgb(fileobj)
    edge = settings.GEARSHARE_IMAGE_MAX_EDGE
    quality = settings.GEARSHARE_IMAGE_QUALITY
    # Full-size copy: only shrunk if the long edge is over 2000px (LANCZOS = high-quality
    # resampling).
    full = img.copy()
    if max(full.size) > edge:
        full.thumbnail((edge, edge), Image.LANCZOS)
    # Thumbnail: centre-cropped to exactly 900x675 (4:3) and lightly sharpened, because
    # downscaling softens detail.
    thumb = ImageOps.fit(img, settings.GEARSHARE_THUMB_SIZE, Image.LANCZOS, centering=(0.5, 0.5))
    thumb = thumb.filter(ImageFilter.UnsharpMask(radius=0.8, percent=60, threshold=2))
    return (
        ContentFile(_to_jpeg(full, quality), name=_name(original_name, "")),
        ContentFile(_to_jpeg(thumb, quality - 4), name=_name(original_name, "-thumb")),
        full.size,
    )


# Profile pictures: centre-cropped square, 480x480.
def process_avatar(field_file):
    img = _open_rgb(field_file)
    img = ImageOps.fit(img, (480, 480), Image.LANCZOS)
    return ContentFile(_to_jpeg(img, 90), name=_name(field_file.name, "-avatar"))
