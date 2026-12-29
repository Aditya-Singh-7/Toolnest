import io

import pikepdf
import pytest
from PIL import Image

from app.tools import compress_pdf as module
from app.tools.base import ToolError, ToolLimits
from app.tools.compress_pdf import CompressParameters, compress_pdf
from tests.support import (
    add_photo,
    make_large_photo,
    make_pdf,
    make_photo,
    make_photo_pdf,
    read_pages,
)


@pytest.fixture
def compress(tmp_path):
    def run(content: bytes, max_pages: int = 100, **parameters: object) -> bytes:
        source, target = tmp_path / "in", tmp_path / "out"
        source.write_bytes(content)
        compress_pdf(source, target, CompressParameters(**parameters), ToolLimits(max_pages))
        assert source.read_bytes() == content
        return target.read_bytes()

    return run


def photo_of(content: bytes):
    pdf = pikepdf.open(io.BytesIO(content))
    return pdf, pdf.pages[0].Resources.XObject.Photo


def edited(content: bytes, change) -> bytes:
    buffer = io.BytesIO()
    with pikepdf.open(io.BytesIO(content)) as pdf:
        change(pdf)
        pdf.save(buffer)
    return buffer.getvalue()


def test_levels_differ_in_size(compress):
    original = make_photo_pdf()
    sizes = {level: len(compress(original, level=level)) for level in module.LEVELS}
    assert sizes["small"] < sizes["balanced"] < sizes["quality"] < len(original)


def test_everything_but_the_photo_is_preserved(compress):
    original = make_photo_pdf()
    result = compress(original)
    assert read_pages(result) == read_pages(original) == [(400, 0), (300, 90)]
    pdf, photo = photo_of(result)
    with pdf, pikepdf.open(io.BytesIO(original)) as before:
        assert pdf.pages[0].Contents.read_bytes() == before.pages[0].Contents.read_bytes()
        assert pdf.pages[0].Resources.Font.F1.BaseFont == pikepdf.Name.Helvetica
        assert str(pdf.docinfo["/Title"]) == "My title"
        assert [item.title for item in pdf.open_outline().root] == ["Chapter"]
        decoded = Image.open(io.BytesIO(photo.read_raw_bytes()))
        assert decoded.size == (photo.Width, photo.Height) == (1200, 900)
        assert (decoded.mode, photo.ColorSpace) == ("RGB", pikepdf.Name.DeviceRGB)


def test_colours_stay_the_same(compress):
    size, colour = (1600, 1200), (200, 60, 20)
    noise = Image.merge("RGB", [Image.effect_noise(size, 20)] * 3)
    picture = Image.blend(Image.new("RGB", size, colour), noise, 0.2)
    buffer = io.BytesIO()
    picture.save(buffer, "JPEG", quality=95)
    pdf, photo = photo_of(compress(make_photo_pdf(buffer.getvalue())))
    with pdf:
        after = Image.open(io.BytesIO(photo.read_raw_bytes())).resize((1, 1), Image.Resampling.BOX)
    before = picture.resize((1, 1), Image.Resampling.BOX)
    pairs = zip(before.getpixel((0, 0)), after.getpixel((0, 0)), strict=True)
    assert all(abs(a - b) <= 3 for a, b in pairs)


def test_grey_photos_stay_grey(compress):
    result = compress(make_photo_pdf(make_photo(mode="L"), space="/DeviceGray"))
    pdf, photo = photo_of(result)
    with pdf:
        assert photo.ColorSpace == pikepdf.Name.DeviceGray
        assert Image.open(io.BytesIO(photo.read_raw_bytes())).mode == "L"


def test_scans_are_not_reduced_below_a_legible_size(compress):
    size = (900, 1100)
    pdf, photo = photo_of(compress(make_photo_pdf(size=size), level="small"))
    with pdf:
        assert max(int(photo.Width), int(photo.Height)) == module.MIN_SIDE


UNUSUAL = {
    "colour-key": lambda pdf, photo: photo.__setitem__("/Mask", pikepdf.Array([0, 5] * 3)),
    "inverted": lambda pdf, photo: photo.__setitem__("/Decode", pikepdf.Array([1, 0] * 3)),
    "parameters": lambda pdf, photo: photo.__setitem__(
        "/DecodeParms", pikepdf.Dictionary(ColorTransform=0)
    ),
    "wrong-colours": lambda pdf, photo: photo.__setitem__("/ColorSpace", pikepdf.Name.DeviceCMYK),
    "wrong-size": lambda pdf, photo: photo.__setitem__("/Width", 1599),
    "damaged": lambda pdf, photo: photo.write(
        photo.read_raw_bytes()[:50_000], filter=pikepdf.Name.DCTDecode
    ),
    "not-a-jpeg": lambda pdf, photo: photo.write(
        b"\x89PNG" + bytes(range(256)) * 200, filter=pikepdf.Name.DCTDecode
    ),
    "huge": lambda pdf, photo: photo.__setitem__("/Height", 10**6),
}


