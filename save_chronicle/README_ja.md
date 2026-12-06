# Save Chronicle（試作 v0.1.0）

Victoria 3 のセーブを集めて SQLite に入れ、**年ごとのグラフ（HTML）** と **AAR（戦記）を書かせるための資料** を作るツールです。
Python 3.9 以上だけで動きます（追加インストール不要）。

> 1.15.3 の実セーブ（ZIPテキスト形式、1894年のソ連）で probe し、config.json のキー名を合わせました（2026-12-06）。
> 金利（年利）はセーブに保存されていないため取れません。

## 0. 準備

### Python
Windows なら https://www.python.org/ から入れるか、PowerShell で `winget install Python.Python.3.12`。

### テキストセーブの作り方（重要）
ふつうのセーブはバイナリ形式で、中身を読むための対応表（トークン表）が公開されていません。
そのため、このツールは **テキスト形式のセーブ** を読みます。

1. ゲームを**終了した状態**で `Documents\Paradox Interactive\Victoria 3\pdx_settings.json` を開く
2. `"game": {` の中に `"save_file_format": "zip_text_all",` を1行足す（1.15 では設定画面に項目が出ないため直接書く）
3. ゲームを起動してセーブすると ZIP テキスト形式になる（クラウドセーブ・アイアンマンはこの設定より優先されるので使わない）
4. オートセーブの間隔を「毎月」か「毎年」にしておく

`-debug_mode` だけではテキストになりませんでした（1.15.3 で確認）。

バイナリのセーブを渡すと「このセーブはバイナリ形式です」と表示してスキップします。

## 1. probe で確認（最初の1回）

```powershell
cd <このフォルダ>
python vic3chron.py probe "C:\Users\<名前>\Documents\Paradox Interactive\Victoria 3\save games\autosave.v3"
```

表示されるもの：
- 日付とプレイヤー国の ID（見つからなければ `--tag RUS` を付けて再実行）
- 大きいブロックの一覧（大きすぎるものは読み飛ばします）
- GDP・債務・識字率などが取れたかどうか（「見つからず」が多ければ下の調整へ）
- 法律・戦争・ジャーナルなど「出来事」の候補の件数

`--grep literacy` のように付けると、その単語を含む値だけ表示できます。
**この probe の出力を Claude に貼ってもらえれば、config.json をこちらで直します。**

## 2. オートセーブを溜める（プレイ中に動かしておく）

オートセーブは上書きされるので、プレイ中はコピーを残す監視を動かしておきます。

```powershell
python vic3chron.py watch "C:\Users\<名前>\Documents\Paradox Interactive\Victoria 3\save games" D:\vic3_archive\russia
```

`autosave` で始まるファイルが更新されるたびに、日時つきで `D:\vic3_archive\russia` にコピーします。Ctrl+C で終了。
手動セーブも溜めたいときは `--pattern ".*"`。

## 3. SQLite に取り込む

```powershell
python vic3chron.py ingest D:\vic3_archive\russia --db russia.db
```

同じファイルは2回取り込みません（何度実行しても大丈夫）。1ファイルあたり数秒〜数十秒かかります。

## 4. グラフを作る

```powershell
python vic3chron.py report --db russia.db --out russia_report.html --game-dir "C:\Program Files (x86)\Steam\steamapps\common\Victoria 3"
```

`russia_report.html` をブラウザで開くと、GDP・人口・識字率・生活水準・債務・信用枠の使用率・年利・国庫・収支・イノベーション・威信・悪名・正統性のグラフが並びます。
グラフにカーソルを乗せると値が出ます。赤い点線は戦争の開始時期です。下に出来事の年表と数値の表があります。
`--game-dir` を付けると、法律名などをゲームの日本語ローカライズで表示します（なくても動きます）。

## 5. AAR を書かせる

```powershell
python vic3chron.py aar --db russia.db --out russia_aar.md --notes "ロシア→ソ連ルート。オスマンとの対立が続いた" --game-dir "C:\Program Files (x86)\Steam\steamapps\common\Victoria 3"
```

`russia_aar.md` の中身を Claude にそのまま貼れば、章立てされた日本語の戦記が返ってきます。
文体は `--style "新聞記事風"` のように変えられます。

## SQL で振り返る

`russia.db` はふつうの SQLite です（DB Browser for SQLite などで開けます）。

```sql
-- 信用枠の使用率が 90% を超えた日付
SELECT s.game_date, m.value FROM metrics m JOIN snapshots s ON s.id = m.snapshot_id
WHERE m.metric = 'credit_use' AND m.value > 0.9 ORDER BY s.game_date;
```

テーブル：
- `snapshots` … セーブ1つ＝1行（日付、国タグ）
- `metrics` … 名前つきの数値（gdp, debt, credit_use など）
- `raw_values` … プレイヤー国の全数値・文字列（パス付き）。あとから別の指標を作るとき用
- `rivals` … 全ての国の GDP・威信（順位用）
- `entities` … 法律・戦争・ジャーナルなど、プレイヤー国に関係するもの。年表はこの差分から作ります

## 調整のしかた（config.json）

- `metrics` … 指標ごとに、探すキー名の候補（`keys`）か、正確なパス（`paths`）を書きます。probe の「プレイヤー国の値」に出るパスをそのまま `paths` に書けば確実です
- 直したら `python vic3chron.py remap --db russia.db` で再計算（セーブの読み直し不要）
- `event_manager_regex` … 出来事を拾うブロック名
- `skip_top_level` … 重くて読み飛ばすブロック名

## わかっている制限

- バイナリのセーブ（通常・アイアンマン）は読めません。バイナリしかないときは、pdx.tools（ブラウザで動くセーブ解析サイト）がグラフ表示に対応しています
- セーブの中のキー名は 1.15 の実物で未確認です。probe の結果で config.json を直す前提です
- 法律が「施行中かどうか」を別フラグで持っている場合、年表の法律の行が正しく出ないことがあります（probe で確認して対応します）

## ファイル

- `vic3chron.py` … 本体
- `config.json` … キー名の対応づけ
- `tools/make_fake_saves.py` … テスト用のダミーセーブを作るスクリプト（`python tools/make_fake_saves.py fake` → `ingest fake`）
- `sample/` … ダミーセーブから作ったレポートと AAR 資料の見本
