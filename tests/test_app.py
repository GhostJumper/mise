import pytest
from fastapi.testclient import TestClient

from tab_recipe.app import create_app
from tab_recipe.llm import Conversion, Usage
from tab_recipe.models import Recipe
from tab_recipe.storage import Store

from .factories import pancakes

USAGE = Usage(model="fake-sonnet", model_name="Fake Sonnet", input_tokens=4000, output_tokens=500,
              premium_requests=1.0, calls=1)


class FakeParser:
    def __init__(self):
        self.calls = []

    async def parse(self, text, model=None):
        self.calls.append(("parse", text))
        return Conversion(pancakes(), USAGE)

    async def regenerate(self, text, previous, feedback, model=None):
        self.calls.append(("regenerate", feedback, previous.title))
        r = pancakes()
        r.title = "Pfannkuchen (korrigiert)"
        return Conversion(r, None)

    async def list_models(self):
        return ["fake-model"]

    async def close(self):
        pass


@pytest.fixture
def client():
    parser = FakeParser()
    with TestClient(create_app(parser=parser, store=Store(":memory:"))) as c:
        c.parser = parser
        yield c


SOURCE = "Pancakes\n1 1/2 cups flour, 2 tbsp sugar … cook at 350°F until golden."


def test_convert_render_and_overview(client):
    rid = client.post("/api/recipes", json={"text": SOURCE}).json()["id"]
    html = client.get(f"/api/recipes/{rid}/render", params={"theme": "midnight"}).text
    assert 'class="rgf rgf--midnight"' in html
    assert "190 g" in html  # 1.5 cups flour
    assert "300 ml" in html  # 1.25 cups milk
    assert "175 °C" in html and "°F" not in html
    assert "Wartezeit" in html  # passive rest step
    assert "Geräte" in html and "Rührschüssel" in html and "Herd" in html
    assert "29–34 Min." in html


def test_servings_scaling(client):
    rid = client.post("/api/recipes", json={"text": SOURCE}).json()["id"]
    html = client.get(f"/api/recipes/{rid}/render", params={"servings": 8}).text
    assert "<b>8</b> Portionen" in html
    assert "380 g" in html  # 3 cups flour


def test_shopping_list_aggregates_scales_and_separates_preparations(client):
    rid = client.post("/api/recipes", json={"text": SOURCE}).json()["id"]
    recipe = client.get(f"/api/recipes/{rid}").json()["recipe"]
    recipe["ingredients"].append({**recipe["ingredients"][0], "id": "i7", "amount": 0.5})
    recipe["ingredients"].append({
        **recipe["ingredients"][0], "id": "i8", "name": "Pico de Gallo", "amount": 100,
        "unit": "g", "is_preparation": True,
    })
    client.put(f"/api/recipes/{rid}", json=recipe)

    result = client.get(f"/api/recipes/{rid}/shopping-list", params={"servings": 8}).text

    assert result.startswith("EINKAUFEN\n")
    assert "500 g Weizenmehl" in result
    assert "380 g Weizenmehl" not in result
    assert "VORHER SELBST ZUBEREITEN\n- 200 g Pico de Gallo" in result


def test_regenerate_creates_new_version_with_feedback(client):
    rid = client.post("/api/recipes", json={"text": SOURCE}).json()["id"]
    res = client.post(f"/api/recipes/{rid}/regenerate", json={"feedback": "Mehr Mehl", "model": "gpt-x"}).json()
    assert res["version"] == 2
    assert client.parser.calls[-1] == ("regenerate", "Mehr Mehl", "Pfannkuchen")
    data = client.get(f"/api/recipes/{rid}").json()
    assert [v["origin"] for v in data["versions"]] == ["parse", "regenerate"]
    # Actual model from usage wins over the requested one; no usage → requested model is kept.
    assert [v["model"] for v in data["versions"]] == ["fake-sonnet", "gpt-x"]
    assert data["versions"][0]["usage"]["output_tokens"] == 500
    assert data["versions"][1]["usage"] is None
    assert data["recipe"]["title"] == "Pfannkuchen (korrigiert)"
    old = client.get(f"/api/recipes/{rid}", params={"version": 1}).json()
    assert old["recipe"]["title"] == "Pfannkuchen"


def test_manual_edit_validates(client):
    rid = client.post("/api/recipes", json={"text": SOURCE}).json()["id"]
    doc = client.get(f"/api/recipes/{rid}").json()["recipe"]
    doc["ingredients"][0]["amount"] = 3
    doc["ingredients"][0].pop("is_preparation")
    assert client.put(f"/api/recipes/{rid}", json=doc).json()["version"] == 2
    assert "380 g" in client.get(f"/api/recipes/{rid}/render").text
    assert client.put(f"/api/recipes/{rid}", json={"title": "x"}).status_code == 422


def test_export_is_standalone(client):
    rid = client.post("/api/recipes", json={"text": SOURCE}).json()["id"]
    res = client.get(f"/api/recipes/{rid}/export", params={"theme": "classic"})
    assert res.headers["content-disposition"] == 'attachment; filename="pfannkuchen.html"'
    assert "data:font/woff2;base64," in res.text and "--rgf-tint-4" in res.text


def test_rejects_short_text_and_non_recipes(client):
    assert client.post("/api/recipes", json={"text": "hi"}).status_code == 422

    async def empty(text, model=None):
        return Conversion(Recipe(title="x", servings=None, servings_label=None, ingredients=[], steps=[],
                                 equipment=[], notes=[]))

    client.parser.parse = empty
    assert client.post("/api/recipes", json={"text": "Das ist kein Rezept, nur ein Text."}).status_code == 422
