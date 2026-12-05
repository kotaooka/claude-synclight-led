# Claude 向けの作業規則

<!-- common-rules:begin kotaooka/kotaooka.github.io の rules/common.md から tools/sync_rules.py で同期する。この区画は直接直さない -->
## 共通の規則
- 返答は日本語。コード内コメントは書かない。
- 頼まれていない機能・画面要素・変更は足さない。範囲外の変更が必要なら、先に理由を添えて確認する。
- 作業中に依頼の範囲外の問題・改善点を見つけたら、直さずに Issue に起票して報告する。ラベルはリポジトリにあるもの（不具合・改善など）から選ぶ。`.github/ISSUE_TEMPLATE/` があれば、本文はその欄（現象・期待する動き・根拠・完了の条件など）に沿って書く。
- テストを通すために期待値・許容差を緩めたり、テストを消したり飛ばしたりしない。合わないときは原因を調べ、直せなければ報告する。
- Issue の「完了の条件」を満たしたことを確かめてから閉じる。満たせない点が残れば、Issue にコメントで書いて開いたままにする。
- コミットの作者・コミッタは `kotaooka <115392256+kotaooka@users.noreply.github.com>`。コミット前にこのリポジトリで次を実行する。
  ```
  git config user.name "kotaooka"
  git config user.email "115392256+kotaooka@users.noreply.github.com"
  ```
- Issue を直すコミットには `Fixes #番号` を付ける。1 つのコミットに複数の Issue の修正を混ぜない。
<!-- common-rules:end -->

## 作業の前に
- しくみ・インストール・状態と色の対応は `README.md`（英語版は `README.en.md`）にある。挙動を変えたら両方を同じコミットで直す。

## 守ること
- 動作環境は Windows 10 / 11、Python 3.8 以上、標準ライブラリのみ（追加パッケージを入れない）。
- フック（`claude_hook.py`）は Claude Code の操作のたびに呼ばれる。状態をファイルに書くだけにとどめ、重い処理・待ち・LED 操作を入れない。
- `install.py` は利用者の `~/.claude/settings.json` を書き換える。ほかのフックや設定を消さないこと、書き換え前に `.bak` を残すことを保つ。

## 確認
- `python -m py_compile *.py` と `python -m unittest discover -s tests` を通す。テストは LED・実際の設定ファイル・SyncLight に触らない（`tests/helpers.py` の一時フォルダと偽物を使う）。
- PR を作る前に `python scripts/check-leaks.py . --history` で秘密情報・個人情報の漏れを確かめる。テスト用の架空のパスで警告が出るときは `.leaks-allow` に足す。
- USB の LED はクラウドのセッションから操作できない。実機での確認が必要な点は、最後にまとめて書いて渡す。

## リリース
- 版番号は `slcommon.py` の `VERSION` だけに書く。上げた PR を main にマージすると `release.yml` がタグと Release を作る。タグは自分で作らない。
- 不具合修正は 3 桁目、機能追加は 2 桁目を上げる。README だけの変更では上げない。
