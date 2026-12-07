"""Git and GitHub for one project.

Layout of a project's code:
  workspace/                main checkout, on branch  project/<name>      (docs, merged code)
  worktrees/<member>/       each engineer's / QA's checkout, on branch  ticket/<TKT-id>

Flow per ticket:
  start_ticket   -> branch ticket/<id> from the project branch, in the builder's worktree
  commit_files   -> commits only the files the builder names
  submit         -> (GitHub) push the branch and open a pull request into the project branch
  approve/merge  -> (GitHub) merge the PR, then pull it into workspace/   (local) git merge

Without GITHUB_REPO_URL / GITHUB_TOKEN everything stays local, with the same steps.
The token is only ever passed inside a single command and is masked in all output.
"""

import json
import os
import re
import subprocess
import urllib.error
import urllib.request

import project
from config import PULL_REQUESTS

COMMITTER = {"GIT_COMMITTER_NAME": "AI Product Team", "GIT_COMMITTER_EMAIL": "ai-team@example.com"}


def git(cwd, *args, author=None):
    """Run git; return (exit code, output). Never prints the token."""
    env = dict(os.environ, **COMMITTER)
    if author:
        env["GIT_AUTHOR_NAME"] = author
        env["GIT_AUTHOR_EMAIL"] = author.lower().replace(" ", ".") + "@example.com"
    r = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True)
    out = (r.stdout + r.stderr).strip()
    token = os.getenv("GITHUB_TOKEN")
    return r.returncode, out.replace(token, "***") if token else out


# ---------------------------------------------------------------- GitHub settings

def auth_url():
    repo, token = os.getenv("GITHUB_REPO_URL"), os.getenv("GITHUB_TOKEN")
    if not repo or not token:
        return None
    return repo.replace("https://", f"https://x-access-token:{token}@")


def github_on():
    return auth_url() is not None


def _owner_repo():
    m = re.search(r"github\.com[/:]([^/]+)/([^/]+?)(?:\.git)?$", os.getenv("GITHUB_REPO_URL", ""))
    if not m:
        raise RuntimeError("GITHUB_REPO_URL must look like https://github.com/<owner>/<repo>.git")
    return m.group(1), m.group(2)


