import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import board  # noqa: E402
import gate  # noqa: E402
import guard  # noqa: E402

RULES = [
    {"id": "no-date", "pattern": r"\bopen(s|ing)? (on|in) \w+", "why": "No opening date.", "level": "block", "audience": ["public"]},
    {"id": "no-free", "pattern": r"\bfree\b", "why": "Avoid free.", "level": "block", "unless": r"tour"},
]


@pytest.fixture
def home(tmp_path, monkeypatch):
    (tmp_path / "clinic").mkdir()
    (tmp_path / "workspaces.json").write_text('{"clinic": {}, "agency": {}}')
    (tmp_path / "clinic" / "rules.json").write_text(json.dumps(RULES))
    (tmp_path / "never_in_public_repo.txt").write_text("# private\nZebra Clinic\n")
    monkeypatch.setenv("CHIEF_STORE", str(tmp_path))
    return tmp_path


def ids(text, audience="public"):
    return [f["rule"] for f in gate.check(text, RULES, audience)]


def test_gate_applies_rules_by_audience():
    assert ids("We open in March.") == ["no-date"]
    assert ids("We open in March.", "internal") == []


def test_gate_exception_covers_only_its_own_line():
    assert ids("Guided tours are free.") == []
    assert ids("Guided tours daily.\nScans are free.") == ["no-free"]


def test_gate_catches_wrong_weekday_and_impossible_date():
    assert ids("Tuesday 5 January 2027") == []
    assert ids("Monday 5 January 2027") == ["weekday"]
    assert ids("Monday 31 February 2027") == ["weekday"]
    assert ids("monday 5 JANUARY 2027, MONDAY 5th January 2027") == ["weekday", "weekday"]
    assert ids("tuesday 5 january 2027") == []
    assert ids("Monday, January 5, 2027") == ["weekday"]
    assert ids("Tuesday, January 5th, 2027") == []


def test_gate_reads_word_text_split_across_runs(tmp_path):
    docx = pytest.importorskip("docx")
    d = docx.Document()
    p = d.add_paragraph("We op")
    p.add_run("en in Ma").bold = True
    p.add_run("rch.")
    d.add_table(1, 1).cell(0, 0).text = "Scans are free"
    d.save(tmp_path / "a.docx")
    assert ids(gate.read_text(tmp_path / "a.docx")) == ["no-date", "no-free"]


