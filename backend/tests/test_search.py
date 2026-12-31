"""Buy searches sales, rent searches rentals, and the reply is written from the results."""
import pytest

from app import search
from test_chat import model, new_session, say, text, tool_call  # noqa: F401  (model is a fixture)


@pytest.mark.parametrize("message, titles, listing_type", [
    ("Show me homes to buy under 1 million", ["Business Bay Investor Studio"], "sale"),
    ("buy in JVC", ["Four-Bed Townhouse in JVC"], "sale"),
    ("rent under 80,000", ["Marina View Studio", "JVC Garden One-Bed"], "rent"),
    ("2 bedroom to buy in Downtown", ["Downtown Skyline Two-Bed"], "sale"),
])
def test_search_replies_come_from_the_results(client, model, message, titles, listing_type):
    body = say(client, new_session(client), message).json()
    assert [p["title"] for p in body["properties"]] == titles
    assert all(p["listing_type"] == listing_type for p in body["properties"])
    assert body["reply"].startswith(f"I found {len(titles)}") and all(t in body["reply"] for t in titles)


def test_buy_under_a_million_after_a_cancelled_viewing(client, model):
    sid = new_session(client)
    say(client, sid, "Book a viewing for Marina View Studio")
    say(client, sid, "cancel")
    body = say(client, sid, "Show me homes to buy under 1 million").json()
    assert [p["title"] for p in body["properties"]] == ["Business Bay Investor Studio"]


@pytest.mark.parametrize("words", ["under 1 million", "under 1M", "under 1,000,000", "under a million"])
def test_a_million_is_written_many_ways(words):
    assert search.stated(f"homes to purchase {words}") == {"listing_type": "sale", "max_price": 1_000_000}


def test_no_match_for_a_buyer_never_shows_rentals(client, model):
    body = say(client, new_session(client), "Show me homes to buy under 100,000").json()
    assert body["reply"].startswith("I couldn't find an exact match.")
    assert body["properties"] and all(p["listing_type"] == "sale" for p in body["properties"])


def test_model_search_is_corrected_and_its_claims_are_not_used(client, model):
    model.replies = [tool_call(max_price=1_000_000), text("All listings in the database are rentals.")]
    body = say(client, new_session(client), "Something I could purchase, what have you got?").json()
    assert "database" not in body["reply"]
    assert all(p["listing_type"] == "sale" for p in body["properties"])
