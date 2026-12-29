"""Make a PDF smaller without rebuilding its pages.

Photos stored as JPEG are encoded again at a lower quality and size, and the file's own structure is
packed. Text, fonts, links, bookmarks, forms and page geometry are not touched. This is the "Keep
text" method of the website; its "Scanned PDF" method needs a page renderer, which is not installed.
"""

import io
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from app.tools.base import Tool, ToolError, ToolLimits, ToolParameters
from app.tools.pdf import open_pdf, save_pdf

if TYPE_CHECKING:
    import pikepdf


@dataclass(frozen=True)
class Level:
    quality: int
    scale: float


# The same numbers as the website's own compressor (public/toolnest.js).
LEVELS = {"balanced": Level(65, 0.75), "small": Level(45, 0.6), "quality": Level(80, 0.9)}

MIN_IMAGE_BYTES = 20_000
# Images are not reduced below this length of their longer side, so that scanned text stays legible.
MIN_SIDE = 1000
# Decoding takes 4 bytes a pixel, and must fit in JOB_MEMORY_LIMIT_MB together with the document.
MAX_IMAGE_PIXELS = 50_000_000
# A new image must save at least 10%, or the loss of quality is not worth it.
MAX_IMAGE_RATIO = 0.9
# The whole file must save at least 1%. Otherwise the user keeps the original.
MAX_FILE_RATIO = 0.99


class CompressParameters(ToolParameters):
    level: Literal["balanced", "small", "quality"] = "balanced"


def _is_signature(value: object) -> bool:
    import pikepdf

    return isinstance(value, pikepdf.Dictionary | pikepdf.Stream) and "/ByteRange" in value


def _is_signed(pdf: "pikepdf.Pdf") -> bool:
    """Whether the document has a digital signature, which any change to the file would break.

    A signature is either an object of its own or stored directly inside its field. The field, in
    turn, may be stored directly inside the form. A field that still awaits a signature is fine.
    """
    import pikepdf

    dictionaries = pikepdf.Dictionary | pikepdf.Stream
    for item in pdf.objects:
        if not isinstance(item, dictionaries):
            continue
        if _is_signature(item) or _is_signature(item.get("/V")):
            return True
    # Fields and permissions that are not objects of their own.
    waiting = [pdf.Root.get("/AcroForm")]
    permissions = pdf.Root.get("/Perms")
    if isinstance(permissions, pikepdf.Dictionary):
        waiting += [value for _, value in permissions.items()]
    seen = set()
    while waiting:
        item = waiting.pop()
        if not isinstance(item, dictionaries):
            continue
        if item.is_indirect:
            if item.objgen in seen:
                continue
            seen.add(item.objgen)
        if _is_signature(item) or _is_signature(item.get("/V")):
            return True
        for key in ("/Fields", "/Kids"):
            children = item.get(key)
            if isinstance(children, pikepdf.Array):
                waiting += list(children)
    return False


def _components(color_space: "pikepdf.Object | None") -> int:
    """Colour channels, or 0 for a colour space that must not be encoded again."""
    import pikepdf

    simple = {"/DeviceRGB": 3, "/DeviceGray": 1, "/CalRGB": 3, "/CalGray": 1}
    if isinstance(color_space, pikepdf.Name):
        return simple.get(str(color_space), 0)
    if isinstance(color_space, pikepdf.Array) and len(color_space) > 1:
        kind = str(color_space[0])
        if kind == "/ICCBased":
            channels = int(color_space[1].get("/N", 0))
            return channels if channels in (1, 3) else 0
        return simple.get(kind, 0)
    return 0


def _is_plain_photo(image: "pikepdf.Stream") -> bool:
    """Whether the image can be replaced safely. Anything unusual stays exactly as it is."""
    import pikepdf

    filters = image.get("/Filter")
    if isinstance(filters, pikepdf.Array) and len(filters) == 1:
        filters = filters[0]
    if filters != pikepdf.Name.DCTDecode:
        return False
    # Masks by colour, inverted or indexed values and special decoding depend on exact pixels.
    if any(key in image for key in ("/Mask", "/Decode", "/ImageMask", "/DecodeParms")):
        return False
    transparency = image.get("/SMask")
    if transparency is not None and "/Matte" in transparency:
        return False
    return 0 < int(image.Width) * int(image.Height) <= MAX_IMAGE_PIXELS


def _encode_again(image: "pikepdf.Stream", level: Level) -> None:
    from PIL import Image

    original = image.read_raw_bytes()
    if len(original) < MIN_IMAGE_BYTES:
        return
    mode = {1: "L", 3: "RGB"}.get(_components(image.get("/ColorSpace")))
    try:
        # Only the JPEG decoder may see this data, whatever it claims to be.
        with Image.open(io.BytesIO(original), formats=("JPEG",)) as photo:
            if photo.mode != mode or photo.size != (int(image.Width), int(image.Height)):
                return
            longest = max(photo.size)
            scale = min(1, max(level.scale, MIN_SIDE / longest))
            size = tuple(max(1, round(side * scale)) for side in photo.size)
            smaller = photo.resize(size, Image.Resampling.LANCZOS) if scale < 1 else photo
            buffer = io.BytesIO()
            smaller.save(buffer, "JPEG", quality=level.quality, optimize=True)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        # Damaged photo: the document keeps the one it has.
        return
    if buffer.tell() > len(original) * MAX_IMAGE_RATIO:
        return
    import pikepdf

    # The colour space stays: the number of channels is the same.
    image.write(buffer.getvalue(), filter=pikepdf.Name.DCTDecode)
    image.Width, image.Height = size
    image.BitsPerComponent = 8


def compress_pdf(
    source: Path, target: Path, parameters: CompressParameters, limits: ToolLimits
) -> None:
    import pikepdf

    # What an entry of an image that is missing or of the wrong type leads to.
    malformed = (ArithmeticError, AttributeError, LookupError, TypeError, ValueError)
    malformed += (pikepdf.PdfError,)
    with open_pdf(source, limits) as pdf:
        # Before anything is changed.
        if _is_signed(pdf):
            raise ToolError("signed_document")
        photos, masks = [], set()
        for item in pdf.objects:
            if isinstance(item, pikepdf.Stream) and item.get("/Subtype") == pikepdf.Name.Image:
                photos.append(item)
                for mask in (item.get("/SMask"), item.get("/Mask")):
                    if isinstance(mask, pikepdf.Stream):
                        masks.add(mask.objgen)
        for photo in photos:
            try:
                if photo.objgen not in masks and _is_plain_photo(photo):
                    _encode_again(photo, LEVELS[parameters.level])
            except malformed:
                # _encode_again changes a photo only as its last step, so this one is unchanged.
                continue
        # Streams that are already compressed are kept: packing them again would drop the
        # prediction step that makes screenshots and charts small.
        save_pdf(
            pdf,
            target,
            compress_streams=True,
            object_stream_mode=pikepdf.ObjectStreamMode.generate,
        )
    if target.stat().st_size > source.stat().st_size * MAX_FILE_RATIO:
        raise ToolError("not_smaller")


COMPRESS_PDF = Tool(
    id="compress-pdf",
    parameters=CompressParameters,
    input_types=frozenset({"pdf"}),
    output_type="pdf",
    output_suffix="-compressed",
    process=compress_pdf,
)
