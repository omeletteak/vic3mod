# Debt Payoff Monitor (DPM) — 借入の採算モニター v0.2.0

**状態: 未テスト（ゲーム内で一度も起動していません）。** GUI とローカライズだけの mod です（スクリプト・on_action・変数なし）。

## 何が出るか
アウトライナー（画面右）の「進行中」リストの末尾に常時出ます（v0.3.0 から。以前は画面右上の独立した箱）。見出しをクリックすると折りたたみ（判定バッジだけ残る）。

| 行 | 中身 | 使っている関数 |
|---|---|---|
| 見出しバッジ | 「効いている」(緑) / 「利払い優勢」(赤) / 「データ待ち」 | 下の「伸びの差」が 0 以上か |
| 税収/週 | 所得税+人頭税+消費税+配当税、(前回比 差 / 伸び率) | `GetIncomeTaxIncome` `GetPollTaxIncome` `PredictConsumptionTaxes` `PredictDividendsTaxes`、伸びは `GetTaxIncomeTrend` の `GetTrendValue` − `GetPrevTrendValue` |
| 利払い/週 | 利払い額 (前回比 差) | `GetInterestPayment`、伸びは `GetInterestExpenseTrend` |
| 利払い比率 | 利払い÷税収 / 利払い÷総収入 | `PredictWeeklyIncome` |
| 伸びの差 | 税収の増分 − 利払いの増分（**メイン指標**） | 上2つの差 |
| 債務/上限 | 元本 / 信用上限 (使用率%) | `GetPrincipal` `GetMaxCredit` |
| 警告ライン | 信用枠の使用率がこの値を超えると、債務の行と見出し下の警告が赤くなる。`-` `+` で 50/60/70/80/90%（初期値 60%、セーブされず再起動で 60% に戻る） | `GetVariableSystem`（GUI 内だけの変数、スクリプトなし） |
| 戦費余力 | 金準備＋残り信用枠と、「今の赤字ペースで何週もつか」。黒字なら「黒字」 | `GetGoldReserves` `GetRemainingCredit` `PredictWeeklyBalance` |
| 年利 | 現在の年利。6%超で「高金利」表示。**カーソルを乗せると利率の内訳**（ジャーナル等の修正値） | `GetYearlyInterestRate`、内訳は `GetInterestRateTooltip`（予算画面と同じツールチップ） |
| GDP伸び | サブ指標。GDPグラフ直近2点の伸び | `GetGDPTrend` `GetGDP` |

閾値 6% や表示行は `tools/gen.py` を編集 → `python3 tools/gen.py .` で再生成。

## 確認できたこと / 未確認のこと
| 項目 | 状態 | 根拠 |
|---|---|---|
| 上の関数がすべて Country に存在 | ✅ | ゲームの data_types ダンプ（tiger-tables, 1.13 対応） |
| `GetInterestPayment` `GetPrincipal` `GetMaxCredit` `PredictWeeklyIncome` 各税目 `GetInterestRateTooltip` の書き方 | ✅ | バニラ / Timeline Extended の `budget_panel.gui` で同じ形で使用 |
| `GetTrendValue` / `GetPrevTrendValue` で直近2点の比較 | ✅ | バニラ `states_panel.gui` が建物の現金トレンドで同じ使い方 |
| `GetTaxIncomeTrend` が税収グラフの値 | ✅ | バニラ `graph_tooltips.gui` |
| `gui/outliner.gui` をバニラ 1.15.3 からコピーして `dpm_box = {}` を1行追加 | ✅ 1.15.3 で確認 | バニラファイルの置き換えなので、ゲーム更新後や outliner.gui を触る他MODとの併用時は `python tools/gen.py <modフォルダ>` で再生成 |
| `GetInterestExpenseTrend` `GetYearlyInterestRate` `GetGDPTrend` | ⚠ 関数はあるがバニラでの使用例は未確認 | `GetYearlyInterestRate` が 0.09 形式か 9 形式か不明 → `|%1` 表示が 900% になったら直す |
| 「前回比」の期間（トレンドの1点が週か月か） | ⚠ 未確認 | 長期（前年比）にしたいなら下の「次の段階」 |
| 利払いトレンドの符号（支出がマイナスで記録されていないか） | ⚠ 未確認 | 念のため `Abs_CFixedPoint` で絶対値を取っている |
| 書式指定 `|K` `|%1` `|=+K`（色付き符号） | ⚠ 一部推測 | `|K` `|%1` `|D+=` はバニラにあり。組み合わせは要確認 |
| 位置 `{ -12 110 }`、トップバーとの重なり | ⚠ 未確認 | 要調整 |
| 1つのボタンに `onclick` を複数書いて順に実行（警告ラインの -/+） | ⚠ 未確認 | Jomini の GUI では一般的な書き方だが、この mod では未テスト |
| 戦費余力の週数（赤字ペースは平時の予測値） | ⚠ 目安 | 戦争中は動員や軍需品で赤字が増えるので実際はもっと短い |
| 実績（アチーブメント） | ⚠ 未確認 | GUI とローカライズだけなのでチェックサムに影響しない可能性が高いが未検証。ken さんは無効化でも可とのこと |

## AI は債務を見ているか（バニラ `common/defines/00_ai.txt` より）
- `DIPLO_PLAY_CONFIDENCE_FROM_ENEMY_DEBT_LEVEL = 10`：相手の債務水準100%で、外交プレイでの AI の自信が +10（比例と思われる。70%なら約 +7）
- `DIPLO_PLAY_CONFIDENCE_FROM_ENEMY_BANKRUPTCY = 10`：相手が破産状態なら +10
- `DIPLO_PLAY_CONFIDENCE_FROM_ENEMY_CONFLICTS = 25`：相手が別の戦争中なら +25（こちらの方が大きい）
- 70% のような段差はなく直線的。効いてくるのは「債務不履行に落ちる前に戦争を耐えられるか」なので、警告ラインと戦費余力（週数）を併用する想定
- ⚠ 参照したバニラファイルのバージョンは未確認（最新版で値が変わっている可能性あり）

## 次の段階（必要なら）
- **前年比の伸び**: GUI だけでは過去値を持てないので、`on_monthly_pulse_country` で `total_income` / 税収を国の変数リストに12か月分ためるスクリプトを足す（ここからはスクリプト追加になり、実績は確実に無効）。
- **r vs g（サブ）**: 前年比 GDP が取れれば年利と並べて比較できる。

## 自宅でのテスト手順
1. このフォルダを `Documents/Paradox Interactive/Victoria 3/mod/debt_payoff_monitor` に置く
2. ランチャーで有効化、`-debug_mode` 付きで起動
3. `logs/error.log` を `dpm` で検索
4. 予算画面の数値（税収・利払い・元本・信用上限・利率）と箱の数値が合っているか見る
5. スクショかエラーログを送ってくれれば直します
