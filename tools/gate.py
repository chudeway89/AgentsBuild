#!/usr/bin/env python3
"""Fixed checks on a finished file. No model, same answer every time.

    python3 tools/gate.py FILE --workspace NAME [--audience public|partner|internal] [--json]

Exit 0: clean or warnings only. Exit 1: blocked. Exit 2: could not check.
Rules come from the private store. Each rule is
{"id", "pattern", "why", "level": "block"|"warn", "audience": [...], "unless": "regex"}.
"unless" excuses a match when it also matches the same line.
"""
import argparse
import datetime as dt
import html
import io
import json
import re
import subprocess
import sys
import zipfile
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import store as private_store  # noqa: E402

DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
MONTHS = "January February March April May June July August September October November December".split()

BUILT_IN = [
    {"id": "missing-marker", "pattern": r"\[(MISSING|PLACEHOLDER|TBC|TODO)[^\]]*\]|lorem ipsum",
     "why": "An unfilled gap. Fine in a draft for the user, not in a final.", "level": "warn"},
    {"id": "secret", "pattern": r"sk_live_\w{8,}|sk-ant-[\w-]{8,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|glpat-[\w-]{20,}|sk-proj-[\w-]{20,}|[rs]k_test_\w{8,}|rk_live_\w{8,}|xox[abeoprs]-[\w-]{10,}|AIza[\w-]{35}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY",
     "why": "A secret key.", "level": "block"},
    {"id": "pictures", "pattern": r"\[PICTURES NOT READ[^\]]*\]",
     "why": "Words inside pictures were not checked. Look at them yourself.", "level": "warn"},
    {"id": "embedded", "pattern": r"\[EMBEDDED FILE NOT READ\]",
     "why": "A file is embedded in this one and could not be checked. Open it or take it out.", "level": "warn"},
    {"id": "ai-origin", "pattern": r"\bas an AI\b|\blanguage model\b|generated (by|with) (AI|Claude|ChatGPT)",
     "why": "Leftover text about how the document was made.", "level": "block"},
]


# Every part of a Word, PowerPoint or Excel file that a reader can see or dig out, and the tags that end a piece of text in them.
OFFICE_PARTS = re.compile(
    r"(word|ppt|xl)/(document|header\d*|footer\d*|footnotes|endnotes|comments[^/]*|sharedStrings|workbook"
    r"|(slides|notesSlides|comments|threadedComments|worksheets|drawings|charts|pivotCache|externalLinks)/[^/]+|diagrams/data[^/]*)\.xml")
ENDS = "cell|w:p|a:p|p:text|si|c|comment|threadedComment|c:v|cx:v"


def _xml_text(data, ends=ENDS):
    data = re.sub(r"<(?:w:tab|w:br|a:br)\b[^>]*/>", " ", data)
    data = re.sub(r'<sheet\b[^>]*?\bname="([^"]*)"[^>]*>', r"\1\n", data)
    # Figures kept behind a pivot table or a link to another workbook sit in attributes.
    data = re.sub(r'<(?:s|n|d|cacheField|sheetName)\b[^>]*?\b(?:v|val|name)="([^"]*)"[^>]*>', r"\1\n", data)
    data = re.sub(rf"</(?:{ends})>", "\n", data)
    return html.unescape(re.sub(r"<[^>]+>", "", data))


CSS_PICTURE = re.compile(r"(background|image|content|mask)[^;{}]*url\(", re.I)


class _Page(HTMLParser):
    """The words of a web page as a reader sees them, then what sits in attributes, scripts and comments."""
    INLINE = set("a abbr b bdi bdo cite code data del dfn em font i ins kbd mark q s samp small span strong sub sup time u var wbr".split())

    def __init__(self, markup):
        super().__init__()
        self.shown, self.hidden, self.pictures = [], [], False
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.shown.append("" if tag in self.INLINE else "\n")
        self.hidden += [v for _, v in attrs if v]
        self.pictures |= tag in ("img", "picture", "image", "video", "canvas", "object", "embed", "iframe")
        # A linked style sheet can add pictures, and it is not opened here.
        self.pictures |= tag == "link" and "stylesheet" in (dict(attrs).get("rel") or "").lower()
        self.pictures |= any(k == "background" or CSS_PICTURE.search(v or "") for k, v in attrs)

    def handle_endtag(self, tag):
        self.shown.append("" if tag in self.INLINE else "\n")

    def handle_data(self, data):
        self.pictures |= bool(CSS_PICTURE.search(data))
        (self.hidden if self.cdata_elem else self.shown).append(re.sub(r"\s+", " ", data))

    def handle_comment(self, data):
        self.hidden.append(data)

    def text(self):
        lines = [l.strip() for l in "".join(self.shown).split("\n")]
        if not any(lines):
            raise ValueError("the file has no text")
        return "\n".join([l for l in lines if l] + self.hidden) + ("\n[PICTURES NOT READ]" if self.pictures else "")


def _pdf_text(path):
    run = subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True)
    pages = run.stdout.split("\f")[:-1]
    unread = [str(n) for n, page in enumerate(pages, 1) if not page.strip()]
    if run.returncode or not pages or unread:
        raise ValueError("no text could be read from " + (f"page {', '.join(unread)} of this PDF" if unread else "this PDF"))
    listed = subprocess.run(["pdfimages", "-list", str(path)], capture_output=True, text=True).stdout.splitlines()[2:]
    pictured = sorted({int(l.split()[0]) for l in listed})
    return run.stdout + (f"\n[PICTURES NOT READ: page {', '.join(map(str, pictured))}]" if pictured else "")


