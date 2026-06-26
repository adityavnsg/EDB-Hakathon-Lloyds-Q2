#def main():
#    print("Hello from adkagents!")


import os
import uuid
import uvicorn
from google.adk.cli.fast_api import get_fast_api_app
from fastapi import Body, HTTPException

# 1. Grab the dynamic port assigned by Google Cloud Run
port = int(os.environ.get("PORT", 8080))

# 2. Wrap your ADK agent in a production-ready FastAPI web server
AGENT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_AGENT_DIR = os.path.join(AGENT_DIR, "common", "cortex_customersupport")
app = get_fast_api_app(
    agents_dir=DEFAULT_AGENT_DIR,
    allow_origins=["*"],
    web=True,
    trace_to_cloud=os.environ.get("TRACE_TO_CLOUD", "false").lower() == "true",
)


from fastapi.responses import HTMLResponse
from bank_agent.observability import store, CostGranularity


@app.get("/obs", response_class=HTMLResponse)
async def obs_dashboard():
    """Serves the frontend dashboard for agent observability."""
    html_path = os.path.join(AGENT_DIR, "bank_agent", "observability", "dashboard.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="Dashboard file not found.", status_code=404)


@app.get("/obs/summary")
async def obs_summary(granularity: str | None = None):
    """Aggregated stats: sessions, total tokens, cost, avg latency.

    Optional ``?granularity=session|turn|cumulative`` query param overrides
    the default (env ``COST_GRANULARITY``).
    """
    gran = None
    if granularity:
        try:
            gran = CostGranularity(granularity.strip().lower())
        except ValueError:
            pass
    return store.get_summary(granularity=gran)


@app.get("/obs/traces")
async def obs_traces(limit: int = 100):
    """Individual LLM call records (newest first).

    Optional ``?limit=N`` query param controls the number of records returned
    (default 100).
    """
    return store.get_traces(limit=limit)


@app.get("/obs/tools")
async def obs_tools():
    """Per-tool call counts, success rates, and duration percentiles."""
    return store.get_tool_stats()


@app.post("/obs/reset")
async def obs_reset():
    """Clear all recorded observability data."""
    store.reset()
    return {"status": "ok", "message": "Observability data cleared"}


@app.get("/ui", response_class=HTMLResponse)
async def custom_ui():
    """Serves the custom chat UI for the customer support agent."""
    html_path = os.path.join(AGENT_DIR, "web", "index.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="Custom UI file not found.", status_code=404)


@app.post("/ui/session")
async def create_ui_session(userId: str | None = Body(default=None, embed=True)):
    """Create a new ADK session for the custom UI."""
    app_name = "cortex_customersupport"
    user_id = userId.strip() if userId and userId.strip() else f"ui-user-{uuid.uuid4().hex[:8]}"
    session_id = f"ui-{uuid.uuid4().hex[:10]}"

    create_session_url = f"/apps/{app_name}/users/{user_id}/sessions"
    payload = {"sessionId": session_id}

    # Call into the existing FastAPI route handler by issuing an internal request-style call.
    # We use the test client-style method exposed by FastAPI app state to avoid duplicating ADK logic.
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        created = client.post(create_session_url, json=payload)
        if created.status_code >= 400:
            raise HTTPException(status_code=created.status_code, detail=created.text)

    return {"appName": app_name, "userId": user_id, "sessionId": session_id}


@app.post("/ui/chat")
async def ui_chat(
    appName: str = Body(...),
    userId: str = Body(...),
    sessionId: str = Body(...),
    text: str = Body(...),
):
    """Proxy chat messages from the custom UI to ADK /run endpoint."""
    if not text.strip():
        raise HTTPException(status_code=400, detail="Message text cannot be empty.")

    payload = {
        "appName": appName,
        "userId": userId,
        "sessionId": sessionId,
        "streaming": False,
        "newMessage": {
            "role": "user",
            "parts": [{"text": text}],
        },
    }

    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        run_response = client.post("/run", json=payload)
        if run_response.status_code >= 400:
            raise HTTPException(status_code=run_response.status_code, detail=run_response.text)
        return run_response.json()


if __name__ == "__main__":
    # 3. Start the server!
    uvicorn.run(app, host="0.0.0.0", port=port)