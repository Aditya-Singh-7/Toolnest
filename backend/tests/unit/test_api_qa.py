"""What a visitor gets for unusual or hostile requests, and for documents that a tool refuses.

The tools' own tests check what happens inside a document. These go through the whole API.
"""

import io
import json
from datetime import timedelta

import pikepdf
import pytest
from sqlalchemy import func, select, update

from app.db.models import Job, StoredFile, utcnow
from app.services.failures import FAILURE_MESSAGES
from tests.pipeline_cases import expire_files
from tests.support import make_pdf, make_photo_pdf, read_pages
from tests.unit.test_compress_pdf import add_signature_field, edited

UPLOAD, JOBS = "/api/v1/files/upload", "/api/v1/jobs"
# Far more than any honest mistake in a request needs to be explained.
MAX_ERROR_BYTES = 10_000
TOOLS = {
    "rotate-pdf": {"angle": 90},
    "compress-pdf": {"level": "balanced"},
    "extract-pdf-pages": {"pages": "1"},
    "delete-pdf-pages": {"pages": "1"},
}
every_tool = pytest.mark.parametrize("tool", TOOLS)


@pytest.fixture
def upload(pipeline):
    """An uploaded file: its ID and the headers that give access to it."""
    data = pipeline.upload(make_pdf((0, 0, 0))).json()["data"]
    return data["file_id"], {"X-Access-Token": data["access_token"]}


def count(pipeline, model) -> int:
    with pipeline.database.transaction() as session:
        return session.scalar(select(func.count()).select_from(model))


def check_error(response, *statuses: int) -> dict:
    """A client error in the usual envelope that reveals nothing about the inside."""
    assert response.status_code in statuses, response.text[:500]
    body = response.json()
    assert set(body) == {"success", "error", "request_id"}
    assert body["success"] is False
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["request_id"] == response.headers["X-Request-ID"]
    for secret in ("Traceback", "sqlalchemy", "pikepdf", "site-packages", "app/", "app\\"):
        assert secret not in response.text
    return body["error"]


def raw_job(file_id: str, parameters: str, tool: str = "rotate-pdf") -> str:
    return f'{{"file_id": "{file_id}", "tool": "{tool}", "parameters": {parameters}}}'


# --- Hostile and malformed job requests ---


@pytest.mark.parametrize(
    "parameters",
    [
        '{"angle": NaN}',
        '{"angle": Infinity}',
        '{"angle": true}',
        '{"angle": [90]}',
        '{"angle": {"$gt": 0}}',
        '{"angle": -90}',
        '{"angle": 0}',
        '{"angle": 360}',
        '{"angle": 1e400}',
        '{"angle": %s}' % ("9" * 5000),
        '{"angle": 90, "pages": 1}',
        '{"angle": 90, "pages": ["1"]}',
        '{"angle": 90, "pages": "1\\u0000"}',
        '{"angle": 90, "pages": "\\ud800"}',
        '{"angle": 90, "pages": "\\u0661"}',
        '{"angle": 90, "pages": "-1"}',
        '{"angle": 90, "pages": "1-2-3"}',
        '{"angle": 90, "pages": "1,,2"}',
        '{"angle": 90, "pages": "1,"}',
        '{"angle": 90, "pages": "1234567"}',
        '{"angle": 90, "pages": "1; DROP TABLE jobs"}',
        '{"angle": 90, "__proto__": {}}',
        '{"angle": 90, "\\ud800": 1}',
        '{"angle": 90, "source": "/etc/passwd"}',
        "null",
        "[]",
        '"angle"',
        "[" * 200_000,
        '{"angle": ' + "[" * 100_000 + "]" * 100_000 + "}",
    ],
    ids=lambda value: value[:30].encode("ascii", "backslashreplace").decode(),
)
def test_hostile_parameters_are_refused(pipeline, upload, read_logs, parameters):
    file_id, headers = upload
    response = pipeline.client.post(
        JOBS,
        content=raw_job(file_id, parameters),
        headers=headers | {"Content-Type": "application/json"},
    )
    check_error(response, 400, 422)
    assert count(pipeline, Job) == 0
    assert not [entry for entry in read_logs() if entry["level"] == "ERROR"]


