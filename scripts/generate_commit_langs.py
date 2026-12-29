#!/usr/bin/env python3
"""Generates a dark-themed SVG card of top languages weighted by the number of
authored commits that touched each language (rather than repo byte sizes or
single giant paste commits)."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from html import escape
from pathlib import Path

USERNAME = os.environ.get("GH_USERNAME", "Prince-Japheth")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
OUT_PATH = Path(os.environ.get("OUT_PATH", "assets/top-langs-commits.svg"))
MAX_REPOS = int(os.environ.get("MAX_REPOS", "25"))
MAX_COMMITS_PER_REPO = int(os.environ.get("MAX_COMMITS_PER_REPO", "40"))
MAX_LANGS = 8

# Map file extensions to canonical language names (HTML/CSS intentionally excluded).
EXT_TO_LANG = {
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".swift": "Swift",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".mts": "TypeScript",
    ".cts": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".py": "Python",
    ".php": "PHP",
    ".blade.php": "PHP",
    ".dart": "Dart",
    ".java": "Java",
    ".go": "Go",
    ".rs": "Rust",
    ".c": "C",
    ".h": "C",
    ".cpp": "C++",
    ".cc": "C++",
    ".hpp": "C++",
    ".cs": "C#",
    ".rb": "Ruby",
    ".sh": "Shell",
    ".zsh": "Shell",
    ".bash": "Shell",
    ".sql": "SQL",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".lua": "Lua",
    ".luau": "Luau",
}

LANG_COLORS = {
    "Kotlin": "#A97BFF",
    "Swift": "#F05138",
    "TypeScript": "#3178C6",
    "JavaScript": "#F1E05A",
    "Python": "#3572A5",
    "PHP": "#4F5D95",
    "Dart": "#00B4AB",
    "Java": "#B07219",
    "Go": "#00ADD8",
    "Rust": "#DEA584",
    "C": "#555555",
    "C++": "#F34B7D",
    "C#": "#178600",
    "Ruby": "#701516",
    "Shell": "#89E051",
    "SQL": "#E38C00",
    "Vue": "#41B883",
    "Svelte": "#FF3E00",
    "Lua": "#000080",
    "Luau": "#00A2FF",
}

IGNORED_SUBSTRINGS = (
    "node_modules/",
    "vendor/",
    "dist/",
    "build/",
    ".min.js",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "composer.lock",
    "Pods/",
    ".pbxproj",
)


def api_get(url: str) -> object | None:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "beamlink-commit-langs/1.0",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (403, 404, 409):
            return None
        print(f"WARN HTTP {e.code} for {url}", file=sys.stderr)
        return None
    except Exception as exc:
        print(f"WARN {exc} for {url}", file=sys.stderr)
        return None


def detect_language(filename: str) -> str | None:
    lower = filename.lower()
    if any(skip in lower for skip in IGNORED_SUBSTRINGS):
        return None
    if lower.endswith(".blade.php"):
        return "PHP"
    ext = Path(lower).suffix
    return EXT_TO_LANG.get(ext)


def collect_commit_lines() -> tuple[Counter[str], int]:
    repos = None
    # Use /user/repos when a user PAT is supplied (includes private repos).
    # Default Actions github.token lacks /user scope (returns 403), so fall back to /users/{USERNAME}/repos.
    if TOKEN:
        repos_url = (
            "https://api.github.com/user/repos?"
            + urllib.parse.urlencode(
                {"per_page": 100, "sort": "pushed", "affiliation": "owner,collaborator"}
            )
        )
        repos = api_get(repos_url)
    if not isinstance(repos, list) or not repos:
        public_repos_url = (
            f"https://api.github.com/users/{urllib.parse.quote(USERNAME)}/repos?"
            + urllib.parse.urlencode({"per_page": 100, "sort": "pushed", "type": "owner"})
        )
        repos = api_get(public_repos_url)
    if not isinstance(repos, list):
        return Counter(), 0

    lang_lines: Counter[str] = Counter()
    commits_scanned = 0
    candidate_repos = []

    for repo in repos:
        if not isinstance(repo, dict) or repo.get("fork"):
            continue
        full_name = repo.get("full_name", "")
        if not full_name or full_name.lower() == f"{USERNAME}/{USERNAME}".lower():
            continue
        candidate_repos.append(full_name)
        if len(candidate_repos) >= MAX_REPOS:
            break

    commit_urls: list[str] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        list_futs = {
            pool.submit(
                api_get,
                f"https://api.github.com/repos/{name}/commits?"
                + urllib.parse.urlencode({"author": USERNAME, "per_page": MAX_COMMITS_PER_REPO}),
            ): name
            for name in candidate_repos
        }
        for fut in as_completed(list_futs):
            name = list_futs[fut]
            commits = fut.result()
            if not isinstance(commits, list):
                continue
            for c in commits:
                sha = c.get("sha") if isinstance(c, dict) else None
                if sha:
                    commit_urls.append(f"https://api.github.com/repos/{name}/commits/{sha}")

    with ThreadPoolExecutor(max_workers=8) as pool:
        detail_futs = [pool.submit(api_get, url) for url in commit_urls]
        for fut in as_completed(detail_futs):
            detail = fut.result()
            if not isinstance(detail, dict):
                continue
            files = detail.get("files")
            if not isinstance(files, list):
                continue
            commits_scanned += 1
            touched_langs: set[str] = set()
            for f in files:
                if not isinstance(f, dict):
                    continue
                lang = detect_language(f.get("filename", ""))
                if not lang:
                    continue
                touched_langs.add(lang)
            for lang in touched_langs:
                lang_lines[lang] += 1

    return lang_lines, commits_scanned


def render_svg(lang_lines: Counter[str], commits_scanned: int) -> str:
    top = lang_lines.most_common(MAX_LANGS)
    total = sum(count for _, count in top)
    width, height = 450, 193

    if not top or total == 0:
        return f"""<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Top Commit Languages">
  <rect x="0.5" y="0.5" rx="12" width="{width - 1}" height="{height - 1}" fill="#161616" stroke="#2B2B30"/>
  <text x="25" y="36" fill="#F1B158" font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif" font-size="18" font-weight="600">Top Languages</text>
  <text x="25" y="102" fill="#FAF7F6" font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif" font-size="13">No commit data available yet.</text>
