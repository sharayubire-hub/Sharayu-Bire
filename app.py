import os

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from postgrest import APIError
from supabase import Client, create_client

load_dotenv()

app = Flask(__name__)

supabase_url = os.environ.get("SUPABASE_URL")
supabase_key = os.environ.get("SUPABASE_PUBLISHABLE_KEY")
supabase: Client | None = (
    create_client(supabase_url, supabase_key)
    if supabase_url and supabase_key
    else None
)


@app.after_request
def add_cors_headers(response):
    """Allow browser clients from any origin to call this API."""
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response


def db():
    if supabase is None:
        raise RuntimeError("SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY must be configured")
    return supabase


def api_error(message, status):
    return jsonify({"error": message}), status


def database_error(error):
    """Translate common Postgres/PostgREST errors into useful HTTP responses."""
    code = getattr(error, "code", None)
    if code == "23505":
        return api_error("A registration for this user and event already exists.", 409)
    if code == "23503":
        return api_error("The supplied user_id or event_id does not exist.", 400)
    app.logger.exception("Supabase request failed", exc_info=error)
    return api_error("The database request failed.", 500)


@app.get("/")
def index():
    return jsonify({"service": "campus-connect-api", "status": "ok"})


@app.get("/api/events")
def list_events():
    try:
        response = db().table("events").select("*").execute()
        return jsonify(response.data)
    except APIError as error:
        return database_error(error)
    except RuntimeError as error:
        return api_error(str(error), 500)


@app.get("/api/events/<event_id>")
def get_event(event_id):
    try:
        response = db().table("events").select("*").eq("id", event_id).limit(1).execute()
        if not response.data:
            return api_error("Event not found.", 404)
        return jsonify(response.data[0])
    except APIError as error:
        return database_error(error)
    except RuntimeError as error:
        return api_error(str(error), 500)


@app.post("/api/registrations")
def create_registration():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return api_error("Request body must be a JSON object.", 400)

    user_id = payload.get("user_id")
    event_id = payload.get("event_id")
    if not user_id or not event_id:
        return api_error("Both user_id and event_id are required.", 400)

    try:
        client = db()
        event_response = (
            client.table("events")
            .select("id, capacity")
            .eq("id", event_id)
            .limit(1)
            .execute()
        )
        if not event_response.data:
            return api_error("Event not found.", 404)

        existing = (
            client.table("registrations")
            .select("id")
            .eq("user_id", user_id)
            .eq("event_id", event_id)
            .limit(1)
            .execute()
        )
        if existing.data:
            return api_error("This user is already registered for the event.", 409)

        capacity = event_response.data[0].get("capacity")
        if capacity is not None:
            count_response = (
                client.table("registrations")
                .select("id", count="exact")
                .eq("event_id", event_id)
                .execute()
            )
            if count_response.count is not None and count_response.count >= capacity:
                return api_error("Event capacity has been reached.", 409)

        inserted = (
            client.table("registrations")
            .insert({"user_id": user_id, "event_id": event_id})
            .select("*")
            .execute()
        )
        return jsonify(inserted.data[0]), 201
    except APIError as error:
        return database_error(error)
    except RuntimeError as error:
        return api_error(str(error), 500)


@app.get("/api/me/registrations")
def my_registrations():
    # Without authentication, the client identifies the user by passing user_id.
    user_id = request.args.get("user_id")
    if not user_id:
        return api_error("Query parameter user_id is required.", 400)
    try:
        response = (
            db().table("registrations")
            .select("*")
            .eq("user_id", user_id)
            .execute()
        )
        return jsonify(response.data)
    except APIError as error:
        return database_error(error)
    except RuntimeError as error:
        return api_error(str(error), 500)


@app.get("/api/events/<event_id>/registrations")
def event_registrations(event_id):
    # Intentionally public because the application has no authentication or
    # authorization. The diagram labels this as organizer-only, but the app's
    # requested access model makes this attendee list available to any caller.
    try:
        client = db()
        event_response = (
            client.table("events")
            .select("id")
            .eq("id", event_id)
            .limit(1)
            .execute()
        )
        if not event_response.data:
            return api_error("Event not found.", 404)

        registrations = (
            client.table("registrations")
            .select("*")
            .eq("event_id", event_id)
            .execute()
        ).data
        user_ids = list({row["user_id"] for row in registrations if row.get("user_id")})
        if not user_ids:
            return jsonify([])
        users = client.table("users").select("id, email, role").in_("id", user_ids).execute().data
        users_by_id = {user["id"]: user for user in users}
        for row in registrations:
            row["user"] = users_by_id.get(row.get("user_id"))
        return jsonify(registrations)
    except APIError as error:
        return database_error(error)
    except RuntimeError as error:
        return api_error(str(error), 500)


if __name__ == "__main__":
    app.run(debug=True)