@pytest.mark.parametrize("change", UNUSUAL.values(), ids=UNUSUAL.keys())
def test_unusual_photos_are_left_alone(tmp_path, monkeypatch, compress, change):
    monkeypatch.setattr(module, "MAX_FILE_RATIO", 2)
    content = edited(
        make_photo_pdf(), lambda pdf: change(pdf, pdf.pages[0].Resources.XObject.Photo)
    )
    before, old = photo_of(content)
    after, new = photo_of(compress(content))
    with before, after:
        assert new.read_raw_bytes() == old.read_raw_bytes()
        assert (new.Width, new.Height) == (old.Width, old.Height)


MALFORMED = {
    "no-width": ("/Width", None),
    "width-is-a-name": ("/Width", pikepdf.Name.x),
    "height-is-text": ("/Height", pikepdf.String("tall")),
    "no-colours": ("/ColorSpace", None),
    "colours-are-a-number": ("/ColorSpace", 5),
    "profile-is-a-number": ("/ColorSpace", pikepdf.Array([pikepdf.Name.ICCBased, 5])),
    "mask-is-a-name": ("/SMask", pikepdf.Name.x),
    "mask-is-a-number": ("/SMask", 5),
    "mask-is-a-list": ("/SMask", pikepdf.Array([])),
    "filter-is-a-number": ("/Filter", 5),
}


@pytest.mark.parametrize(("key", "value"), MALFORMED.values(), ids=MALFORMED.keys())
def test_malformed_image_is_skipped_and_the_others_are_compressed(compress, key, value):
    def add_bad_image(pdf):
        images = pdf.pages[0].Resources.XObject
        bad = pdf.make_stream(images.Photo.read_raw_bytes(), dict(images.Photo.items()))
        if value is None:
            del bad[key]
        else:
            bad[key] = value
        images.Bad = bad

    content = edited(make_photo_pdf(), add_bad_image)
    before, old = photo_of(content)
    after, new = photo_of(compress(content))
    with before, after:
        assert len(new.read_raw_bytes()) < len(old.read_raw_bytes()) / 2
        old_bad, bad = (pdf.pages[0].Resources.XObject.Bad for pdf in (before, after))
        assert bad.read_raw_bytes() == old_bad.read_raw_bytes()
        assert dict(bad.items()).keys() == dict(old_bad.items()).keys()
        assert (key in bad) == (value is not None)
        assert read_pages(content) == [(400, 0), (300, 90)]
        assert after.pages[0].Contents.read_bytes() == before.pages[0].Contents.read_bytes()


def test_transparency_masks_are_left_alone(compress):
    def add_mask(pdf):
        grey = make_photo((800, 600), "L")
        mask = pdf.make_stream(
            grey,
            Type=pikepdf.Name.XObject,
            Subtype=pikepdf.Name.Image,
            Width=800,
            Height=600,
            ColorSpace=pikepdf.Name.DeviceGray,
            BitsPerComponent=8,
            Filter=pikepdf.Name.DCTDecode,
        )
        pdf.pages[0].Resources.XObject.Photo.SMask = mask

    content = edited(make_photo_pdf(), add_mask)
    before, old = photo_of(content)
    after, new = photo_of(compress(content))
    with before, after:
        assert new.SMask.read_raw_bytes() == old.SMask.read_raw_bytes()
        assert len(new.read_raw_bytes()) < len(old.read_raw_bytes())


def test_large_photo_is_compressed(compress):
    size = (8000, 6000)
    content = make_photo_pdf(make_large_photo(size), size=size)
    result = compress(content)
    assert len(result) < len(content) / 2
    pdf, photo = photo_of(result)
    with pdf:
        decoded = Image.open(io.BytesIO(photo.read_raw_bytes()))
        decoded.load()
        assert decoded.size == (photo.Width, photo.Height) == (6000, 4500)


def two_photos(size: tuple[int, int]) -> bytes:
    return add_photo(make_photo_pdf(), make_large_photo(size), size)


def check_only_the_second_photo_was_kept(before: bytes, after: bytes) -> None:
    (old_pdf, old), (new_pdf, new) = photo_of(before), photo_of(after)
    with old_pdf, new_pdf:
        assert len(new.read_raw_bytes()) < len(old.read_raw_bytes()) / 2
        old_second, second = (pdf.pages[0].Resources.XObject.Second for pdf in (old_pdf, new_pdf))
        assert second.read_raw_bytes() == old_second.read_raw_bytes()
        assert (second.Width, second.Height) == (old_second.Width, old_second.Height)


def test_photo_with_too_many_pixels_is_left_alone(compress):
    size = (8000, 6260)
    assert size[0] * size[1] > module.MAX_IMAGE_PIXELS
    content = two_photos(size)
    check_only_the_second_photo_was_kept(content, compress(content))


@pytest.mark.parametrize("step", ["load", "resize", "save"])
def test_photo_that_does_not_fit_in_memory_is_left_alone(compress, monkeypatch, step):
    """The real limit is tested on Linux, in tests/integration/test_limits.py."""
    size = (2000, 1500)
    content = two_photos(size)
    real = getattr(Image.Image, step)

    def limited(image, *arguments, **options):
        if max(image.size) == (max(size) if step != "save" else max(size) * 0.75):
            raise MemoryError
        return real(image, *arguments, **options)

    monkeypatch.setattr(Image.Image, step, limited)
    if step == "load":
        from PIL import JpegImagePlugin

        file_load = JpegImagePlugin.JpegImageFile.load

        def limited_load(image):
            if image.size == size:
                raise MemoryError
            return file_load(image)

        monkeypatch.setattr(JpegImagePlugin.JpegImageFile, "load", limited_load)
    check_only_the_second_photo_was_kept(content, compress(content))


