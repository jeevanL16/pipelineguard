"""Verify the deployed operator workflow against two public GitHub repositories."""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(opener, base, path, method="GET", body=None, expected=200, operator_token=""):
    headers = {"Accept": "application/json"}
    if operator_token:
        headers["Authorization"] = f"Bearer {operator_token}"
    if method != "GET":
        headers.update({"Origin": base, "X-PipelineGuard-CSRF": "1"})
    if body is not None:
        headers["Content-Type"] = "application/json"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        response = opener.open(req, timeout=15)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        if response.code != expected:
            raise RuntimeError(f"{method} {path} returned {response.code}, expected {expected}")
        return json.loads(response.read()) if expected != 401 else None


def scan(opener, base, pipeline_id, timeout, operator_token):
    path = "/api/pipelines/" + pipeline_id
    initial = request(opener, base, path)
    if initial["last_scan_status"] == "never":
        request(opener, base, path + "/scan", "POST", expected=202, operator_token=operator_token)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        pipeline = request(opener, base, path)
        if pipeline["last_scan_status"] == "failed":
            raise RuntimeError(f"Scan failed for {pipeline_id}. Review the operator console.")
        if pipeline["last_scan_status"] == "done":
            if not pipeline.get("last_scan_ref") or not pipeline.get("last_scan_files") or pipeline.get("is_demo"):
                raise RuntimeError(f"Expected a SHA-pinned scan with CI files for {pipeline_id}")
            query = urllib.parse.urlencode({"pipeline_id": pipeline_id})
            rows = request(opener, base, "/api/events?" + query, operator_token=operator_token)
            if any(row.get("pipeline_id") != pipeline_id or row.get("is_demo") or
                   row.get("commit_sha") != pipeline["last_scan_ref"] or not row.get("file_path") for row in rows):
                raise RuntimeError(f"Findings failed attribution checks for {pipeline_id}")
            print(f"{pipeline_id} scanned {pipeline['last_scan_files']} files and recorded {len(rows)} findings")
            return {(row["event_type"], row["file_path"], row.get("line_number")) for row in rows}
        time.sleep(1)
    raise RuntimeError(f"Timed out waiting for {pipeline_id}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="Public HTTPS origin")
    parser.add_argument("repositories", metavar="OWNER/REPO", nargs=2)
    parser.add_argument("--branch-a", default="main")
    parser.add_argument("--branch-b", default="main")
    parser.add_argument("--timeout", type=int, default=120, help="Scan timeout in seconds")
    args = parser.parse_args()
    base = args.origin.rstrip("/")
    url = urllib.parse.urlsplit(base)
    if url.scheme != "https" or not url.hostname or url.username is not None or url.path or url.query or url.fragment:
        parser.error("origin must be an HTTPS origin with no path or credentials")
    if any(not re.fullmatch(r"[\w.-]+/[\w.-]+", slug, re.ASCII) for slug in args.repositories):
        parser.error("use GitHub OWNER/REPO slugs")
    if args.repositories[0].casefold() == args.repositories[1].casefold() or args.timeout < 1:
        parser.error("provide two distinct repositories and a positive timeout")

    opener = urllib.request.build_opener(NoRedirect())
    health = request(opener, base, "/api/health")
    if health.get("status") != "healthy":
        raise RuntimeError("API health check failed")
    request(opener, base, "/api/pipelines")
    print("Health and public dashboard read verified")

    operator_token = os.environ.get("PG_SMOKE_OPERATOR_API_TOKEN", "")
    if len(operator_token.encode()) < 32:
        parser.error("set PG_SMOKE_OPERATOR_API_TOKEN to the configured operator API token")
    request(opener, base, "/api/auth/session", operator_token=operator_token)
    print("Operator token configured")

    created = []
    cleanup_failed = []
    suffix = uuid.uuid4().hex[:12]
    try:
        signatures = []
        for index, (repo, branch) in enumerate(zip(args.repositories, (args.branch_a, args.branch_b), strict=True), 1):
            pipeline_id = f"smoke-{suffix}-{index}"
            request(opener, base, "/api/pipelines", "POST", {
                "pipeline_id": pipeline_id, "name": f"Deployment smoke {repo}",
                "repository": "https://github.com/" + repo, "branch": branch,
            }, expected=201, operator_token=operator_token)
            created.append(pipeline_id)
            signatures.append(scan(opener, base, pipeline_id, args.timeout, operator_token))
        if signatures[0] == signatures[1]:
            raise RuntimeError("Expected the two repository scans to have different rule and file signatures")
    finally:
        for pipeline_id in created:
            try:
                request(opener, base, "/api/pipelines/" + pipeline_id, "DELETE", operator_token=operator_token)
            except (OSError, RuntimeError) as error:
                cleanup_failed.append(pipeline_id)
                print(f"Cleanup failed for {pipeline_id}: {error}", file=sys.stderr)
    if cleanup_failed:
        raise RuntimeError("Smoke checks passed, but a temporary connection remains")
    print("Deployment smoke passed and temporary connections were removed")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as exc:
        raise SystemExit(f"Smoke failed: {exc}") from exc
