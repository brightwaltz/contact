#!/usr/bin/env python3
"""問い合わせ窓口サイトの検査（C1〜C5）。

  python3 -I tests/check.py            C1〜C4
  python3 -I tests/check.py --online   C1〜C5（リンクに HTTP で当てる）
  python3 -I tests/check.py --selftest 各検査が、わざと壊した入力で落ちるかを確かめる

C1 公開するファイルにメールアドレスと mailto がない
C2 履歴のアドレスが GitHub の noreply だけ
C3 外に載せたアンカーが index.html に全部ある
C4 フォームへのリンクの事前入力が、フォームの選択肢と一字一句同じ
C5 リンク切れがない
"""
import json
import re
import subprocess
import sys
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 全角の＠も拾う。この行の文字列そのものはアドレスの形にならない。
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+\s*[@＠]\s*[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
MAILTO_RE = re.compile("mail" + "to:", re.I)
NOREPLY_SUFFIX = ".noreply.github.com"   # 例：<id>+<login> の後ろ
GITHUB_NOREPLY = "noreply" + "@" + "github.com"   # Web でのマージのコミッター


def published_files():
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [ROOT / p for p in out.splitlines() if p]


def c1_find(text):
    return EMAIL_RE.findall(text) + MAILTO_RE.findall(text)


def c1():
    bad = []
    for f in published_files():
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        for hit in c1_find(text):
            bad.append(f"{f.relative_to(ROOT)}: {hit[:3]}…")  # 見つけた文字列は全部は出さない
    return bad


def c2_bad(addresses):
    return [a for a in addresses
            if not (a.endswith("@users" + NOREPLY_SUFFIX) or a == GITHUB_NOREPLY)]


def c2():
    r = subprocess.run(["git", "log", "--all", "--format=%ae%n%ce"],
                       cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:      # まだコミットがない
        return []
    return sorted({f"{a[:3]}…" for a in c2_bad(set(r.stdout.split()))})


class Page(HTMLParser):
    """id と、どの節（section）の中にどのフォームのリンクがあるかを集める。"""

    def __init__(self):
        super().__init__()
        self.ids, self.links, self.stack = set(), [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "section":
            self.stack.append(a.get("id"))
        if tag == "a" and "docs.google.com/forms" in (a.get("href") or ""):
            self.links.append((self.stack[-1] if self.stack else None, a["href"]))

    def handle_endtag(self, tag):
        if tag == "section" and self.stack:
            self.stack.pop()


def load(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def index_html():
    f = ROOT / "index.html"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def parse(html):
    p = Page()
    p.feed(html)
    return p


def c3_bad(page, anchors):
    return [f"#{k} がない" for k in anchors if k not in page.ids]


def c3():
    return c3_bad(parse(index_html()), load("anchors.json")["anchors"])


def c4_bad(page, anchors, form):
    bad = []
    if not form.get("public_id") or not form.get("entry_type"):
        return ["form.json の public_id と entry_type がまだない（フォームを作った後に入れる）"]
    want_base = f"https://docs.google.com/forms/d/e/{form['public_id']}/viewform"
    seen = {}
    for section, href in page.links:
        u = urllib.parse.urlsplit(href)
        base = f"{u.scheme}://{u.netloc}{u.path}"
        if base != want_base:
            bad.append(f"#{section}: フォームの URL が違う")
            continue
        q = urllib.parse.parse_qs(u.query)
        vals = q.get(f"entry.{form['entry_type']}", [])
        expect = anchors.get(section)
        if expect is None:
            if vals:
                bad.append(f"#{section}: 種別を選ばない節なのに事前入力がある")
            continue
        if q.get("usp") != ["pp_url"]:
            bad.append(f"#{section}: usp=pp_url がない（事前入力が効かない）")
        if vals != [expect]:
            bad.append(f"#{section}: 事前入力 {vals} が {expect!r} と違う")
        if expect not in form["choices"]:
            bad.append(f"#{section}: {expect!r} がフォームの選択肢にない")
        seen[section] = True
    for k, v in anchors.items():
        if v is not None and k not in seen:
            bad.append(f"#{k}: フォームへのボタンがない")
    return bad


def c4():
    page = parse(index_html())
    return c4_bad(page, load("anchors.json")["anchors"], load("form.json"))


def c5():
    """ページの <a> のリンクに curl で当てる（researchmap は Python の urllib に 502 を返すため）。
    フォームは公開（受付開始）までは 401 になる。"""
    hrefs = sorted(set(re.findall(r'<a [^>]*href="(https?://[^"]+)"', index_html())))
    bad = []
    for h in hrefs:
        url = h.replace("&amp;", "&")
        r = subprocess.run(["curl", "-s", "-L", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "20", url],
                           capture_output=True, text=True)
        code = r.stdout.strip()
        if not code.startswith(("2", "3")):
            why = "フォームがまだ公開されていない" if code == "401" and "docs.google.com/forms" in url else ""
            bad.append(f"{url[:80]}…: {code} {why}".rstrip())
    return bad


def selftest():
    """各検査が、わざと壊した入力で落ちることを確かめる（検査が何も見ていない状態を防ぐ）。"""
    fails = []
    addr = "taro.y" + "@" + "example.ac.jp"
    if not c1_find(f"<p>連絡先 {addr}</p>"):
        fails.append("C1 が半角のアドレスを見逃した")
    if not c1_find("taro" + "＠" + "example.com"):
        fails.append("C1 が全角の＠を見逃した")
    if not c1_find('<a href="mail' + 'to:x">'):
        fails.append("C1 が mailto を見逃した")
    if c1_find("お問い合わせ@フォーム、2027年3月"):
        fails.append("C1 がアドレスでない文を拾った")
    if not c2_bad({"someone" + "@" + "gmail.com"}):
        fails.append("C2 が Gmail を見逃した")
    if c2_bad({"1+x@users" + NOREPLY_SUFFIX, GITHUB_NOREPLY}):
        fails.append("C2 が noreply を誤って落とした")
    anchors = {"a": "選択肢1", "b": None}
    form = {"public_id": "PID", "entry_type": "123", "choices": ["選択肢1"]}
    base = "https://docs.google.com/forms/d/e/PID/viewform"
    good = f'<section id="a"><a href="{base}?usp=pp_url&entry.123=%E9%81%B8%E6%8A%9E%E8%82%A21">x</a></section><section id="b"><a href="{base}">y</a></section>'
    if c3_bad(parse(good), anchors) or c4_bad(parse(good), anchors, form):
        fails.append("C3・C4 が正しい入力を落とした")
    if not c3_bad(parse(good.replace('id="b"', 'id="c"')), anchors):
        fails.append("C3 がアンカーの欠けを見逃した")
    for broken, why in [(good.replace("%E8%82%A21", "%E8%82%A22"), "選択肢の 1 字違い"),
                        (good.replace("entry.123", "entry.124"), "entry の番号違い"),
                        (good.replace("usp=pp_url&", ""), "usp の欠け"),
                        (good.replace("/e/PID/", "/e/OTHER/"), "別のフォーム"),
                        (good.replace(f'<a href="{base}?usp', '<a href="https://example.com/?usp'), "ボタンの欠け")]:
        if not c4_bad(parse(broken), anchors, form):
            fails.append(f"C4 が{why}を見逃した")
    return fails


def main():
    if "--selftest" in sys.argv:
        fails = selftest()
        for f in fails:
            print("NG selftest:", f)
        print("selftest", "ok" if not fails else f"NG {len(fails)} 件")
        return 1 if fails else 0
    checks = [("C1 メールアドレスなし", c1), ("C2 履歴は noreply だけ", c2),
              ("C3 アンカーがそろう", c3), ("C4 事前入力がフォームと一致", c4)]
    if "--online" in sys.argv:
        checks.append(("C5 リンク切れなし", c5))
    failed = 0
    for name, fn in checks:
        bad = fn()
        print(("ok " if not bad else "NG ") + name)
        for b in bad:
            print("   ", b)
        failed += bool(bad)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