@pytest.mark.parametrize(
    ("body", "content_type"),
    [
        (b"", "application/json"),
        (b"{", "application/json"),
        (b"[]", "application/json"),
        (b"null", "application/json"),
        (b"\xff\xfe\x00", "application/json"),
        (b'{"tool": "\xff"}', "application/json"),
        (b"{}", "application/json; charset=nonsense"),
        (b"file_id=1&tool=rotate-pdf", "application/x-www-form-urlencoded"),
        (b"--x\r\n\r\n--x--", "multipart/form-data; boundary=x"),
        (b"<job/>", "application/xml"),
        (b"{}", "text/plain"),
    ],
)
def test_malformed_bodies_are_refused(pipeline, upload, read_logs, body, content_type):
    headers = upload[1] | {"Content-Type": content_type}
    response = pipeline.client.post(JOBS, content=body, headers=headers)
    check_error(response, 400, 415, 422)
    assert not [entry for entry in read_logs() if entry["level"] == "ERROR"]


def test_valid_job_with_the_wrong_content_type_is_refused(pipeline, upload):
    """A web page of someone else may send text/plain without asking the browser's permission."""
    file_id, headers = upload
    body = raw_job(file_id, '{"angle": 90}')
    for content_type in ("text/plain", "application/x-www-form-urlencoded"):
        response = pipeline.client.post(
            JOBS, content=body, headers=headers | {"Content-Type": content_type}
        )
        check_error(response, 415, 422)
    assert count(pipeline, Job) == 0


@pytest.mark.parametrize("field", ["status", "input_file_id", "retry_count", "expires_at"])
def test_job_requests_cannot_set_other_fields(pipeline, upload, field):
    file_id, headers = upload
    body = {"file_id": file_id, "tool": "rotate-pdf", "parameters": {"angle": 90}, field: "1"}
    error = check_error(pipeline.client.post(JOBS, json=body, headers=headers), 422)
    assert error["details"][0]["field"] == f"body.{field}"
    assert count(pipeline, Job) == 0


@pytest.mark.parametrize(
    "tool", ["", "ROTATE-PDF", "rotate-pdf ", "rotate_pdf", "__class__", "\x00", "x" * 51, None, 1]
)
def test_only_exact_tool_names_are_accepted(pipeline, upload, tool):
    file_id, headers = upload
    body = {"file_id": file_id, "tool": tool, "parameters": {"angle": 90}}
    check_error(pipeline.client.post(JOBS, json=body, headers=headers), 422)
    assert count(pipeline, Job) == 0


@pytest.mark.parametrize("job_id", ["1", "nope", "%00", "' OR 1=1--", "0" * 5000])
@pytest.mark.parametrize(("method", "suffix"), [("GET", ""), ("GET", "/download"), ("DELETE", "")])
def test_malformed_job_ids_are_refused(pipeline, upload, job_id, method, suffix):
    response = pipeline.client.request(method, f"{JOBS}/{job_id}{suffix}", headers=upload[1])
    check_error(response, 404, 422)


@pytest.mark.parametrize("token", ["any-token", "x" * 7000, "' OR 1=1--"])
def test_made_up_tokens_give_no_access(pipeline, upload, token):
    file_id, _ = upload
    response = pipeline.create(file_id, {"X-Access-Token": token})
    assert check_error(response, 404)["code"] == "not_found"
    assert count(pipeline, Job) == 0