def _office_text(source):
    with zipfile.ZipFile(source) as z:
        names = sorted(n for n in z.namelist() if OFFICE_PARTS.fullmatch(n))
        pictures = any(re.match(r"(word|ppt|xl)/media/", n) for n in z.namelist())
        body = "\n".join(_xml_text(z.read(n).decode("utf-8", "replace")) for n in names)
        if not body.strip():
            raise ValueError("the file has no text")
        # Title, author, company and the like, which anyone who opens the file can look up.
        about = [_xml_text(z.read(n).decode("utf-8", "replace"), r"[\w:]+")
                 for n in z.namelist() if re.fullmatch(r"docProps/(core|app|custom)\.xml", n)]
        # Wording set once for every slide, such as a footer.
        about += [_xml_text(z.read(n).decode("utf-8", "replace"))
                  for n in z.namelist() if re.fullmatch(r"ppt/(slideMasters|slideLayouts)/[^/]+\.xml", n)]
        # A chart usually carries the whole spreadsheet it was drawn from.
        unread = False
        for n in z.namelist():
            if re.match(r"(word|ppt|xl)/embeddings/.", n):
                try:
                    about.append(_office_text(io.BytesIO(z.read(n))))
                except (ValueError, zipfile.BadZipFile):
                    unread = True
        about += ["[EMBEDDED FILE NOT READ]"] * unread
        return "\n".join([body] + about + ["[PICTURES NOT READ]"] * pictures)


def read_text(path):
    path = Path(path)
    kind = path.suffix.lower()
    if kind in (".docx", ".pptx", ".xlsx"):
        return _office_text(path)
    if kind == ".ipynb":
        cells = json.loads(path.read_text(encoding="utf-8")).get("cells", [])
        return "\n".join("".join(c.get("source", "")) + "\n" + json.dumps(c.get("outputs", []), ensure_ascii=False) for c in cells)
    if kind == ".pdf":
        return _pdf_text(path)
    if kind in (".html", ".htm"):
        return _Page(path.read_text(encoding="utf-8")).text()
    if kind in (".md", ".txt", ".csv", ".json", ""):
        return path.read_text(encoding="utf-8")
    raise ValueError(f"cannot read {kind} files")


def date_findings(text):
    """A weekday written next to a full date must be the right weekday."""
    weekday, month, day = "|".join(DAYS), "|".join(MONTHS), r"(\d{1,2})(?:st|nd|rd|th)?"
    day_first = re.compile(rf"\b({weekday}),?\s+(?:the\s+)?{day}\s+(?:of\s+)?({month}),?\s+(\d{{4}})\b", re.I)
    month_first = re.compile(rf"\b({weekday}),?\s+({month})\s+{day},?\s+(\d{{4}})\b", re.I)
    found = [(m, *m.groups()) for m in day_first.finditer(text)]
    found += [(m, m[1], m[3], m[2], m[4]) for m in month_first.finditer(text)]
    for m, name, number, month, year in found:
        month = month.capitalize()
        try:
            date = dt.date(int(year), MONTHS.index(month) + 1, int(number))
        except ValueError:
            yield m, "This date does not exist."
            continue
        if DAYS[date.weekday()] != name.capitalize():
            yield m, f"{int(number)} {month} {year} is a {DAYS[date.weekday()]}."


def check(text, rules, audience):
    findings = []

    def add(match, rule_id, level, why):
        findings.append({"rule": rule_id, "level": level, "line": text.count("\n", 0, match.start()) + 1,
                         "found": " ".join(match[0].split())[:120], "why": why})

    for rule in BUILT_IN + rules:
        if rule.get("audience") and audience not in rule["audience"]:
            continue
        for m in re.finditer(rule["pattern"], text, re.I):
            start = text.rfind("\n", 0, m.start()) + 1
            end = text.find("\n", m.end())
            line = text[start:end if end >= 0 else len(text)]
            if rule.get("unless") and re.search(rule["unless"], line, re.I):
                continue
            add(m, rule["id"], rule["level"], rule["why"])
    for m, why in date_findings(text):
        add(m, "weekday", "block", why)
    return sorted(findings, key=lambda f: (f["level"] != "block", f["line"]))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("file")
    p.add_argument("--workspace", required=True)
    p.add_argument("--audience", choices=["public", "partner", "internal"], default="public")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    home = private_store.find()
    if not home:
        print("NOT CHECKED: the private store with the rules was not found.")
        return 2
    if a.workspace not in private_store.workspaces(home):
        print(f"NOT CHECKED: unknown workspace {a.workspace!r}. Known: {', '.join(private_store.workspaces(home))}")
        return 2
    try:
        text = read_text(a.file)
        if not text.strip():
            raise ValueError("the file has no text")
        findings = check(text, private_store.rules(home, a.workspace), a.audience)
    except (OSError, ValueError, re.error, zipfile.BadZipFile) as e:
        print(f"NOT CHECKED: {e}")
        return 2
    blocked = [f for f in findings if f["level"] == "block"]
    if a.json:
        print(json.dumps(findings, ensure_ascii=False, indent=1))
    else:
        for f in findings:
            print(f"{f['level'].upper():5} line {f['line']}: \"{f['found']}\" ({f['rule']}) {f['why']}")
        print(f"{'BLOCKED' if blocked else 'CLEAR'} for a {a.audience} audience: "
              f"{len(blocked)} to fix, {len(findings) - len(blocked)} to consider.")
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
