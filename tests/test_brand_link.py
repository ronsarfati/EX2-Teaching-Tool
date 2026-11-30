"""The HereOrNot brand link leads to the lecturer dashboard when logged in, else to the student menu."""
import re

import pytest

BRAND = re.compile(r'<a class="cp-brand" href="([^"]*)"')


def _brand_href(client, path: str) -> str:
    """Return the href of the single brand link rendered on the page at `path`."""
    response = client.get(path)
    assert response.status_code == 200
    hrefs = BRAND.findall(response.get_data(as_text=True))
    assert len(hrefs) == 1
    return hrefs[0]


@pytest.mark.parametrize("path", ["/", "/comments"])
def test_brand_goes_to_student_menu_when_not_logged(client, path):
    assert _brand_href(client, path) == "/"


@pytest.mark.parametrize("path", ["/lecturer", "/lecturer/polls", "/lecturer/projector", "/"])
def test_brand_goes_to_dashboard_when_logged(client, path):
    client.post("/lecturer/login", data={"pin": "1234"})
    assert _brand_href(client, path) == "/lecturer"


def test_brand_labels_are_accessible(client):
    assert 'aria-label="HereOrNot - home"' in client.get("/").get_data(as_text=True)
    client.post("/lecturer/login", data={"pin": "1234"})
    assert 'aria-label="HereOrNot - dashboard"' in client.get("/lecturer").get_data(as_text=True)