@pytest.mark.parametrize(
    "names",
    [[f"k{number}" for number in range(20_000)], ["k" * 200_000]],
    ids=["many-names", "long-name"],
)
@pytest.mark.parametrize("place", ["parameters", "request"])
def test_validation_errors_stay_small(pipeline, upload, names, place):
    """A small request must not produce a large answer, and rejected input is not sent back.

    The token is not a valid one: the parameters are checked before it is.
    """
    extra = dict.fromkeys(names, 1)
    body = {"file_id": upload[0], "tool": "rotate-pdf", "parameters": {"angle": 90}}
    (body["parameters"] if place == "parameters" else body).update(extra)
    response = pipeline.client.post(JOBS, json=body, headers={"X-Access-Token": "made-up"})
    check_error(response, 400, 422)
    size, sent = len(response.content), len(json.dumps(body))
    assert size <= MAX_ERROR_BYTES, f"{sent} bytes sent, {size} bytes returned"


# --- Uploads that are not what they claim to be ---


@pytest.mark.parametrize(
    ("name", "content", "mime", "status", "code"),
    [
        ("a.pdf", b"MZ\x90\x00 program startxref", "application/pdf", 415, "unsupported_file_type"),
        ("a.pdf", b"PK\x03\x04 archive startxref", "application/pdf", 415, "unsupported_file_type"),
        ("a.pdf", b"<script>startxref", "application/pdf", 415, "unsupported_file_type"),
        ("a.pdf", b" " + make_pdf(), "application/pdf", 415, "unsupported_file_type"),
        ("a.exe", make_pdf(), "application/pdf", 415, "unsupported_file_type"),
        ("a.pdf.exe", make_pdf(), "application/pdf", 415, "unsupported_file_type"),
        ("pdf", make_pdf(), "application/pdf", 415, "unsupported_file_type"),
        ("a.pdf", make_pdf(), "text/html", 415, "unsupported_file_type"),
        ("a.pdf", make_pdf(), "image/svg+xml", 415, "unsupported_file_type"),
        ("a.pdf", b"", "application/pdf", 422, "empty_file"),
        ("a.pdf", b"%PDF-1.7", "application/pdf", 422, "damaged_file"),
        ("a.pdf", make_pdf() + b"\0" * 3000, "application/pdf", 422, "damaged_file"),
    ],
    ids=[
        "program",
        "archive",
        "script",
        "shifted-start",
        "exe-name",
        "double-extension",
        "no-extension",
        "html-type",
        "svg-type",
        "empty",
        "only-a-header",
        "padded-end",
    ],
)
def test_refused_uploads_are_not_stored(pipeline, name, content, mime, status, code):
    assert check_error(pipeline.upload(content, name, mime), status)["code"] == code
    assert count(pipeline, StoredFile) == 0
    assert not [p for p in pipeline.settings.local_storage_dir.rglob("*") if p.is_file()]


@pytest.mark.parametrize(
    "request_parts",
    [
        {"files": {"other": ("a.pdf", make_pdf(), "application/pdf")}},
        {"data": {"file": "text"}},
        {"json": {"file": "text"}},
        {"content": make_pdf(), "headers": {"Content-Type": "application/pdf"}},
        {"content": b"--x\r\nbroken", "headers": {"Content-Type": "multipart/form-data"}},
        {"content": b"x", "headers": {"Content-Type": "multipart/form-data; boundary=x"}},
    ],
    ids=["wrong-field", "text-field", "json", "bare-file", "no-boundary", "broken-parts"],
)
def test_malformed_upload_requests_are_refused(pipeline, read_logs, request_parts):
    check_error(pipeline.client.post(UPLOAD, **request_parts), 400, 415, 422)
    assert count(pipeline, StoredFile) == 0
    assert not [entry for entry in read_logs() if entry["level"] == "ERROR"]


# --- Documents that a tool refuses, seen from outside ---


def run(pipeline, content: bytes, tool: str) -> tuple[dict, str, dict]:
    job_id, headers = pipeline.submit(content, tool, **TOOLS[tool])
    pipeline.runner.run(job_id)
    return pipeline.status(job_id, headers), job_id, headers


