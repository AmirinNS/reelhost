"""Clean-room guard.

Fails the build if any tracked file carries an employer name, host or bucket
name from the hashed denylist below. The hashes are the only thing stored here,
so the plaintext names never enter this repository.
"""

import hashlib
import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

DENYLIST_HASHES = frozenset(
    [
        "7601db598bd5c8c44d6c3b3029a79568748fc113da3cbc3e2fb39e1d2ced29dd",
        "4b786365fbfd3a60c9328634437fd1fb9a1b14683175ee4088322454f6e4cdf8",
        "cbfc1b10bb1c2eb545b33925feb46c0420055a68417c4c2a565ba372802d36cf",
        "be1bced8eaa305f6dc2b51a0156ea70399d0c95ae9bbf0e4023dfc591f12a10b",
        "d995412c154f230675c88c0c6b964ccfb31956de458bdf14793898ea6ae5a3fa",
        "2e8b4250815a594da17424eaabfc712288db8915ca9bce1fa08e2f7ba65f726f",
        "4bfd5c0a18746aae4288d8bf755c9f93bea809e948c161325e20991a531858b5",
    ]
)

ALLOWED_EXACT_EMAILS = frozenset(
    [
        "noreply@anthropic.com",
        "user@example.com",
        "demo@example.com",
    ]
)

HOME_PATH_PATTERN = re.compile(r"/(Users|home)/[a-z]", re.IGNORECASE)
EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
ALPHANUMERIC_TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
COMPOUND_RUN_PATTERN = re.compile(r"[a-z0-9]+(?:[-_]+[a-z0-9]+)+")


def is_email_allowed(email):
    """Return True if the email is allowlisted or has an example.com domain."""
    email_lower = email.lower()
    if email_lower in ALLOWED_EXACT_EMAILS:
        return True
    parts = email_lower.split("@", 1)
    if len(parts) == 2:
        domain = parts[1]
        return domain == "example.com" or domain.endswith(".example.com")
    return False


def is_binary_file(path):
    """Return True if the file holds a null byte in its first 8 KB."""
    try:
        with open(path, "rb") as f:
            chunk = f.read(8192)
            return b"\x00" in chunk
    except OSError:
        return False


def _token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def scan_content(text, denylist_hashes=DENYLIST_HASHES):
    """Scan text for home paths, disallowed emails, and denylist token hashes."""
    violations = []

    home_match = HOME_PATH_PATTERN.search(text)
    if home_match:
        violations.append(f"Forbidden home path pattern found: {home_match.group()!r}")

    for email in EMAIL_PATTERN.findall(text):
        if not is_email_allowed(email):
            violations.append(f"Disallowed email address found: {email!r}")

    text_lower = text.lower()
    for token in ALPHANUMERIC_TOKEN_PATTERN.findall(text_lower):
        if _token_hash(token) in denylist_hashes:
            violations.append(f"Banned token hash matched: {_token_hash(token)}")

    # Adjacent parts joined without a separator (foo-bar / foo_bar -> foobar).
    for run in COMPOUND_RUN_PATTERN.findall(text_lower):
        parts = re.split(r"[-_]+", run)
        for i in range(len(parts) - 1):
            pair = parts[i] + parts[i + 1]
            if _token_hash(pair) in denylist_hashes:
                violations.append(f"Banned compound token hash matched: {_token_hash(pair)}")

    return violations


def scan_file(path, denylist_hashes=DENYLIST_HASHES):
    """Scan one file. Returns a list of violation messages."""
    if not path.is_file():
        return []
    if path.name == "uv.lock":
        return []
    if is_binary_file(path):
        return []

    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
    except OSError as e:
        return [f"Could not read {path}: {e}"]

    return [f"{path}: {v}" for v in scan_content(content, denylist_hashes)]


def get_candidate_files(root=REPO_ROOT):
    """List tracked and untracked-but-not-ignored files via git."""
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    paths = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if line:
            paths.append(root / line)
    return paths


def test_clean_room_candidates():
    """Verify clean room across every scanned file in the repo."""
    candidates = get_candidate_files()
    assert len(candidates) > 0, "Candidate file list must not be empty"

    all_violations = []
    for path in candidates:
        all_violations.extend(scan_file(path))

    assert not all_violations, "Clean-room violations found:\n" + "\n".join(all_violations)


def test_clean_room_self_test(tmp_path):
    """Verify the scanner actually flags banned tokens, home paths and emails."""
    # Extra test-only hash computed at runtime so plaintext never sits in the repo.
    extra_token = "zz" + "bannedzz"
    extra_hash = hashlib.sha256(extra_token.encode("utf-8")).hexdigest()
    test_denylist = DENYLIST_HASHES | {extra_hash}

    def violations_for(name, body):
        target = tmp_path / name
        target.write_text(body, encoding="utf-8")
        return scan_file(target, denylist_hashes=test_denylist)

    banned = violations_for("banned.txt", "prefix " + extra_token + " suffix\n")
    assert any(extra_hash in v for v in banned), f"Expected {extra_hash} in {banned}"

    hyphen = violations_for("hyphen.txt", "var = 'zz" + "-bannedzz'\n")
    assert any(extra_hash in v for v in hyphen), f"Expected {extra_hash} in {hyphen}"

    underscore = violations_for("underscore.txt", "var = 'zz" + "_bannedzz'\n")
    assert any(extra_hash in v for v in underscore), f"Expected {extra_hash} in {underscore}"

    home = violations_for("home.txt", "path = '" + "/" + "Users" + "/someone" + "'\n")
    assert any("Forbidden home path" in v for v in home), f"Expected home path flagged: {home}"

    bad_email = violations_for("bad_email.txt", "email = 'disallowed" + "@" + "secret.org'\n")
    assert any("Disallowed email" in v for v in bad_email), (
        f"Expected email flagged: {bad_email}"
    )

    clean = violations_for(
        "clean.txt",
        "Clean control text\nuser@example.com\nallowed_identifier = 42\n",
    )
    assert clean == [], f"Expected no violations, got {clean}"

    allowed = violations_for(
        "allowed.txt",
        "noreply@anthropic.com\nuser@example.com\ndemo@example.com\ncustom@example.com\n",
    )
    assert allowed == [], f"Expected no violations, got {allowed}"
