# Campus Connect API

## Deploy to Render

The repository-level `render.yaml` defines this backend as a Render web service.
Connect the repository in Render and create the service from its Blueprint. Enter
`SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` when Render prompts for them. Do not
commit the local `.env` file; use Render's environment settings for deployed values.

The service installs `requirements.txt` and starts with Gunicorn. Its `/` route is
the health check used by Render.
