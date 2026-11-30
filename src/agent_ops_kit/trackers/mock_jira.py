"""Mock Jira Cloud server for integration tests and offline demos.

A small Starlette app that speaks the part of REST API v3 the adapter uses
and keeps issues in memory. It checks what a real Jira would reject: missing
auth, a description that is not ADF, an unknown project.
"""

from __future__ import annotations

from datetime import UTC, datetime

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000%z")


def _is_adf(value) -> bool:
    return isinstance(value, dict) and value.get("type") == "doc" and value.get("version") == 1


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"errorMessages": [message], "errors": {}}, status_code=status)


def create_app(projects: list[str], user: str = "Mock User") -> Starlette:
    issues: dict[str, dict] = {}
    requests: list[tuple[str, str]] = []  # (method, path), for tests

    def authed(request: Request) -> bool:
        requests.append((request.method, request.url.path))
        return request.headers.get("authorization", "").startswith("Basic ")

    async def create_issue(request: Request) -> JSONResponse:
        if not authed(request):
            return _error(401, "Unauthorized")
        fields = (await request.json()).get("fields", {})
        project = fields.get("project", {}).get("key")
        if project not in projects:
            return _error(400, f"project {project} does not exist")
        if not fields.get("summary") or not fields.get("issuetype", {}).get("name"):
            return _error(400, "summary and issuetype are required")
        if not _is_adf(fields.get("description")):
            return _error(400, "description must be an ADF document")
        number = 1 + sum(1 for key in issues if key.rpartition("-")[0] == project)
        key = f"{project}-{number}"
        issues[key] = {
            "id": str(10000 + len(issues)),
            "key": key,
            "fields": {
                "project": {"key": project},
                "summary": fields["summary"],
                "description": fields["description"],
                "status": {"name": "To Do"},
                "reporter": {"displayName": user},
                "created": _now(),
                "comment": {"comments": []},
                "worklog": {"worklogs": []},
            },
        }
        return JSONResponse({"id": issues[key]["id"], "key": key}, status_code=201)

    async def get_issue(request: Request) -> JSONResponse:
        if not authed(request):
            return _error(401, "Unauthorized")
        issue = issues.get(request.path_params["key"])
        return JSONResponse(issue) if issue else _error(404, "Issue does not exist")

    async def add_comment(request: Request) -> JSONResponse:
        if not authed(request):
            return _error(401, "Unauthorized")
        issue = issues.get(request.path_params["key"])
        if not issue:
            return _error(404, "Issue does not exist")
        body = (await request.json()).get("body")
        if not _is_adf(body):
            return _error(400, "body must be an ADF document")
        comments = issue["fields"]["comment"]["comments"]
        item = {
            "id": str(len(comments) + 1),
            "author": {"displayName": user},
            "body": body,
            "created": _now(),
        }
        comments.append(item)
        return JSONResponse(item, status_code=201)

    async def add_worklog(request: Request) -> JSONResponse:
        if not authed(request):
            return _error(401, "Unauthorized")
        issue = issues.get(request.path_params["key"])
        if not issue:
            return _error(404, "Issue does not exist")
        body = await request.json()
        if not isinstance(body.get("timeSpentSeconds"), int) or body["timeSpentSeconds"] < 60:
            return _error(400, "timeSpentSeconds must be at least 60")
        worklogs = issue["fields"]["worklog"]["worklogs"]
        item = {
            "id": str(len(worklogs) + 1),
            "author": {"displayName": user},
            "timeSpentSeconds": body["timeSpentSeconds"],
            "started": body.get("started"),
            "comment": body.get("comment"),
        }
        worklogs.append(item)
        return JSONResponse(item, status_code=201)

    async def search(request: Request) -> JSONResponse:
        if not authed(request):
            return _error(401, "Unauthorized")
        body = await request.json()
        jql = body.get("jql", "")
        found = []
        clauses = {}
        for clause in jql.split(" ORDER BY ")[0].split(" AND "):
            name, _, rest = clause.partition(" ")
            clauses[name] = rest.split(" ", 1)[-1].strip().strip('"').lower()
        for issue in issues.values():
            fields = issue["fields"]
            values = {
                "project": fields["project"]["key"].lower(),
                "status": fields["status"]["name"].lower(),
            }
            haystack = f"{fields['summary']} {fields['description']}".lower()
            matches = all(values[name] == clauses[name] for name in values if name in clauses)
            if matches and clauses.get("text", "") in haystack:
                found.append(issue)
        found.reverse()
        return JSONResponse({"issues": found[: body.get("maxResults", 50)]})

    app = Starlette(
        routes=[
            Route("/rest/api/3/issue", create_issue, methods=["POST"]),
            Route("/rest/api/3/issue/{key}", get_issue, methods=["GET"]),
            Route("/rest/api/3/issue/{key}/comment", add_comment, methods=["POST"]),
            Route("/rest/api/3/issue/{key}/worklog", add_worklog, methods=["POST"]),
            Route("/rest/api/3/search/jql", search, methods=["POST"]),
        ]
    )
    app.state.issues = issues
    app.state.requests = requests
    return app
