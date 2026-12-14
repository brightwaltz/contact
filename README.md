# 柴田研究室 お問い合わせ窓口

https://brightwaltz.github.io/contact/ のソース。素の HTML と CSS で、GitHub Pages から配信する。問い合わせの受け取りは Google フォームで、このリポジトリには届かない。

- `index.html` `style.css`：ページ
- `anchors.json`：外（申込フォーム・チラシ・研究室のサイト）に載せるアンカー。公開後は名前を変えない
- `form.json`：フォームの ID と「お問い合わせの種別」の選択肢の控え
- `tests/check.py`：C1 メールアドレスなし、C2 履歴は noreply だけ、C3 アンカー、C4 事前入力、C5 リンク（`--online`、手元だけ。researchmap は GitHub Actions からの取得に 403 を返す）、`--selftest`
- `tests/render.mjs`：C6 PC・スマホ・暗い表示の描画と撮影（Node 22 以上と Chrome）、C7 OS の暗い設定でも明るい表示のまま（先生の Mac は暗い設定）

このリポジトリには、メールアドレスを 1 つも書かない（C1・C2 が落ちる）。