def github_api(method, path, body=None):
    owner, repo = _owner_repo()
    req = urllib.request.Request(
        f"https://api.github.com/repos/{owner}/{repo}{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {os.getenv('GITHUB_TOKEN')}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "ai-product-team"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def use_pull_requests():
    return PULL_REQUESTS and github_on()


def remote_ticket_branch(ticket_id):
    return f"ticket/{project.current.name}/{ticket_id}"


# ---------------------------------------------------------------- setup

def init_project_repo(builders):
    """Create the main checkout and one worktree per builder."""
    proj = project.current
    ws = proj.workspace
    ws.mkdir(parents=True, exist_ok=True)
    git(ws, "init", "-b", proj.branch)  # its own history: the repo's main branch holds the app, not projects
    url = auth_url()
    git(ws, "add", "docs")
    git(ws, "commit", "-m", "Add BRD", author="AI Product Team")
    if url:  # the project branch must exist on GitHub before pull requests can target it
        code, out = git(ws, "push", url, f"HEAD:refs/heads/{proj.branch}")
        if code != 0:
            raise RuntimeError(f"Could not push the project branch: {out}")
    for member in builders:
        ensure_worktree(member)


def ensure_worktree(member):
    path = project.current.worktree(member)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        code, out = git(project.current.workspace, "worktree", "add", "--detach", str(path), project.current.branch)
        if code != 0:
            raise RuntimeError(f"Could not create worktree for {member.name}: {out}")
    return path


def autosave_docs(author="AI Product Team"):
    """Commit any doc changes in the main checkout, so pulls and merges never trip over them."""
    ws = project.current.workspace
    git(ws, "add", "-A")
    git(ws, "commit", "-m", "docs: save team documents", author=author)


# ---------------------------------------------------------------- builder side

def dirty_files(path):
    _, out = git(path, "status", "--porcelain")
    return [line[3:] for line in out.splitlines() if line.strip()]


def start_ticket(member, ticket_id):
    path = ensure_worktree(member)
    dirty = dirty_files(path)
    if dirty:
        return False, ("Your worktree has uncommitted changes: " + ", ".join(dirty[:10])
                       + ". Commit them to their ticket with commit_files first.")
    branch = f"ticket/{ticket_id}"
    code, _ = git(path, "rev-parse", "--verify", branch)
    if code == 0:
        code, out = git(path, "checkout", branch)               # continue an existing ticket branch
    else:
        code, out = git(path, "checkout", "-b", branch, project.current.branch)
    return code == 0, out


def current_branch(path):
    _, out = git(path, "branch", "--show-current")
    return out.strip()


def commit_files(member, ticket_id, message, files):
    path = project.current.worktree(member)
    if current_branch(path) != f"ticket/{ticket_id}":
        return False, f"You are not on ticket/{ticket_id}. Call start_ticket('{ticket_id}') first."
    files = [f.lstrip("/") for f in files]
    missing = [f for f in files if not (path / f).exists()]
    if missing:
        return False, f"These files do not exist: {missing}"
    code, out = git(path, "add", "--", *files)
    if code != 0:
        return False, out
    code, out = git(path, "commit", "-m", f"{ticket_id}: {message}", "--", *files, author=member.name)
    return code == 0, out


def sync_with_base(member):
    path = project.current.worktree(member)
    code, out = git(path, "merge", "--no-edit", project.current.branch, author=member.name)
    if code != 0:
        _, conflicted = git(path, "diff", "--name-only", "--diff-filter=U")
        return False, ("Merge conflicts in: " + conflicted.replace("\n", ", ")
                       + ". Fix the <<<<<<< markers, then commit_files those files.")
    return True, out


def commits_ahead(ticket_id):
    _, out = git(project.current.workspace, "log", "--oneline", f"{project.current.branch}..ticket/{ticket_id}")
    return [line for line in out.splitlines() if line.strip()]


def open_pull_request(ticket):
    """Push the ticket branch and open a PR into the project branch. Returns the PR URL."""
    ws = project.current.workspace
    head = remote_ticket_branch(ticket["id"])
    code, out = git(ws, "push", "--force", auth_url(), f"ticket/{ticket['id']}:refs/heads/{head}")
    if code != 0:
        raise RuntimeError(f"Push failed: {out}")
    if ticket.get("pr_url"):
        return ticket["pr_url"]  # PR already open; the push updated it
    status, body = github_api("POST", "/pulls", {
        "title": f"{ticket['id']}: {ticket['title']}", "head": head, "base": project.current.branch,
        "body": f"{ticket['description']}\n\nAssignee: {ticket['assignee']}"})
    if status >= 300:
        raise RuntimeError(f"Could not open PR: {body.get('message')} {body.get('errors', '')}")
    return body["html_url"]


def _pr_number(pr_url):
    return int(pr_url.rstrip("/").rsplit("/", 1)[-1])


def comment_on_pr(pr_url, author, text):
    if pr_url and github_on():
        github_api("POST", f"/issues/{_pr_number(pr_url)}/comments", {"body": f"**{author}:** {text}"})


# ---------------------------------------------------------------- reviewer side

def diff_for_review(ticket_id, max_chars=12000):
    ws = project.current.workspace
    base, branch = project.current.branch, f"ticket/{ticket_id}"
    _, stat = git(ws, "diff", "--stat", f"{base}...{branch}")
    _, diff = git(ws, "diff", f"{base}...{branch}")
    if len(diff) > max_chars:
        diff = diff[:max_chars] + f"\n... (diff cut at {max_chars} characters; use read_ticket_file for whole files)"
    return stat, diff


def show_file(ticket_id, path):
    branch = f"ticket/{ticket_id}" if ticket_id else project.current.branch
    code, out = git(project.current.workspace, "show", f"{branch}:{path.lstrip('/')}")
    return out if code == 0 else f"Not found: {path} on {branch}"


def merge_ticket(ticket):
    """Merge an approved ticket into the project branch. Returns (ok, message)."""
    ws = project.current.workspace
    autosave_docs()
    if ticket.get("pr_url") and github_on():
        status, body = github_api("PUT", f"/pulls/{_pr_number(ticket['pr_url'])}/merge",
                                  {"merge_method": "merge", "commit_title": f"Merge {ticket['id']}: {ticket['title']}"})
        if status >= 300:
            return False, f"GitHub could not merge the PR: {body.get('message')}"
        code, out = git(ws, "pull", "--no-rebase", auth_url(), project.current.branch, author="AI Product Team")
        return code == 0, out
    code, out = git(ws, "merge", "--no-ff", "-m", f"Merge {ticket['id']}: {ticket['title']}",
                    f"ticket/{ticket['id']}", author="Tech Lead")
    if code != 0:
        git(ws, "merge", "--abort")
        return False, f"Merge conflict: {out}"
    return True, out


def push_project():
    url = auth_url()
    if not url:
        return False, "Push skipped: GITHUB_REPO_URL or GITHUB_TOKEN is not set in .env."
    autosave_docs()
    ws = project.current.workspace
    git(ws, "pull", "--no-rebase", url, project.current.branch, author="AI Product Team")
    code, out = git(ws, "push", url, f"HEAD:refs/heads/{project.current.branch}")
    repo = os.getenv("GITHUB_REPO_URL")
    return code == 0, (f"Pushed to {repo} on branch {project.current.branch}" if code == 0 else f"Push failed: {out}")