def check_refused(pipeline, content: bytes, tool: str, code: str) -> None:
    job, job_id, headers = run(pipeline, content, tool)
    assert job["status"] == "failed"
    assert job["error"] == {"code": code, "message": FAILURE_MESSAGES[code]}
    assert job["output_size_bytes"] is None
    error = check_error(pipeline.download(job_id, headers), 409)
    assert error["code"] == "job_not_completed"
    with pipeline.database.transaction() as session:
        assert session.scalar(select(Job.retry_count)) == 0
    assert count(pipeline, StoredFile) == 1, "only the upload"
    assert list(pipeline.settings.work_dir.iterdir()) == []


def signed(content: bytes) -> bytes:
    return edited(content, lambda pdf: add_signature_field(pdf, "own-object"))


@every_tool
@pytest.mark.parametrize("user_password", ["secret", ""], ids=["locked", "owner-only"])
def test_protected_documents(pipeline, tool, user_password):
    encryption = pikepdf.Encryption(owner="owner", user=user_password)
    content = make_pdf((0, 0), encryption=encryption)
    check_refused(pipeline, content, tool, "password_protected")


@every_tool
def test_documents_with_too_many_pages(make_pipeline, tool):
    with make_pipeline(max_pdf_pages=3) as pipeline:
        check_refused(pipeline, make_pdf((0,) * 4), tool, "too_many_pages")


@pytest.mark.parametrize("tool", ["rotate-pdf", "compress-pdf"])
def test_signed_documents_are_not_changed(pipeline, tool):
    check_refused(pipeline, signed(make_photo_pdf()), tool, "signed_document")


@pytest.mark.parametrize("tool", ["extract-pdf-pages", "delete-pdf-pages"])
def test_new_documents_do_not_claim_the_old_signature(pipeline, tool):
    original = signed(make_pdf((0, 0)))
    assert b"ByteRange" in unpacked(original)
    job, job_id, headers = run(pipeline, original, tool)
    assert (job["status"], job["error"]) == ("completed", None)
    result = pipeline.download(job_id, headers).content
    assert read_pages(result) == [(100 if tool == "extract-pdf-pages" else 101, 0)]
    assert b"ByteRange" not in unpacked(result)


def unpacked(content: bytes) -> bytes:
    """Every object of a document, unpacked."""
    with pikepdf.open(io.BytesIO(content)) as pdf:
        return b"".join(
            item.unparse(resolved=True)
            for item in pdf.objects
            if isinstance(item, pikepdf.Object) and not isinstance(item, pikepdf.Stream)
        )


@every_tool
def test_result_that_is_too_large(make_pipeline, monkeypatch, tool):
    from app.worker import runner

    def large(settings, tool, parameters, source, target, cancelled):
        target.write_bytes(b"%PDF-" + b"x" * settings.max_output_bytes)

    monkeypatch.setattr(runner, "run_tool", large)
    with make_pipeline(max_output_bytes=1024) as pipeline:
        check_refused(pipeline, make_pdf((0, 0)), tool, "output_too_large")


def test_job_that_expires_while_it_waits(pipeline):
    job_id, headers = pipeline.submit()
    with pipeline.database.transaction() as session:
        session.execute(update(Job).values(expires_at=utcnow() - timedelta(seconds=1)))
    expire_files(pipeline)
    assert pipeline.cleaner.run().jobs_expired == 1
    with pipeline.database.transaction() as session:
        assert session.execute(select(Job.status, Job.error_code)).one() == ("failed", "expired")
    # A late message must not bring it back.
    pipeline.runner.run(job_id)
    for path in ("", "/download"):
        check_error(pipeline.client.get(f"{JOBS}/{job_id}{path}", headers=headers), 404)


# --- Validation errors: what is kept and what is cut ---


