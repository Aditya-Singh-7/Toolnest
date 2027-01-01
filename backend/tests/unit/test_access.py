"""Every endpoint against missing, wrong and other people's tokens.

The endpoints come from the application itself, so one added without protection fails here until it
is either protected or deliberately listed as public.
"""

import re

import pytest

from app.main import create_app
from tests.conftest import HEALTH_TOKEN

PUBLIC = {
    ("GET", "/api/v1/health"),
    ("POST", "/api/v1/files/upload"),
    ("POST", "/api/v1/files/uploads"),
    # Not there in production.
    ("GET", "/docs"),
    ("GET", "/docs/oauth2-redirect"),
    ("GET", "/openapi.json"),
}
DIAGNOSTICS = {
    ("GET", f"/api/v1/health/{name}")
    for name in ("database", "redis", "storage", "cleanup", "queue", "usage", "failures")
}
JOB = "/api/v1/jobs/{job_id}"
OWNED = {
    ("POST", "/api/v1/jobs"),
    ("GET", JOB),
    ("GET", f"{JOB}/download"),
    ("GET", f"{JOB}/download-link"),
    ("DELETE", JOB),
}


def endpoints(app) -> set[tuple[str, str]]:
    found = set()

    def visit(routes, prefix=""):
        for route in routes:
            # Included routers may be kept as groups of their own.
            nested = getattr(route, "original_router", None) or getattr(route, "app", None)
            inner = getattr(nested, "routes", None)
            if inner is not None and not getattr(route, "methods", None):
                context = getattr(route, "include_context", None)
                visit(
                    inner, prefix + (getattr(context, "prefix", None) or getattr(route, "path", ""))
                )
                continue
            for method in route.methods - {"HEAD"}:
                found.add((method, prefix + route.path))

    visit(app.routes)
    return found


def test_every_endpoint_is_classified(make_settings):
    app = create_app(make_settings())
    assert endpoints(app) == PUBLIC | DIAGNOSTICS | OWNED
    # The published description must agree, whatever the routes look like internally.
    described = {
        (method.upper(), path)
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    }
    assert described == {e for e in PUBLIC | DIAGNOSTICS | OWNED if e[1].startswith("/api/")}
    for name in ("database", "redis", "queue"):
        getattr(app.state, name).close()


@pytest.fixture
def jobs(pipeline):
    """A finished job of one visitor, and the token of another visitor who has a job too."""
    job_id, owner = pipeline.submit()
    pipeline.runner.run(job_id)
    _, stranger = pipeline.submit()
    with pipeline.database.transaction() as session:
        from sqlalchemy import select

        from app.db.models import Job
        from app.services.jobs import UUID

        file_id = session.scalar(select(Job.input_file_id).where(Job.id == UUID(job_id)))
    return job_id, str(file_id), owner, stranger


def ask(pipeline, method, path, job_id, file_id, headers):
    body = {"file_id": file_id, "tool": "rotate-pdf", "parameters": {"angle": 180}}
    url = re.sub(r"\{job_id\}", job_id, path)
    options = {"json": body} if method == "POST" else {}
    return pipeline.client.request(method, url, headers=headers, **options)


@pytest.mark.parametrize(("method", "path"), sorted(OWNED), ids=" ".join)
def test_files_and_jobs_belong_to_one_token(pipeline, jobs, method, path):
    job_id, file_id, owner, stranger = jobs
    header = "X-Access-Token"
    token = owner[header]
    for headers in ({}, {header: ""}, {"Authorization": f"Bearer {token}"}, {"Cookie": token}):
        assert ask(pipeline, method, path, job_id, file_id, headers).status_code == 401
    wrong = [
        stranger[header],
        token[:-1],
        token + "x",
        token.swapcase(),
        HEALTH_TOKEN,
        "' OR 1=1--",
    ]
    answers = [ask(pipeline, method, path, job_id, file_id, {header: value}) for value in wrong]
    assert {answer.status_code for answer in answers} == {404}
    assert all(set(answer.json()) == {"success", "error", "request_id"} for answer in answers)
    # Nothing was changed or removed by all that, and the owner still gets through.
    assert pipeline.status(job_id, owner)["status"] == "completed"
    answer = ask(pipeline, method, path, job_id, file_id, owner)
    if path.endswith("/download-link"):
        # Only with TRANSFER_MODE=presigned: see test_serverless.py.
        assert answer.json()["error"]["code"] == "not_available"
    else:
        assert answer.status_code in (200, 202, 204)


@pytest.mark.parametrize(("method", "path"), sorted(DIAGNOSTICS), ids=" ".join)
def test_diagnostics_refuse_access_tokens(pipeline, jobs, method, path):
    token = jobs[2]["X-Access-Token"]
    for headers in ({}, {"X-Access-Token": HEALTH_TOKEN}, {"X-Health-Token": token}):
        assert pipeline.client.request(method, path, headers=headers).status_code == 401