def test_lack_of_memory_outside_a_photo_is_a_failure(compress, monkeypatch, tmp_path):
    """Then nothing can be said about the result, so it must never look like a success."""

    def full(*_, **__):
        raise MemoryError

    monkeypatch.setattr(module, "save_pdf", full)
    with pytest.raises(MemoryError):
        compress(make_photo_pdf())
    assert not (tmp_path / "out").exists()


def test_result_that_is_not_smaller_is_refused(compress):
    with pytest.raises(ToolError, match="not_smaller"):
        compress(make_pdf())


def add_signature_field(pdf, layout: str) -> None:
    signature = pikepdf.Dictionary(
        Type=pikepdf.Name.Sig, Contents=b"signature", ByteRange=pikepdf.Array([0, 1, 2, 3])
    )
    field = pikepdf.Dictionary(FT=pikepdf.Name.Sig, T="Signature1")
    if layout == "own-object":
        field.V = pdf.make_indirect(signature)
    elif layout != "empty":
        field.V = signature
    if layout == "inside-parent":
        field = pikepdf.Dictionary(T="Parent", Kids=pikepdf.Array([field]))
    elif layout != "inside-form":
        field = pdf.make_indirect(field)
    pdf.Root.AcroForm = pikepdf.Dictionary(SigFlags=1, Fields=pikepdf.Array([field]))


@pytest.mark.parametrize("layout", ["own-object", "inside-field", "inside-form", "inside-parent"])
def test_signed_documents_are_refused_before_any_change(compress, tmp_path, monkeypatch, layout):
    content = edited(make_photo_pdf(), lambda pdf: add_signature_field(pdf, layout))
    with pikepdf.open(io.BytesIO(content)) as pdf:
        field = pdf.Root.AcroForm.Fields[0]
        field = field.Kids[0] if layout == "inside-parent" else field
        # The file really has the layout that this case is about.
        assert field.V.is_indirect == (layout == "own-object")
        assert field.is_indirect == (layout in ("own-object", "inside-field"))
    changes = []
    monkeypatch.setattr(module, "_encode_again", lambda *_: changes.append("photo"))
    monkeypatch.setattr(module, "save_pdf", lambda *_, **__: changes.append("save"))
    with pytest.raises(ToolError, match="signed_document"):
        compress(content)
    assert changes == [] and not (tmp_path / "out").exists()


def test_signature_stored_only_as_a_permission_is_refused(compress):
    def certify(pdf):
        signature = pikepdf.Dictionary(ByteRange=pikepdf.Array([0, 1, 2, 3]))
        pdf.Root.Perms = pikepdf.Dictionary(DocMDP=signature)

    with pytest.raises(ToolError, match="signed_document"):
        compress(edited(make_photo_pdf(), certify))


def test_forms_without_a_signature_are_compressed(compress):
    original = edited(make_photo_pdf(), lambda pdf: add_signature_field(pdf, "empty"))
    result = compress(original)
    assert len(result) < len(original)
    with pikepdf.open(io.BytesIO(result)) as pdf:
        assert str(pdf.Root.AcroForm.Fields[0].T) == "Signature1"


def test_form_whose_fields_form_a_loop(compress):
    def loop(pdf):
        field = pdf.make_indirect(pikepdf.Dictionary(T="Loop"))
        field.Kids = pikepdf.Array([field])
        pdf.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array([field]))

    compress(edited(make_photo_pdf(), loop))


@pytest.mark.parametrize("user_password", ["secret", ""], ids=["locked", "owner-only"])
def test_protected_files_are_refused(compress, user_password):
    encryption = pikepdf.Encryption(owner="owner", user=user_password)
    with pytest.raises(ToolError, match="password_protected"):
        compress(make_pdf((0,), encryption=encryption))


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"", "invalid_file"),
        (make_pdf(()), "invalid_file"),
        (make_pdf((0,) * 3)[:-100], "invalid_file"),
        (make_pdf((0,) * 6), "too_many_pages"),
    ],
    ids=["empty", "no-pages", "truncated", "too-many-pages"],
)
def test_unusable_files_are_refused(compress, content, code):
    with pytest.raises(ToolError, match=code):
        compress(content, max_pages=5)


@pytest.mark.parametrize("parameters", [{"level": "tiny"}, {"level": None}, {"quality": 5}])
def test_invalid_settings_are_refused(pipeline, parameters):
    uploaded = pipeline.upload().json()["data"]
    headers = {"X-Access-Token": uploaded["access_token"]}
    response = pipeline.create(uploaded["file_id"], headers, "compress-pdf", **parameters)
    assert (response.status_code, response.json()["error"]["code"]) == (422, "validation_error")