</svg>
"""

    bar_x = 25
    bar_y = 54
    bar_w = width - 50
    bar_h = 8

    # Build flat stacked progress bar clipped to a rounded pill
    segments = []
    cur_x = 0.0
    for idx, (lang, count) in enumerate(top):
        seg_w = (count / total) * bar_w
        if idx == len(top) - 1:
            seg_w = max(0.0, bar_w - cur_x)
        color = LANG_COLORS.get(lang, "#8B949E")
        segments.append(
            f'    <rect x="{bar_x + cur_x:.2f}" y="{bar_y}" width="{seg_w:.2f}" height="{bar_h}" fill="{color}"/>'
        )
        cur_x += seg_w

    # 2-column legend matching github-readme-stats compact layout
    items = []
    col_x = [25, 232]
    start_y = 84
    row_h = 22
    for idx, (lang, count) in enumerate(top):
        col = idx % 2
        row = idx // 2
        x = col_x[col]
        y = start_y + row * row_h
        pct = (count / total) * 100.0
        color = LANG_COLORS.get(lang, "#8B949E")
        items.append(
            f'  <circle cx="{x + 5}" cy="{y - 4}" r="4.5" fill="{color}"/>\n'
            f'  <text x="{x + 16}" y="{y}" fill="#FAF7F6" font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif" font-size="12" font-weight="500">{escape(lang)} <tspan fill="#9CA3AF" font-weight="400">{pct:.1f}%</tspan></text>'
        )

    updated = datetime.now(timezone.utc).strftime("%b %Y")
    footer = f"Based on {commits_scanned} recent commits • {updated}"

    return f"""<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Top Languages by Commits">
  <defs>
    <clipPath id="progress-clip">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="4"/>
    </clipPath>
  </defs>
  <rect x="0.5" y="0.5" rx="12" width="{width - 1}" height="{height - 1}" fill="#161616" stroke="#2B2B30"/>
  <text x="25" y="36" fill="#F1B158" font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif" font-size="18" font-weight="600">Top Languages</text>
  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="4" fill="#2B2B30"/>
  <g clip-path="url(#progress-clip)">
{chr(10).join(segments)}
  </g>
{chr(10).join(items)}
  <text x="25" y="177" fill="#6E7681" font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif" font-size="10">{escape(footer)}</text>
</svg>
"""


def main() -> int:
    lang_lines, commits_scanned = collect_commit_lines()
    if commits_scanned == 0 and OUT_PATH.exists():
        print(f"WARN: 0 commits fetched; preserving existing {OUT_PATH}", file=sys.stderr)
        return 0
    svg = render_svg(lang_lines, commits_scanned)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(svg, encoding="utf-8")
    print(f"Wrote {OUT_PATH} from {commits_scanned} commits:")
    total = sum(lang_lines.values())
    for lang, count in lang_lines.most_common(MAX_LANGS):
        pct = (count / total * 100.0) if total else 0.0
        print(f"  {lang:<12} {pct:5.1f}% ({count} commits)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