def test_validation_errors_stay_small_when_escaped(pipeline, upload):
    """In JSON, a control character takes six bytes."""
    names = {"\x01" * 200 + str(number): 1 for number in range(100)}
    response = pipeline.create(upload[0], {"X-Access-Token": "made-up"}, **names)
    details = check_error(response, 422)["details"]
    assert len(details) == 20
    assert len(response.content) <= MAX_ERROR_BYTES


def test_ordinary_validation_errors_are_complete(pipeline, upload):
    response = pipeline.create(*upload, angle=45, pages="x", unknown=1)
    fields = [detail["field"] for detail in check_error(response, 422)["details"]]
    assert fields == [f"body.parameters.{name}" for name in ("angle", "pages", "unknown")]


@pytest.mark.parametrize(("length", "shortened"), [(48, False), (49, True)])
def test_long_field_names_are_cut_visibly(pipeline, upload, length, shortened):
    name = "k" * length
    detail = check_error(pipeline.create(*upload, **{name: 1}), 422)["details"][0]
    full = f"body.parameters.{name}"
    assert detail["field"] == (full[:61] + "..." if shortened else full)
    assert len(detail["field"]) == 64


# --- Boundaries ---


def finish(pipeline, content: bytes, tool: str, **parameters: object) -> tuple[dict, bytes]:
    """Run a job that must succeed. Returns its final status and the result."""
    job_id, headers = pipeline.submit(content, tool, **parameters)
    pipeline.runner.run(job_id)
    job = pipeline.status(job_id, headers)
    assert (job["status"], job["progress"], job["error"]) == ("completed", 100, None)
    result = pipeline.download(job_id, headers)
    assert result.status_code == 200
    assert job["output_size_bytes"] == len(result.content)
    return job, result.content


@pytest.mark.parametrize(
    ("tool", "parameters", "left"),
    [
        ("rotate-pdf", {"angle": 90}, 500),
        ("extract-pdf-pages", {"pages": "500"}, 1),
        ("delete-pdf-pages", {"pages": "2-500"}, 1),
    ],
)
def test_the_default_page_limit_is_exact(pipeline, tool, parameters, left):
    assert pipeline.settings.max_pdf_pages == 500
    _, result = finish(pipeline, make_pdf((0,) * 500), tool, **parameters)
    assert len(read_pages(result)) == left
    job_id, headers = pipeline.submit(make_pdf((0,) * 501), tool, **parameters)
    pipeline.runner.run(job_id)
    assert pipeline.status(job_id, headers)["error"]["code"] == "too_many_pages"


@pytest.mark.parametrize(("last", "status"), [("01", 202), ("001", 422)])
def test_length_of_a_page_selection(pipeline, upload, last, status):
    pages = "1," * 1999 + last
    assert len(pages) == (4000 if status == 202 else 4001)
    response = pipeline.create(*upload, "extract-pdf-pages", pages=pages)
    assert response.status_code == status


@pytest.mark.parametrize(
    ("pages", "chosen"),
    [
        ("1", [1]),
        ("4", [4]),
        ("1-1", [1]),
        ("4, 1", [1, 4]),
        ("2,2,2", [2]),
        ("1-3,2-3", [1, 2, 3]),
        (" 1 - 2 , 4 ", [1, 2, 4]),
        ("\t3\n", [3]),
        ("000001-000002", [1, 2]),
    ],
    ids=repr,
)
def test_ways_to_write_a_page_selection(pipeline, pages, chosen):
    content, everything = make_pdf((0,) * 4), {1, 2, 3, 4}
    _, extracted = finish(pipeline, content, "extract-pdf-pages", pages=pages)
    assert [width - 99 for width, _ in read_pages(extracted)] == chosen
    _, trimmed = finish(pipeline, content, "delete-pdf-pages", pages=pages)
    assert [width - 99 for width, _ in read_pages(trimmed)] == sorted(everything - set(chosen))
    _, rotated = finish(pipeline, content, "rotate-pdf", angle=180, pages=pages)
    assert [i for i, (_, angle) in enumerate(read_pages(rotated), 1) if angle == 180] == chosen


