"""Closest matches, viewing requests in chat, sample leads, and leads surviving an empty search."""
from datetime import timedelta

from app import booking, models
from test_chat import model, new_session, say, text, tool_call  # noqa: F401  (model is a fixture)


def board(client, sid):
    return client.get("/api/dashboard", headers={"X-Session-ID": sid}).json()


def own(client, sid):
    return [lead for lead in board(client, sid)["leads"] if not lead["sample"]]


def talk(client, sid, *messages):
    return [say(client, sid, message).json()["reply"] for message in messages]


def test_nothing_matching_shows_the_closest_listings(client, model):
    model.replies = [tool_call(area="JVC", listing_type="rent", max_price=60000, bedrooms=1)]
    body = say(client, new_session(client), "1 bed to rent in JVC under 60,000").json()
    assert body["reply"].startswith("I couldn't find an exact match.")
    assert "AED 10,000 over your budget" in body["reply"]
    assert 1 <= len(body["properties"]) <= 2
    assert all(p["listing_type"] == "rent" and p["available"] for p in body["properties"])
    assert body["properties"][0]["title"] == "JVC Garden One-Bed"


def test_empty_search_keeps_the_last_successful_preferences(client, model):
    sid = new_session(client)
    model.replies = [tool_call(area="JVC", listing_type="rent", max_price=100000), text("Two homes."),
                     tool_call(area="Downtown", listing_type="rent", max_price=20000)]
    talk(client, sid, "Rent in JVC under 100,000", "What about Downtown under 20,000?")
    lead = own(client, sid)[0]
    assert (lead["preferred_area"], lead["budget"]) == ("JVC", 100000)


def test_viewing_request_one_question_at_a_time(client, model):
    sid = new_session(client)
    model.replies = [text("It has a gym.")]
    first, after_property, aside, after_day, after_time, after_name, done = talk(
        client, sid, "I want to book a viewing", "JVC Garden One-Bed", "Does it have a gym?",
        "tomorrow", "3pm", "Sample Visitor", "055 123 4567")
    assert "Which property" in first and "Which day" in after_property
    assert aside.startswith("It has a gym.") and "Back to your viewing request: Which day" in aside
    assert "What time" in after_day
    assert "What name" in after_time and "Please use sample details" in after_time
    assert "phone number" in after_name and "Please use sample details" in after_name
    assert "not a confirmed booking" in done

    viewing = board(client, sid)["viewings"][0]
    assert (viewing["property_id"], viewing["time"], viewing["status"]) == (4, "15:00", "Requested")
    assert own(client, sid)[0]["name"] == "Sample Visitor"
    # The model was asked once, and was never given the name or phone.
    assert len(model.seen) == 1
    model.replies = [text("Sure.")]
    say(client, sid, "Thanks")
    sent = str(model.seen[-1])
    assert "Sample Visitor" not in sent and "055 123 4567" not in sent
    history = client.get("/api/chat/history", headers={"X-Session-ID": sid}).json()
    assert "055 123 4567" not in str(history)


def test_details_in_the_first_message_are_not_asked_again(client, model):
    sid = new_session(client)
    reply = talk(client, sid, "Book a viewing for the Marina View Studio tomorrow at 10am")[0]
    assert "What name" in reply and model.seen == []


def test_invalid_answers_are_asked_again_and_cancel_works(client, model):
    sid = new_session(client)
    replies = talk(client, sid, "book a viewing for Marina View Studio", "2000-01-01", "tomorrow", "3am", "11:00",
                   "12345 !!", "Sample Visitor", "12", "cancel")
    assert "in the past" in replies[1] and "on the hour" in replies[3]
    assert "just your name" in replies[5] and "phone number" in replies[7]
    assert "Nothing was saved" in replies[8]
    assert board(client, sid)["viewings"] == [] and model.seen == []


def test_taken_slot_asks_for_another_day(client, model):
    sid = new_session(client)
    steps = ["book a viewing for Marina View Studio tomorrow at 10am", "Sample Visitor", "050 000 0000"]
    talk(client, sid, *steps)
    refused = talk(client, sid, *steps)[-1]
    assert "already have a viewing request" in refused and "Which day" in refused
    assert "not a confirmed booking" in talk(client, sid, "in two days? no, day after tomorrow at 10am")[0]
    assert len(board(client, sid)["viewings"]) == 2


def test_model_can_start_a_viewing_request(client, model):
    sid = new_session(client)
    model.replies = [tool_call("start_viewing_request", property_id=4)]
    assert "Which day" in talk(client, sid, "Could someone show me that flat?")[0]


def test_dates_and_times():
    today = booking.today()
    assert booking.parse_date("tomorrow please") == today + timedelta(days=1)
    assert booking.parse_date("Friday").weekday() == 4
    assert booking.parse_date("31 February") is None
    assert booking.parse_time("at 3 pm") == "15:00" and booking.parse_time("10", bare=True) == "10:00"
    assert booking.parse_time("12 January") is None


def test_sample_leads_sit_below_the_visitors_own(client, db):
    sid = new_session(client)
    client.post("/api/lead/contact", json={"name": "Sample Visitor", "phone": "050 000 0000"},
                headers={"X-Session-ID": sid})
    data = board(client, sid)
    samples = data["leads"][1:]
    assert data["leads"][0]["sample"] is False and len(samples) == 5
    assert {lead["temperature"] for lead in samples} == {"Hot", "Warm", "Cold"}
    assert data["stats"]["leads"] == 6 and db.query(models.Lead).count() == 1


def test_off_topic_is_never_flagged_for_a_person(client, model):
    sid = new_session(client)
    model.replies = [tool_call("request_human"), text("I can only help with property. What home are you looking for?")]
    reply = talk(client, sid, "Build me a website")[0]
    assert "human follow-up" not in reply and own(client, sid)[0]["needs_human"] is False


def test_asking_for_a_person_or_an_unanswerable_property_question_is_flagged(client, model):
    for message in ("Can I talk to a person?", "What is the deposit for this flat?"):
        sid = new_session(client)
        model.replies = [tool_call("request_human"), text("I'll pass that on.")]
        assert "human follow-up" in talk(client, sid, message)[0]
        assert own(client, sid)[0]["needs_human"] is True


def test_handover_never_promises_contact_and_contract_questions_are_flagged(client, model):
    for message, reply in (("I want to talk to a person", "They will be in touch shortly."),
                           ("Is my tenancy contract legal?", "Sorry, I can't help with that.")):
        sid = new_session(client)
        model.replies = [text(reply)]
        answer = talk(client, sid, message)[0]
        assert "no agent has been contacted" in answer and reply not in answer
        assert own(client, sid)[0]["needs_human"] is True


def test_side_question_asks_for_the_missing_detail_once(client, model):
    sid = new_session(client)
    model.replies = [text("Yes, it has a gym. What time would suit you? Let me know if you’d like a viewing.")]
    reply = talk(client, sid, "book a viewing for Marina View Studio tomorrow", "Does it have a gym?")[-1]
    assert reply.startswith("Yes, it has a gym.\n\nBack to your viewing request: What time?")
    assert reply.count("?") == 1 and "Let me know" not in reply
