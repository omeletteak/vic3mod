# vic3mod

Victoria 3（1.15 系）向けの自作 mod とツールをまとめたリポジトリです。

| フォルダ | 種類 | 版 | 内容 |
|---|---|---|---|
| [`bulk_state_queue`](bulk_state_queue/README_ja.md) | mod | 0.2.1 | 州を絞り込んで複数選択し、建設をまとめてキューに入れる |
| [`debt_payoff_monitor`](debt_payoff_monitor/README_ja.md) | mod | 0.3.0 | アウトライナーに「借金が元を取れているか」（税収の伸び・利払い・信用枠の使用率）を表示する |
| [`save_chronicle`](save_chronicle/README_ja.md) | ツール（Python） | 0.1.0 | セーブを集めて SQLite に入れ、年ごとのグラフと AAR 用の資料を作る |

使い方の詳細は各フォルダの `README_ja.md` を見てください。

## mod の入れ方

mod のフォルダ（`bulk_state_queue` や `debt_payoff_monitor`）を丸ごと次の場所に置き、ランチャーのプレイセットで有効にします。

```
Documents/Paradox Interactive/Victoria 3/mod/
```

開発中は、コピーの代わりにこのリポジトリのフォルダへのジャンクション（リンク）を置くと、編集がそのままゲームに反映されます。

```powershell
New-Item -ItemType Junction -Path "$env:USERPROFILE\Documents\Paradox Interactive\Victoria 3\mod\bulk_state_queue" -Target "<このリポジトリ>\bulk_state_queue"
```

## 生成スクリプト

各 mod の `tools/gen.py` は GUI やスクリプトの一部を生成します。生成結果もリポジトリに含めているので、mod を使うだけなら実行は不要です。

## 含めていないもの

セーブデータ、ログ、配布用 zip、`save_chronicle` が作るデータベースやレポートは `.gitignore` で除外しています。

## ライセンス

[MIT](LICENSE)