@every_tool
def test_document_with_one_page(pipeline, tool):
    if tool == "delete-pdf-pages":
        check_refused(pipeline, make_pdf(), tool, "no_pages_left")
    elif tool == "compress-pdf":
        check_refused(pipeline, make_pdf(), tool, "not_smaller")
    else:
        _, result = finish(pipeline, make_pdf(), tool, **TOOLS[tool])
        assert read_pages(result) == [(100, 90 if tool == "rotate-pdf" else 0)]


@pytest.mark.parametrize("pages", ["0", "0-1", "5", "4-5", "3-2", "999999"])
@pytest.mark.parametrize("tool", ["rotate-pdf", "extract-pdf-pages", "delete-pdf-pages"])
def test_pages_outside_the_document(pipeline, tool, pages):
    parameters = TOOLS[tool] | {"pages": pages}
    job_id, headers = pipeline.submit(make_pdf((0,) * 4), tool, **parameters)
    pipeline.runner.run(job_id)
    assert pipeline.status(job_id, headers)["error"]["code"] == "invalid_pages"


# --- Every setting, and the life of an upload ---


@pytest.mark.parametrize("angle", [90, 180, 270])
def test_every_angle(pipeline, angle):
    _, result = finish(pipeline, make_pdf((0, 90, 270)), "rotate-pdf", angle=angle)
    assert [turned for _, turned in read_pages(result)] == [
        (start + angle) % 360 for start in (0, 90, 270)
    ]


def test_every_compression_level(pipeline):
    content = make_photo_pdf()
    sizes = {}
    for level in ("quality", "balanced", "small"):
        job, result = finish(pipeline, content, "compress-pdf", level=level)
        assert read_pages(result) == read_pages(content)
        sizes[level] = job["output_size_bytes"]
    assert len(content) > sizes["quality"] > sizes["balanced"] > sizes["small"]


@pytest.mark.parametrize(
    ("tool", "short", "full"),
    [
        ("rotate-pdf", {"angle": 90}, {"angle": 90, "pages": None}),
        ("compress-pdf", {}, {"level": "balanced"}),
    ],
)
def test_defaults_may_be_left_out_or_written_out(pipeline, upload, tool, short, full):
    first, second = (pipeline.create(*upload, tool, **values) for values in (short, full))
    assert (first.status_code, second.status_code) == (202, 200)
    assert first.json()["data"]["job_id"] == second.json()["data"]["job_id"]


def test_every_tool_on_one_upload(pipeline):
    data = pipeline.upload(make_photo_pdf()).json()["data"]
    file_id, headers = data["file_id"], {"X-Access-Token": data["access_token"]}
    waiting, results = [], {}
    for tool, parameters in TOOLS.items():
        response = pipeline.create(file_id, headers, tool, **parameters)
        if response.status_code == 429:
            # Three unfinished jobs are allowed by default. A finished one makes room.
            assert len(waiting) == 3
            pipeline.runner.run(waiting[0][1])
            response = pipeline.create(file_id, headers, tool, **parameters)
        assert response.status_code == 202
        waiting.append((tool, response.json()["data"]["job_id"]))
    for tool, job_id in waiting:
        pipeline.runner.run(job_id)
        assert pipeline.status(job_id, headers)["status"] == "completed"
        results[tool] = read_pages(pipeline.download(job_id, headers).content)
    assert results == {
        "rotate-pdf": [(400, 90), (300, 180)],
        "compress-pdf": [(400, 0), (300, 90)],
        "extract-pdf-pages": [(400, 0)],
        "delete-pdf-pages": [(300, 90)],
    }


def test_expired_upload_accepts_no_job(pipeline, upload):
    expire_files(pipeline)
    assert check_error(pipeline.create(*upload), 404)["code"] == "not_found"
    assert count(pipeline, Job) == 0


