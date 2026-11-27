from collections import Counter
from datetime import datetime, timedelta, timezone
from html import escape
from json import dumps, load
import os
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen


API = "https://api.github.com"
DAYS = 30
PROFILE = "ZtHLs/ZtHLs"
START = "<!-- stats:begin -->"
END = "<!-- stats:end -->"


def request(token, path, payload=None):
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "ZtHLs-profile-stats",
    }
    body = None
    if payload is not None:
        body = dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    with urlopen(Request(f"{API}{path}", data=body, headers=headers), timeout=30) as response:
        return load(response)


def top_language(token, username):
    totals = Counter()
    page = 1
    while True:
        repositories = request(token, f"/users/{quote(username)}/repos?type=owner&per_page=100&page={page}")
        for repo in repositories:
            if repo["private"] or repo["fork"] or repo["full_name"].lower() == PROFILE.lower():
                continue
            name = quote(repo["full_name"], safe="/")
            totals.update(request(token, f"/repos/{name}/languages"))
        if len(repositories) < 100:
            break
        page += 1
    if not totals or sum(totals.values()) <= 0:
        return "Sem código público suficiente"
    name, count = min(totals.items(), key=lambda item: (-item[1], item[0].casefold()))
    share = f"{100 * count / sum(totals.values()):.1f}".replace(".", ",")
    return f"{escape(name).replace('|', '&#124;')} · {share}%"


def public_commits(token, username, today):
    start = today - timedelta(days=DAYS)
    end = today - timedelta(seconds=1)
    query = """
      query($login: String!, $start: DateTime!, $end: DateTime!) {
        user(login: $login) {
          contributionsCollection(from: $start, to: $end) {
            totalRepositoriesWithContributedCommits
            commitContributionsByRepository(maxRepositories: 100) {
              repository { nameWithOwner isPrivate }
              contributions(first: 31) {
                pageInfo { hasNextPage }
                nodes { commitCount }
              }
            }
          }
        }
      }
    """
    response = request(token, "/graphql", {
        "query": query,
        "variables": {"login": username, "start": start.isoformat(), "end": end.isoformat()},
    })
    if response.get("errors") or not response.get("data", {}).get("user"):
        raise RuntimeError("O GitHub não retornou as contribuições do perfil.")
    collection = response["data"]["user"]["contributionsCollection"]
    groups = collection["commitContributionsByRepository"]
    if len(groups) < collection["totalRepositoriesWithContributedCommits"]:
        raise RuntimeError("A consulta de commits retornou uma lista incompleta de repositórios.")
    total = 0
    for group in groups:
        repo = group["repository"]
        if repo["isPrivate"] or repo["nameWithOwner"].lower() == PROFILE.lower():
            continue
        contributions = group["contributions"]
        if contributions["pageInfo"]["hasNextPage"]:
            raise RuntimeError("A consulta de commits retornou dias incompletos.")
        total += sum(day["commitCount"] for day in contributions["nodes"])
    return total, start, end


def update_readme(content, language, commits, start, end):
    if content.count(START) != 1 or content.count(END) != 1:
        raise ValueError("O README deve conter um único bloco de estatísticas.")
    before, remainder = content.split(START)
    _, after = remainder.split(END)
    average = f"{commits / DAYS:.2f}".replace(".", ",")
    period = f"{start:%d/%m/%Y} a {end:%d/%m/%Y} (UTC)"
    return (
        f"{before}{START}\n"
        "| Linguagem mais usada | Média de commits por dia |\n"
        "| :--- | :--- |\n"
        f"| **{language}** | **{average}** · {commits} commits em {DAYS} dias |\n"
        f"\nPeríodo dos commits: {period}.\n{END}{after}"
    )


def main():
    token = os.environ["GITHUB_TOKEN"]
    username = PROFILE.split("/")[0]
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    language = top_language(token, username)
    commits, start, end = public_commits(token, username, today)
    readme = Path(__file__).resolve().parent.parent / "README.md"
    content = readme.read_text(encoding="utf-8")
    updated = update_readme(content, language, commits, start, end)
    if updated != content:
        readme.write_text(updated, encoding="utf-8")


if __name__ == "__main__":
    main()