def test_gate_keeps_spreadsheet_cells_apart(tmp_path):
    cells = "".join(f'<c r="{r}" t="inlineStr"><is><t>{t}</t></is></c>' for r, t in (("A1", "Guided tour"), ("B1", "Scans are free")))
    with zipfile.ZipFile(tmp_path / "a.xlsx", "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet><sheetData><row r="1">{cells}</row></sheetData></worksheet>')
    assert ids(gate.read_text(tmp_path / "a.xlsx")) == ["no-free"]


@pytest.mark.parametrize("name,part,body", [
    ("a.xlsx", "xl/comments1.xml", "<comment><text><r><t>{}</t></r></text></comment>"),
    ("a.xlsx", "xl/threadedComments/threadedComment1.xml", "<threadedComment><text>{}</text></threadedComment>"),
    ("a.pptx", "ppt/comments/comment1.xml", "<p:cm><p:text>{}</p:text></p:cm>"),
    ("a.pptx", "ppt/charts/chart1.xml", "<a:p><a:r><a:t>{}</a:t></a:r></a:p>"),
    ("a.xlsx", "xl/charts/chart1.xml", "<c:pt><c:v>{}</c:v></c:pt>"),
    ("a.pptx", "ppt/diagrams/data1.xml", "<a:p><a:r><a:t>{}</a:t></a:r></a:p>"),
    ("a.xlsx", "xl/pivotCache/pivotCacheRecords1.xml", '<r><s v="{}"/></r>'),
    ("a.xlsx", "xl/pivotCache/pivotCacheDefinition1.xml", '<cacheField name="{}"><sharedItems/></cacheField>'),
    ("a.xlsx", "xl/externalLinks/externalLink1.xml", '<cell r="A1" t="str"><v>{}</v></cell>'),
    ("a.xlsx", "xl/workbook.xml", '<sheet name="{}" sheetId="1"/>'),
    ("a.docx", "word/endnotes.xml", "<w:p><w:r><w:t>{}</w:t></w:r></w:p>"),
])
def test_gate_reads_comments_and_encoded_letters(tmp_path, name, part, body):
    with zipfile.ZipFile(tmp_path / name, "w") as z:
        z.writestr(part, "<x>" + body.format("Guided tour") + body.format("Scans are &#102;&#x72;ee") + "</x>")
    assert ids(gate.read_text(tmp_path / name)) == ["no-free"]


def test_gate_reads_file_properties_but_does_not_count_them_as_text(tmp_path):
    def write(words):
        with zipfile.ZipFile(tmp_path / "a.docx", "w") as z:
            z.writestr("word/document.xml", f"<w:p><w:t>{words}</w:t></w:p>")
            z.writestr("docProps/core.xml", "<cp:x><dc:title>Guided tour</dc:title><dc:creator>Scans are free</dc:creator></cp:x>")
        return tmp_path / "a.docx"

    assert ids(gate.read_text(write("Fine."))) == ["no-free"]
    with pytest.raises(ValueError):
        gate.read_text(write(""))


@pytest.mark.parametrize("key", [
    "github_pat_" + "a1B2" * 8, "ghp_" + "a1B2" * 8, "xoxb-" + "1234567890-ab", "AIza" + "a1B2c" * 7, "sk-proj-" + "a1B2" * 8,
])
def test_gate_knows_common_keys(key):
    assert ids(f"Use {key} here") == ["secret"]


def test_gate_reads_files_inside_files(tmp_path):
    with zipfile.ZipFile(tmp_path / "in.xlsx", "w") as z:
        z.writestr("xl/sharedStrings.xml", "<si><t>Scans are free</t></si>")

    def deck(name, content):
        with zipfile.ZipFile(tmp_path / "a.pptx", "w") as z:
            z.writestr("ppt/slides/slide1.xml", "<a:p><a:t>Fine.</a:t></a:p>")
            z.writestr("ppt/embeddings/" + name, content)
        return ids(gate.read_text(tmp_path / "a.pptx"))

    assert deck("sheet1.xlsx", (tmp_path / "in.xlsx").read_bytes()) == ["no-free"]
    assert deck("oleObject1.bin", b"unknown") == ["embedded"]


def test_guard_checks_notebooks_saved_as_outputs(home):
    book = home / "outputs" / "clinic" / "a.ipynb"
    book.parent.mkdir(parents=True)
    book.write_text(json.dumps({"cells": [{"source": ["Scans are ", "free"]}]}))
    assert "Avoid free" in guard.after({"notebook_path": str(book)}, "/")
    assert "NotebookEdit" in json.loads((ROOT / ".claude/settings.json").read_text())["hooks"]["PostToolUse"][0]["matcher"]


def test_gate_reads_the_slide_master(tmp_path):
    with zipfile.ZipFile(tmp_path / "a.pptx", "w") as z:
        z.writestr("ppt/slides/slide1.xml", "<a:p><a:t>Fine.</a:t></a:p>")
        z.writestr("ppt/slideMasters/slideMaster1.xml", "<a:p><a:t>Scans are free</a:t></a:p>")
    assert ids(gate.read_text(tmp_path / "a.pptx")) == ["no-free"]


@pytest.mark.parametrize("extra", [
    '<div style="background-image: url(a.png)"></div>', "<style>p { background: url(a.png) }</style>", "<video src='a.mp4'></video>",
    '<link rel="stylesheet" href="a.css">',
])
def test_gate_warns_about_pictures_in_any_form(tmp_path, extra):
    (tmp_path / "a.html").write_text("<p>Fine.</p>" + extra)
    assert ids(gate.read_text(tmp_path / "a.html")) == ["pictures"]


def test_gate_reads_web_pages_as_shown(tmp_path):
    page = tmp_path / "a.html"
    key = "<span>sk_live_</span><b>abcdefgh</b>"
    page.write_text(f"<p>Guided tour</p><p>Scans are fr<i>ee</i></p><p>{key}</p>")
    assert sorted(ids(gate.read_text(page))) == ["no-free", "secret"]
    page.write_text('<p>Fine.</p><img alt="Scans are free" src="a.png"><script>k = "sk_live_abcdefgh"</script>')
    assert sorted(ids(gate.read_text(page))) == ["no-free", "pictures", "secret"]


def test_gate_does_not_clear_pdf_pages_it_cannot_read(tmp_path):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    image = pytest.importorskip("PIL.Image").new("RGB", (40, 40), "red")
    image.save(tmp_path / "i.png")

    def pdf(*pages):
        c = canvas.Canvas(str(tmp_path / "a.pdf"))
        for words, picture in pages:
            if words:
                c.drawString(72, 700, words)
            if picture:
                c.drawImage(str(tmp_path / "i.png"), 72, 400)
            c.showPage()
        c.save()
        return tmp_path / "a.pdf"

    assert ids(gate.read_text(pdf(("Fine.", False), ("Fine.", False)))) == []
    assert ids(gate.read_text(pdf(("Fine.", False), ("Fine.", True)))) == ["pictures"]
    with pytest.raises(ValueError, match="page 2"):
        gate.read_text(pdf(("Fine.", False), ("", True)))


def run_gate(path, workspace="clinic"):
    return subprocess.run([sys.executable, ROOT / "tools/gate.py", path, "--workspace", workspace], capture_output=True, text=True)


def test_gate_never_says_clear_when_it_could_not_check(home, tmp_path, monkeypatch):
    f = tmp_path / "x.md"
    f.write_text("Fine.")
    assert run_gate(f).returncode == 0
    assert run_gate(f, "unknown").returncode == 2
    f.write_text("  ")
    assert run_gate(f).returncode == 2
    only_picture = tmp_path / "x.html"
    only_picture.write_text("<img>")
    assert run_gate(only_picture).returncode == 2
    monkeypatch.setenv("CHIEF_STORE", str(tmp_path / "nowhere"))
    assert run_gate(f).returncode == 2


@pytest.mark.parametrize("tool", [
    "mcp__Gmail__send_message", "mcp__Gmail__reply", "mcp__Gmail__forward", "mcp__Gmail__trash_thread",
    "mcp__Microsoft_365__outlook_send_mail", "mcp__Microsoft_365__outlook_send_draft",
    "mcp__Google_Calendar__create_event", "mcp__Google_Calendar__respond_to_event",
    "mcp__Google_Drive__share_file", "mcp__Ahrefs__social-media-post-create",
    "mcp__PayPal__create_invoice", "mcp__PayPal__send_invoice", "mcp__Vercel__buy_domain",
    "mcp__Apollo_io__apollo_emailer_campaigns_add_contact_ids", "mcp__PayPal__create_payment_link",
    "mcp__Netlify__netlify-deploy-services-updater", "mcp__Adobe__asset_invite_collaborators",
    "mcp__github__create_issue", "mcp__github__create_pull_request", "mcp__github__create_or_update_file",
    "mcp__Tracker__create_issue", "mcp__Bitly__bitly_publish_site", "mcp__Notion__notion-delete-pages",
])
def test_guard_holds_outward_actions(tool):
    assert guard.before(tool, {}, ".")[0] == "ask"


@pytest.mark.parametrize("tool", [
    "mcp__Gmail__search_threads", "mcp__Gmail__get_thread", "mcp__Gmail__create_draft",
    "mcp__Google_Calendar__list_events", "mcp__Google_Drive__read_file_content",
    "mcp__Microsoft_365__outlook_email_search", "mcp__Microsoft_365__outlook_create_reply_draft",
    "mcp__hearthbot__post_message", "mcp__Ahrefs__social-media-posts",
    "mcp__github__pull_request_read", "mcp__github__list_issues", "mcp__Ahrefs__site-audit-issues",
])
def test_guard_lets_reading_and_drafting_through(tool):
    assert guard.before(tool, {}, ".") is None


def test_guard_keeps_private_facts_out_of_the_repo_only(home):
    inside = {"file_path": str(ROOT / "notes.md"), "content": "About Zebra Clinic"}
    assert guard.before("Write", inside, ".")[0] == "deny"
    assert guard.before("Write", {**inside, "file_path": str(home / "n.md")}, ".") is None
    assert guard.before("Write", {**inside, "content": "About zebras"}, ".") is None


def test_guard_blocks_secrets_everywhere(home):
    key = "sk_live_" + "a1b2c3d4e5"
    assert guard.before("Write", {"file_path": str(home / "n.md"), "content": key}, ".")[0] == "deny"
    assert guard.before("Bash", {"command": f"echo {key}"}, ".")[0] == "deny"


def test_guard_checks_commits(home, monkeypatch):
    assert guard.before("Bash", {"command": "git commit -m 'Zebra Clinic work'"}, ".")[0] == "deny"
    (home / "never_in_public_repo.txt").unlink()
    assert guard.before("Bash", {"command": "git push"}, ".")[0] == "ask"


@pytest.fixture
def repo(home, tmp_path, monkeypatch):
    path = tmp_path / "repo"
    path.mkdir()
    monkeypatch.setattr(guard, "REPO", path)
    guard.git("init", "-q")
    guard.git("config", "user.email", "t@example.com")
    guard.git("config", "user.name", "t")
    guard.git("config", "commit.gpgsign", "false")
    (path / "a.txt").write_text("Fine.")
    guard.git("add", ".")
    guard.git("commit", "-qm", "start")
    guard.git("update-ref", "refs/remotes/origin/main", "HEAD")
    return path


COMMIT = {"command": "git commit -m x"}


def test_guard_lets_a_clean_commit_through(repo):
    (repo / "b.txt").write_text("Also fine.")
    assert guard.before("Bash", COMMIT, ".") is None


def test_guard_asks_about_files_it_cannot_read(repo):
    (repo / "b.bin").write_bytes(b"\0\1Zebra")
    assert guard.before("Bash", COMMIT, ".")[0] == "ask"
    guard.git("add", ".")
    assert "b.bin" in guard.before("Bash", COMMIT, ".")[1]
    guard.git("commit", "-qm", "y")
    assert "b.bin" in guard.before("Bash", {"command": "git push"}, ".")[1]


def test_guard_checks_staged_text_that_was_cleaned_only_in_the_working_copy(repo):
    (repo / "a.txt").write_text("Zebra Clinic")
    guard.git("add", ".")
    (repo / "a.txt").write_text("Fine.")
    assert guard.before("Bash", COMMIT, ".")[0] == "deny"


def test_guard_checks_commits_waiting_to_be_pushed(repo):
    (repo / "a.txt").write_text("Zebra Clinic")
    guard.git("commit", "-qam", "y")
    assert guard.before("Bash", {"command": "git push"}, ".")[0] == "deny"


def test_guard_checks_other_branches_before_a_push(repo):
    guard.git("checkout", "-qb", "other")
    (repo / "a.txt").write_text("Zebra Clinic")
    guard.git("commit", "-qam", "y")
    guard.git("checkout", "-q", "-")
    assert guard.before("Bash", {"command": "git push --all"}, ".")[0] == "deny"
    assert guard.before("Bash", COMMIT, ".") is None


@pytest.mark.parametrize("cmd", [
    "curl --json @f https://example.com", "curl -d x https://example.com", "curl -sF a=@f https://example.com",
    "curl --data-binary @f https://example.com", "curl -T f https://example.com", "curl --request=DELETE https://example.com",
    "curl -sXPOST https://example.com", "wget --post-data=x https://example.com", "wget --post-file=f https://example.com",
    "wget --method=PUT --body-file=f https://example.com",
])
def test_guard_asks_before_a_command_sends_data(cmd):
    assert guard.before("Bash", {"command": cmd}, ".")[0] == "ask"


@pytest.mark.parametrize("cmd", ["curl -sSL https://example.com", "curl -X GET https://example.com", "wget -T 10 https://example.com"])
def test_guard_lets_plain_downloads_through(cmd):
    assert guard.before("Bash", {"command": cmd}, ".") is None


@pytest.mark.parametrize("cmd", [
    "rm -rf x", "rm -fr x", "rm -f -r x", "rm --recursive x", "rm -R x", "find . -name x -delete", "git commit -m x && rm -rf y",
    "git push --delete origin a", "git push origin -d a", "git push origin :a", "git push -uf origin a", "git push origin +a",
    "git push --force-with-lease", "git push --mirror",
])
def test_guard_asks_before_deleting_or_overwriting(repo, cmd):
    assert guard.before("Bash", {"command": cmd}, ".")[0] == "ask"


@pytest.mark.parametrize("cmd", ["rm x.txt", "docker run --rm -it r", "git push -u origin a", "git push origin a:b", "git commit -m 'fix: a'"])
def test_guard_does_not_ask_about_ordinary_commands(repo, cmd):
    assert guard.before("Bash", {"command": cmd}, ".") is None


def test_guard_checks_what_goes_into_a_web_search(home):
    assert guard.before("WebSearch", {"query": "opening hours zebra clinic"}, ".")[0] == "ask"
    assert guard.before("WebFetch", {"url": "https://example.com/?k=sk_live_" + "a1b2c3d4e5"}, ".")[0] == "deny"
    assert guard.before("WebSearch", {"query": "zebra habitat"}, ".") is None
    matcher = json.loads((ROOT / ".claude/settings.json").read_text())["hooks"]["PreToolUse"][0]["matcher"]
    assert "WebSearch" in matcher and "WebFetch" in matcher


def test_guard_checks_messages_and_names_before_a_push(repo):
    push = {"command": "git push --tags"}
    guard.git("tag", "-a", "v1", "-m", "Zebra Clinic")
    assert guard.before("Bash", push, ".")[0] == "deny"
    guard.git("tag", "-d", "v1")
    assert guard.before("Bash", push, ".") is None
    guard.git("commit", "-q", "--allow-empty", "-m", "Zebra Clinic")
    assert guard.before("Bash", push, ".")[0] == "deny"


def test_guard_checks_a_commit_that_no_branch_holds(repo):
    guard.git("checkout", "-q", "--detach")
    (repo / "a.txt").write_text("Zebra Clinic")
    guard.git("commit", "-qam", "y")
    guard.git("update-ref", "refs/experiments/review", "HEAD")
    sha = guard.git("rev-parse", "HEAD").strip()
    guard.git("checkout", "-q", "-")
    for source in ("refs/experiments/review", sha):
        assert guard.before("Bash", {"command": f"git push origin {source}:refs/heads/review"}, ".")[0] == "deny"
    assert guard.before("Bash", {"command": "git push origin HEAD:refs/heads/review"}, ".") is None


def test_guard_still_checks_when_a_branch_and_a_file_share_a_name(repo):
    guard.git("checkout", "-qb", "a.txt")
    (repo / "a.txt").write_text("Zebra Clinic")
    guard.git("commit", "-qam", "y")
    assert guard.before("Bash", {"command": "git push origin a.txt"}, ".")[0] == "deny"


@pytest.mark.parametrize("cmd,held", [
    ("git clean -fd", True), ("git clean -n", False), ("git reset --hard HEAD~1", True), ("git reset a.txt", False),
    ("git stash drop", True), ("git stash", False), ("git branch -D a", True), ("git checkout -- a.txt", True),
    ("git checkout -b a", False), ("git restore a.txt", True), ("git restore --staged a.txt", False),
])
def test_guard_asks_before_git_discards_work(cmd, held):
    assert bool(guard.before("Bash", {"command": cmd}, ".")) is held


def test_guard_covers_powershell(home):
    assert guard.before("PowerShell", {"command": "git commit -m 'Zebra Clinic'"}, ".")[0] == "deny"
    for cmd in ("Invoke-RestMethod https://example.com -Method Post", "Remove-Item x -Recurse -Force"):
        assert guard.before("PowerShell", {"command": cmd}, ".")[0] == "ask"
    assert guard.before("PowerShell", {"command": "Invoke-WebRequest https://example.com"}, ".") is None
    hooks = json.loads((ROOT / ".claude/settings.json").read_text())["hooks"]["PreToolUse"]
    assert "PowerShell" in hooks[0]["matcher"]


def test_guard_blocks_secrets_in_connector_calls():
    key = "sk_live_" + "a1b2c3d4e5"
    for tool in ("mcp__Gmail__search_threads", "mcp__Gmail__send_message", "mcp__hearthbot__post_message"):
        assert guard.before(tool, {"options": [{"query": key}]}, ".")[0] == "deny"


def test_guard_as_a_hook_process(home):
    out = home / "outputs" / "clinic"
    out.mkdir(parents=True)
    (out / "post.md").write_text("We open in March.")

    def fire(event):
        r = subprocess.run([sys.executable, ROOT / "tools/guard.py"], input=json.dumps(event), capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)["hookSpecificOutput"] if r.stdout else None

    pre = fire({"hook_event_name": "PreToolUse", "tool_name": "mcp__Gmail__send_message", "tool_input": {}, "cwd": "/"})
    assert pre["permissionDecision"] == "ask"
    post = fire({"hook_event_name": "PostToolUse", "tool_name": "Write", "tool_input": {"file_path": str(out / "post.md")}, "cwd": "/"})
    assert "opening date" in post["additionalContext"]


def test_guard_reports_what_it_left_out_or_could_not_check(home):
    for name in ("clinic", "clinc"):
        (home / "outputs" / name).mkdir(parents=True)
    post = home / "outputs" / "clinic" / "post.md"
    post.write_text("Scans are free.\n" * 15)
    assert "3 more, 3 of them blocking" in guard.after({"file_path": str(post)}, "/")
    typo = home / "outputs" / "clinc" / "post.md"
    typo.write_text("Fine.")
    assert "Not checked" in guard.after({"file_path": str(typo)}, "/")
    for name in ("a.docx", "a.key"):
        (home / "outputs" / "clinic" / name).write_text("broken")
        assert "Not checked" in guard.after({"file_path": str(home / "outputs" / "clinic" / name)}, "/")
    assert guard.after({"file_path": str(home / "n.md")}, "/") is None


def test_guard_asks_when_the_private_list_is_missing(home):
    (home / "never_in_public_repo.txt").unlink()
    assert guard.before("WebSearch", {"query": "x"}, ".")[0] == "ask"
    assert guard.before("Write", {"file_path": str(ROOT / "n.md"), "content": "x"}, ".")[0] == "ask"
    assert guard.before("Write", {"file_path": str(home / "n.md"), "content": "x"}, ".") is None


def test_guard_allows_a_store_kept_inside_the_repo_folder(home, monkeypatch):
    monkeypatch.setattr(guard, "REPO", home.parent)
    note = {"content": "About Zebra Clinic"}
    assert guard.before("Write", {**note, "file_path": str(home / "n.md")}, ".") is None
    assert guard.before("Write", {**note, "file_path": str(home.parent / "n.md")}, ".")[0] == "deny"


def test_board_life_of_a_task(home, capsys):
    assert board.main(["add", "Late thing", "--workspace", "clinic", "--due", "2027-01-01"]) == 0
    assert board.main(["add", "Blocked thing", "--workspace", "clinic", "--due", "2027-01-01", "--waiting", "Finance: prices"]) == 0
    assert board.main(["add", "Wrong", "--workspace", "nope"]) == 2
    capsys.readouterr()
    board.main(["today", "--date", "2027-01-04"])
    shown = capsys.readouterr().out
    assert shown.index("OVERDUE") < shown.index("Late thing") < shown.index("WAITING ON SOMEONE") < shown.index("Blocked thing")
    assert board.main(["done", "1"]) == 2
    assert board.main(["done", "1", "--file", "x.docx"]) == 2
    board.main(["list"])
    assert "Late thing" in capsys.readouterr().out
    (home / "x.docx").write_text("Finished.")
    assert board.main(["done", "1", "--file", "x.docx"]) == 0
    assert board.main(["done", "2", "--note", "Agreed by phone"]) == 0
    capsys.readouterr()
    board.main(["list"])
    assert "Late thing" not in capsys.readouterr().out


def test_every_playbook_is_listed_and_has_a_bar():
    guide = (ROOT / "CLAUDE.md").read_text()
    for skill in (ROOT / ".claude/skills").glob("*/SKILL.md"):
        text = skill.read_text()
        assert f"name: {skill.parent.name}\n" in text
        assert "\nBar: " in text, skill
        assert f"| {skill.parent.name} |" in guide
