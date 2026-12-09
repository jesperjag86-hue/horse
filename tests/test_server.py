from fastapi.testclient import TestClient

from dummy_data.renewals import renewal_specs
from main import build_graph
from pipeline.app import AppSettings
from pipeline.llm import RateLimiter
from pipeline.server import create_app
from tests.conftest import get_config


def client() -> TestClient:
    return TestClient(create_app(build_graph, get_config(), AppSettings(), limiter=RateLimiter(0)))


def test_post_two_policies_and_get_the_comparison(mock_llm):
    spec = renewal_specs()[0]
    r = client().post("/comparisons", files={"old": (spec.old_name, spec.old_pdf(), "application/pdf"),
                                             "new": (spec.new_name, spec.new_pdf(), "application/pdf")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok" and body["comparison"]["values"]["policy_number"] == spec.pair
    assert body["comparison"]["old_name"] == spec.old_name and set(body["steps"]) == {"parse", "compare", "check"}
    assert len(body["settings"]["hash"]) == 16


def test_the_order_decides_without_field_names(mock_llm):
    spec = renewal_specs()[0]
    r = client().post("/comparisons", files=[("files", (spec.old_name, spec.old_pdf(), "application/pdf")),
                                             ("files", (spec.new_name, spec.new_pdf(), "application/pdf"))])
    assert r.status_code == 200 and r.json()["comparison"]["new_name"] == spec.new_name


def test_refuses_one_pdf_and_non_pdfs():
    spec = renewal_specs()[0]
    c = client()
    assert c.post("/comparisons", files={"old": ("a.pdf", spec.old_pdf(), "application/pdf")}).status_code == 400
    bad = c.post("/comparisons", files={"old": ("a.pdf", b"hello", "application/pdf"),
                                        "new": ("b.pdf", spec.new_pdf(), "application/pdf")})
    assert bad.status_code == 400 and "not a PDF" in bad.json()["detail"]
    assert c.get("/health").json() == {"status": "ok"}
