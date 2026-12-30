"""Jira through one authenticated MCP session per command. No LLM or REST client."""

import hashlib
import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def payload(value):
    return value.get("data", value) if isinstance(value, dict) else value


def site_id(resources, site):
    if isinstance(resources, dict):
        resources = resources.get("resources")
    require(isinstance(resources, list), "Unexpected Atlassian resources response")
    ids = {
        r.get("cloudId") or r.get("id")
        for r in resources
        if isinstance(r, dict) and str(r.get("url", "")).rstrip("/") == site.rstrip("/")
    }
    require(len(ids) == 1 and all(ids), "Jira site not uniquely accessible")
    return ids.pop()


@asynccontextmanager
async def connect(config):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    argv = config["jira_mcp"]
    require(isinstance(argv, list) and argv, "Configure jira_mcp as a stdio command")
    auth = Path(".ai-engineering/runtime/mcp").resolve()
    auth.mkdir(mode=0o700, parents=True, exist_ok=True)
    server = StdioServerParameters(
        command=argv[0],
        args=argv[1:],
        env={"MCP_REMOTE_CONFIG_DIR": str(auth), "PATH": os.environ["PATH"]},
    )
    async with stdio_client(server) as streams, ClientSession(*streams) as session:
        await session.initialize()
        tools = {
            t.name: t.inputSchema.get("properties", {}) for t in (await session.list_tools()).tools
        }

        async def call(name, **params):
            if name == "createJiraIssue" and "issueType" in tools.get(name, {}):
                params["issueType"] = params.pop("issueTypeName")
                extra = params.pop("additional_fields")
                params["labels"] = extra["labels"]
                if "priority" in extra:
                    params["priority"] = extra["priority"]["name"]
                else:
                    params["sprint"] = {"id": str(extra[config["sprint_field"]])}
            require(name in tools, "Missing Jira MCP tool: " + name)
            response = await session.call_tool(name, params)
            require(
                not response.isError, f"Jira MCP failed: {name}. Verify access and tool support."
            )
            if response.structuredContent is not None:
                return payload(response.structuredContent)
            text = "\n".join(x.text for x in response.content if x.type == "text")
            try:
                return payload(json.loads(text))
            except ValueError:
                return text

        resources = await call("getAccessibleAtlassianResources")
        cloud = site_id(resources, config["jira_url"])

        async def scoped(name, **params):
            return await call(name, cloudId=cloud, **params)

        yield Jira(config, scoped, tools)


def status(row):
    return row["fields"]["status"]["name"]


def children(row):
    return sorted(x["key"] for x in row["fields"].get("subtasks", []))