def test_deleting_one_job_keeps_the_upload_for_another(pipeline, upload):
    file_id, headers = upload
    first, second = (
        pipeline.create(file_id, headers, angle=angle).json()["data"]["job_id"]
        for angle in (90, 180)
    )
    assert pipeline.client.delete(f"{JOBS}/{first}", headers=headers).status_code == 204
    pipeline.cleaner.run()
    pipeline.runner.run(second)
    assert pipeline.status(second, headers)["status"] == "completed"


# --- The published description ---


def answers(pipeline, file_id: str, headers: dict) -> dict[str, tuple[str, str, object]]:
    """One real answer for each case: method, path in the description, response."""
    client, typed = pipeline.client, headers | {"Content-Type": "application/json"}
    created = pipeline.create(file_id, headers)
    job = f"{JOBS}/{created.json()['data']['job_id']}"
    one, missing = f"{JOBS}/{{job_id}}", f"{JOBS}/00000000-0000-0000-0000-000000000000"
    form = {"Content-Type": "multipart/form-data"}
    return {
        "upload": ("post", UPLOAD, pipeline.upload()),
        "upload-wrong-type": ("post", UPLOAD, pipeline.upload(name="a.exe")),
        "upload-without-file": ("post", UPLOAD, client.post(UPLOAD)),
        "upload-broken-form": ("post", UPLOAD, client.post(UPLOAD, content=b"x", headers=form)),
        "job-created": ("post", JOBS, created),
        "job-repeated": ("post", JOBS, pipeline.create(file_id, headers)),
        "job-without-token": ("post", JOBS, pipeline.create(file_id, {})),
        "job-wrong-token": ("post", JOBS, pipeline.create(file_id, {"X-Access-Token": "x"})),
        "job-invalid": ("post", JOBS, pipeline.create(file_id, headers, angle=1)),
        "job-bad-json": ("post", JOBS, client.post(JOBS, content=b"\xff", headers=typed)),
        "job-too-long": (
            "post",
            JOBS,
            client.post(JOBS, content=b" " * (2**20 + 1), headers=typed),
        ),
        "status": ("get", one, client.get(job, headers=headers)),
        "status-missing": ("get", one, client.get(missing, headers=headers)),
        "status-bad-id": ("get", one, client.get(f"{JOBS}/x", headers=headers)),
        "download-early": (
            "get",
            f"{one}/download",
            client.get(f"{job}/download", headers=headers),
        ),
        "delete": ("delete", one, client.delete(job, headers=headers)),
    }


CASES = [
    "upload",
    "upload-wrong-type",
    "upload-without-file",
    "upload-broken-form",
    "job-created",
    "job-repeated",
    "job-without-token",
    "job-wrong-token",
    "job-invalid",
    "job-bad-json",
    "job-too-long",
    "status",
    "status-missing",
    "status-bad-id",
    "download-early",
    "delete",
]


@pytest.mark.parametrize("case", CASES)
def test_answers_match_the_published_description(pipeline, upload, case):
    method, path, response = answers(pipeline, *upload)[case]
    description = pipeline.app.openapi()
    documented = description["paths"][path][method]["responses"]
    status = str(response.status_code)
    assert status in documented, f"{status} is not among {sorted(documented)}"
    if status == "204":
        assert response.content == b""
        return
    schema = documented[status]["content"]["application/json"]["schema"]["$ref"].split("/")[-1]
    if response.status_code >= 400:
        assert schema == "ErrorResponse"
        check_error(response, response.status_code)
    else:
        properties = description["components"]["schemas"][schema]["properties"]
        assert set(response.json()) == set(properties)
        data = properties["data"]["$ref"].split("/")[-1]
        fields = description["components"]["schemas"][data]["properties"]
        assert set(response.json()["data"]) == set(fields)
