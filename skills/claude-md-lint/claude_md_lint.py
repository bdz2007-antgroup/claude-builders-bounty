#!/usr/bin/env python3
"""
claude_md_lint.py — A linter for Claude Code CLAUDE.md files.
Checks for stale commands, missing basics, and bloat.
"""

import argparse
import json
import os
import re
import sys


def parse_package_json(repo_path):
    pkg_path = os.path.join(repo_path, "package.json")
    if not os.path.exists(pkg_path):
        return None
    try:
        with open(pkg_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data.get("scripts", {})
    except Exception:
        return {}


def parse_makefile(repo_path):
    targets = set()
    for mf_name in ["Makefile", "makefile", "GNUmakefile"]:
        mf_path = os.path.join(repo_path, mf_name)
        if os.path.exists(mf_path):
            try:
                with open(mf_path, "r", encoding="utf-8") as f:
                    for line in f:
                        match = re.match(r"^([a-zA-Z0-9_-]+)\s*:", line)
                        if match:
                            targets.add(match.group(1))
            except Exception:
                pass
    return targets


def lint_claude_md(repo_path):
    findings = []
    repo_path = os.path.abspath(repo_path)
    
    claude_md_path = None
    for name in ["CLAUDE.md", "claude.md", "Claude.md"]:
        candidate = os.path.join(repo_path, name)
        if os.path.exists(candidate):
            claude_md_path = candidate
            break

    if not claude_md_path:
        return {
            "repo_path": repo_path,
            "claude_md_path": None,
            "exists": False,
            "summary": {"errors": 1, "warnings": 0, "passed": False},
            "findings": [{
                "check": "missing_file",
                "severity": "error",
                "message": "CLAUDE.md file not found in repository root.",
                "line": None
            }]
        }

    try:
        with open(claude_md_path, "r", encoding="utf-8") as f:
            content = f.read()
            lines = content.splitlines()
    except Exception as e:
        return {
            "repo_path": repo_path,
            "claude_md_path": claude_md_path,
            "exists": True,
            "summary": {"errors": 1, "warnings": 0, "passed": False},
            "findings": [{
                "check": "read_error",
                "severity": "error",
                "message": f"Failed to read CLAUDE.md: {e}",
                "line": None
            }]
        }

    # 1. Bloat checks
    line_count = len(lines)
    if line_count > 200:
        findings.append({
            "check": "bloat",
            "severity": "warning",
            "message": f"CLAUDE.md has {line_count} lines, which exceeds the recommended 200-line limit.",
            "line": None
        })

    headings = []
    heading_counts = {}
    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            normalized = stripped.lower()
            heading_counts[normalized] = heading_counts.get(normalized, 0) + 1
            headings.append((normalized, idx))

    for norm_h, count in heading_counts.items():
        if count > 1:
            # find line numbers for this heading
            matching_lines = [l_num for h, l_num in headings if h == norm_h]
            findings.append({
                "check": "bloat",
                "severity": "warning",
                "message": f"Duplicated heading '{norm_h}' found {count} times (lines: {matching_lines}).",
                "line": matching_lines[1] if len(matching_lines) > 1 else None
            })

    # 2. Missing basics checks
    content_lower = content.lower()
    
    # Test command check
    test_keywords = ["test", "pytest", "jest", "mocha", "vitest", "cargo test", "go test", "unittest", "rspec", "npm test"]
    has_test = any(kw in content_lower for kw in test_keywords)
    if not has_test:
        findings.append({
            "check": "missing_basics",
            "severity": "error",
            "message": "Missing test command or instructions in CLAUDE.md.",
            "line": None
        })

    # Build / Run command check
    build_keywords = ["build", "run", "start", "compile", "bundle", "npm run", "cargo build", "go build", "make"]
    has_build = any(kw in content_lower for kw in build_keywords)
    if not has_build:
        findings.append({
            "check": "missing_basics",
            "severity": "error",
            "message": "Missing build/run command or instructions in CLAUDE.md.",
            "line": None
        })

    # Project layout check
    layout_keywords = ["layout", "structure", "directories", "files", "tree", "project structure", "codebase", "directory structure"]
    has_layout = any(kw in content_lower for kw in layout_keywords)
    if not has_layout:
        findings.append({
            "check": "missing_basics",
            "severity": "warning",
            "message": "Missing project-layout or directory structure section in CLAUDE.md.",
            "line": None
        })

    # 3. Stale commands checks
    package_scripts = parse_package_json(repo_path)
    makefile_targets = parse_makefile(repo_path)

    # Regex patterns for command references
    # npm run <script> / yarn <script> / pnpm <script> / bun run <script>
    npm_run_pattern = re.compile(r"\b(?:npm run|yarn|pnpm|bun run)\s+([a-zA-Z0-9_:-]+)\b")
    # make <target>
    make_pattern = re.compile(r"\bmake\s+([a-zA-Z0-9_:-]+)\b")
    # file script paths like ./scripts/... or scripts/... or python scripts/... etc.
    script_path_pattern = re.compile(r"(?:\b|['\"`])((?:\./)?scripts/[a-zA-Z0-9_./-]+)(?:['\"`]?)\b")

    for idx, line in enumerate(lines, 1):
        # Skip commented out lines if desired, or check all
        # Check npm/yarn/pnpm scripts
        for match in npm_run_pattern.finditer(line):
            script_name = match.group(1)
            # ignore standard keywords like install, ci, etc. if needed, but check if package.json has it
            if package_scripts is not None:
                if script_name not in package_scripts and script_name not in ["install", "ci", "publish", "pack", "login", "logout", "init", "config"]:
                    findings.append({
                        "check": "stale_command",
                        "severity": "error",
                        "message": f"Stale npm/package script reference '{script_name}' not defined in package.json.",
                        "line": idx
                    })
            else:
                # No package.json exists at all
                if script_name not in ["install", "ci", "init"]:
                    findings.append({
                        "check": "stale_command",
                        "severity": "error",
                        "message": f"Package script reference '{script_name}' found but no package.json exists.",
                        "line": idx
                    })

        # Check make targets
        for match in make_pattern.finditer(line):
            target = match.group(1)
            if target not in ["clean", "all", "test", "build", "run", "help"] or makefile_targets:
                if makefile_targets and target not in makefile_targets:
                    findings.append({
                        "check": "stale_command",
                        "severity": "error",
                        "message": f"Stale Makefile target '{target}' not defined in Makefile.",
                        "line": idx
                    })
                elif not makefile_targets and os.path.exists(os.path.join(repo_path, "Makefile")):
                    pass # Makefile exists but targets couldn't be parsed

        # Check local script paths
        for match in script_path_pattern.finditer(line):
            spath = match.group(1)
            clean_path = spath.lstrip("./")
            full_path = os.path.join(repo_path, clean_path)
            if not os.path.exists(full_path):
                findings.append({
                    "check": "stale_command",
                    "severity": "error",
                    "message": f"Stale file/script path reference '{spath}' does not exist on disk.",
                    "line": idx
                })

    errors = sum(1 for f in findings if f["severity"] == "error")
    warnings = sum(1 for f in findings if f["severity"] == "warning")
    passed = (errors == 0)

    return {
        "repo_path": repo_path,
        "claude_md_path": claude_md_path,
        "exists": True,
        "summary": {
            "errors": errors,
            "warnings": warnings,
            "passed": passed
        },
        "findings": findings
    }


def print_human_report(result):
    print(f"=== CLAUDE.md Lint Report ===")
    print(f"Repo Path: {result['repo_path']}")
    if not result["exists"]:
        print(f"[-] ERROR: CLAUDE.md not found.")
        return
    print(f"CLAUDE.md: {result['claude_md_path']}")
    print(f"Errors: {result['summary']['errors']} | Warnings: {result['summary']['warnings']}")
    print("-" * 40)
    
    if not result["findings"]:
        print("[+] CLAUDE.md passed all checks successfully!")
        return

    for f in result["findings"]:
        sev = f"[{f['severity'].upper()}]"
        chk = f"({f['check']})"
        line_str = f" line {f['line']}" if f.get("line") else ""
        print(f"{sev} {chk}{line_str}: {f['message']}")
    print("-" * 40)
    if result["summary"]["passed"]:
        print("Result: PASSED (with warnings)" if result["summary"]["warnings"] > 0 else "Result: PASSED")
    else:
        print("Result: FAILED")


def main():
    parser = argparse.ArgumentParser(description="Lint project CLAUDE.md for stale commands and gaps.")
    parser.add_argument("repo_path", nargs="?", default=".", help="Path to the repository root")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON report")
    
    args = parser.parse_args()
    
    result = lint_claude_md(args.repo_path)
    
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print_human_report(result)
        
    sys.exit(0 if result["summary"]["passed"] else 1)


if __name__ == "__main__":
    main()