class Jira:
    def __init__(self, c, call, tools=None):
        self.tools = tools or {}
        self.c, self.call = c, call
        self.project = c["project"]
        require(re.fullmatch("[A-Z][A-Z0-9_]*", self.project), "Invalid project")
        self.s = c["statuses"]
        self.sprint_field = c["sprint_field"]
        require(re.fullmatch("customfield_[0-9]+", self.sprint_field), "Invalid sprint field")

    def key(self, key):
        require(re.fullmatch(self.project + r"-[1-9]\d*", key), "Issue outside configured project")
        return key

    async def search(self, clause):
        rows = []
        page = {}
        if "view" in self.tools.get("searchJiraIssuesUsingJql", {}):
            page["view"] = "full"
        seen = set()
        while True:
            data = await self.call(
                "searchJiraIssuesUsingJql",
                jql=f'project = "{self.project}" AND ' + clause,
                fields=[
                    "summary",
                    "description",
                    "status",
                    "assignee",
                    "subtasks",
                    "issuelinks",
                    "issuetype",
                    "parent",
                    "labels",
                    self.sprint_field,
                    *self.c.get("acceptance_fields", []),
                ],
                maxResults=50,
                **page,
            )
            for row in data["issues"]:
                self.key(row["key"])
                fields = row["fields"]
                for custom in (fields.get("customFields") or {}).values():
                    if isinstance(custom, dict) and custom.get("id") == self.sprint_field:
                        fields[self.sprint_field] = custom.get("value")
                rows.append(row)
            token = data.get("nextPageToken")
            if not token:
                require(
                    data.get("isLast", True) and len(rows) >= data.get("total", 0),
                    "Incomplete Jira results",
                )
                return rows
            require(token not in seen, "Repeated Jira page")
            seen.add(token)
            page["nextPageToken"] = token

    async def active(self):
        rows = await self.search("sprint in openSprints() ORDER BY Rank ASC")
        board = int(self.c["jira_board_id"])

        def ids(row):
            return {
                int(s["id"])
                for s in row["fields"].get(self.sprint_field) or []
                if s["state"].lower() == "active" and str(s.get("boardId")) == str(board)
            }

        sprints = {i for row in rows for i in ids(row)}
        require(
            board > 0 and len(sprints) == 1,
            "Expected one visible active sprint on configured board. Check sprint_field.",
        )
        sprint = sprints.pop()
        return sprint, [r for r in rows if sprint in ids(r)]

    async def assigned(self, stage):
        return await self.search(
            "assignee = currentUser() AND status = " + json.dumps(self.s[stage])
        )

    async def group(self, keys):
        clause = "key in (" + ",".join(self.key(k) for k in keys) + ") AND assignee = currentUser()"
        rows = await self.search(clause)
        require(
            sorted(r["key"] for r in rows) == sorted(keys), "Missing ticket or changed assignee"
        )
        return sorted(rows, key=lambda r: bool(r["fields"].get("parent")), reverse=True)

    async def move(self, keys, source, dest):
        rows = await self.group(keys)
        old, new = self.s[source], self.s[dest]
        require(
            all(status(r) in (old, new) and set(children(r)) <= set(keys) for r in rows),
            "Ticket status or child set changed",
        )
        for row in sorted(rows, key=lambda r: bool(children(r))):
            if status(row) == new:
                continue
            key = row["key"]
            if "targetStatus" in self.tools.get("transitionJiraIssue", {}):
                await self.call("transitionJiraIssue", issueIdOrKey=key, targetStatus={"name": new})
                continue
            options = await self.call("getTransitionsForJiraIssue", issueIdOrKey=key)
            matches = [t["id"] for t in options["transitions"] if t["to"]["name"] == new]
            require(len(matches) == 1, f"No unique transition for {key} to {new}")
            await self.call("transitionJiraIssue", issueIdOrKey=key, transition={"id": matches[0]})
        require(
            all(status(r) == new for r in await self.group(keys)), "Jira transition not verified"
        )

    async def defect(self, description, source=None):
        label = (
            "ai-defect-"
            + hashlib.sha256(((source or "security") + description).encode()).hexdigest()[:20]
        )
        clause = f'labels = "{label}"'
        found = await self.search(clause)
        if found:
            return self.key(found[0]["key"]), False
        extra = {"labels": [label]}
        if source:
            self.key(source)
            description = f"Source: {self.c['jira_url']}/browse/{source}\n" + description
            extra[self.sprint_field] = (await self.active())[0]
        else:
            extra["priority"] = {"name": "High"}
        result = await self.call(
            "createJiraIssue",
            projectKey=self.project,
            issueTypeName="Bug",
            summary=((source or "Security") + ": " + description.splitlines()[0])[:240],
            description=description,
            additional_fields=extra,
        )
        key = self.key(result["key"])
        if source and "createIssueLink" in self.tools:
            await self.call(
                "createIssueLink",
                type={"name": "Relates"},
                inwardIssue={"key": source},
                outwardIssue={"key": key},
            )
        return key, True


def pick(rows, mine, todo):
    """Use Jira Rank, skipping incomplete groups and teammates' work."""
    eligible = {r["key"] for r in rows if r["key"] in mine and status(r) == todo}
    for r in rows:
        if r["fields"]["issuetype"]["name"] not in ("Story", "Bug"):
            continue
        group = [r["key"], *children(r)]
        if set(group) <= eligible:
            return group
    return []
