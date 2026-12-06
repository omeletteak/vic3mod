# Generates gui/dpm_widget.gui + gui/outliner.gui for Debt Payoff Monitor. Usage: python gen.py <mod_dir> [<game_dir>] Expressions kept here so they stay consistent.
import sys, os
D = sys.argv[1]
P = "GetPlayer"
def tv(t):  return f"Abs_CFixedPoint(GetTrendValue({P}.{t}))"
def pv(t):  return f"Abs_CFixedPoint(GetPrevTrendValue({P}.{t}))"
def sub(a,b): return f"Subtract_CFixedPoint({a}, {b})"
# Add_CFixedPoint is not used anywhere in vanilla 1.15 gui, so build a+b from functions that are: a - (-b)
def add(a,b): return f"Subtract_CFixedPoint({a}, Negate_CFixedPoint({b}))"
def div(a,b): return f"Divide_CFixedPoint({a}, Max_CFixedPoint({b}, '(CFixedPoint)0.01'))"
ZERO = "'(CFixedPoint)0'"

TAX_NOW = add(f"{P}.GetIncomeTaxIncome", add(f"{P}.GetPollTaxIncome", add(f"{P}.PredictConsumptionTaxes", f"{P}.PredictDividendsTaxes")))
INT_NOW = f"Abs_CFixedPoint({P}.GetInterestPayment)"
INC_NOW = f"{P}.PredictWeeklyIncome"
D_TAX = sub(tv("GetTaxIncomeTrend"), pv("GetTaxIncomeTrend"))
D_INT = sub(tv("GetInterestExpenseTrend"), pv("GetInterestExpenseTrend"))
G_TAX = div(D_TAX, pv("GetTaxIncomeTrend"))
NET = sub(D_TAX, D_INT)
INT_SHARE_TAX = div(INT_NOW, TAX_NOW)
INT_SHARE_INC = div(INT_NOW, INC_NOW)
DEBT_RATIO = div(f"{P}.GetPrincipal", f"{P}.GetMaxCredit")
HAS_DEBT = f"GreaterThan_CFixedPoint({P}.GetPrincipal, {ZERO})"
TREND_READY = f"Not(IsEmpty({P}.GetTaxIncomeTrend))"
# Interest-rate breakdown: vanilla budget_panel.gui uses exactly this tooltip (shows modifiers such as journal effects).
RATE_TT = f"[{P}.GetInterestRateTooltip]"
# Warn when the yearly rate is above this (fraction; 0.06 = 6%). Edit to taste.
RATE_HIGH = f"GreaterThan_CFixedPoint({P}.GetYearlyInterestRate, '(CFixedPoint)0.06')"
# --- War reserve (v0.2) ---
# Credit-usage warning threshold, GUI-only (GetVariableSystem, not saved; resets to default on reload).
LEVELS = [50, 60, 70, 80, 90]
DEFAULT_LEVEL = 60
def is_level(n):
    h = f"GetVariableSystem.HasValue('dpm_thr', '{n}')"
    return f"Or(Not(GetVariableSystem.Exists('dpm_thr')), {h})" if n == DEFAULT_LEVEL else h
CREDIT_USE = f"Divide_CFixedPoint({P}.GetPrincipal, Max_CFixedPoint({P}.GetMaxCredit, '(CFixedPoint)0.01'))"
def over_level(n):
    return f"And({is_level(n)}, GreaterThan_CFixedPoint({CREDIT_USE}, '(CFixedPoint){n/100}'))"
OVER = over_level(LEVELS[0])
for n in LEVELS[1:]:
    OVER = f"Or({OVER}, {over_level(n)})"
# threshold stepper: init default, then step in an order that cannot cascade
INIT = f"[GetVariableSystem.SetIf('dpm_thr', '{DEFAULT_LEVEL}', Not(GetVariableSystem.Exists('dpm_thr')))]"
def step_clicks(up):
    pairs = list(zip(LEVELS, LEVELS[1:]))
    if up:   seq = [(a, b) for a, b in reversed(pairs)]
    else:    seq = [(b, a) for a, b in pairs]
    return [INIT] + [f"[GetVariableSystem.SetIf('dpm_thr', '{to}', GetVariableSystem.HasValue('dpm_thr', '{frm}'))]" for frm, to in seq]
# Buffer = gold reserves + remaining credit; burn = weekly deficit (predicted balance when negative)
# 1.15: no PredictWeeklyBalance data function (only a string-returning ...WithEconomyHealthHint), so income - expenses
BAL = f"Subtract_CFixedPoint({P}.PredictWeeklyIncome, {P}.GetWeeklyExpenses)"
IN_DEFICIT = f"LessThan_CFixedPoint({BAL}, {ZERO})"
BUFFER = add(f"Max_CFixedPoint({P}.GetGoldReserves, {ZERO})", f"Max_CFixedPoint({P}.GetRemainingCredit, {ZERO})")
WEEKS = f"Divide_CFixedPoint({BUFFER}, Max_CFixedPoint(Negate_CFixedPoint({BAL}), '(CFixedPoint)0.01'))"
# sub indicator (deferred design): GDP change per trend sample vs yearly interest rate
D_GDP = div(sub(tv("GetGDPTrend"), pv("GetGDPTrend")), pv("GetGDPTrend"))

def row(label, value, extra="", tooltip=None):
    tt = f'\n\t\t\t\t\ttooltip = "{tooltip}"\n\t\t\t\t\tusing = tooltip_below' if tooltip else ""
    return f'''
				flowcontainer = {{{tt}
					direction = horizontal
					spacing = 6
					ignoreinvisible = yes
					textbox = {{ size = {{ 92 20 }} align = left|nobaseline text = "{label}" }}
					textbox = {{ autoresize = yes align = left|nobaseline raw_text = "{value}" }}{extra}
				}}'''

def threshold_row():
    lv = "".join(f'''
					textbox = {{ visible = "[{is_level(n)}]" autoresize = yes align = left|nobaseline raw_text = "{n}%" }}''' for n in LEVELS)
    def btn(label, up):
        clicks = "".join(f'\n\t\t\t\t\t\tonclick = "{c}"' for c in step_clicks(up))
        return f'''
					button = {{
						using = default_button_action
						size = {{ 22 20 }}{clicks}
						textbox = {{ parentanchor = center align = center|nobaseline autoresize = yes raw_text = "{label}" }}
					}}'''
    return f'''
				flowcontainer = {{
					tooltip = "DPM_TT_THRESHOLD"
					using = tooltip_below
					direction = horizontal
					spacing = 6
					ignoreinvisible = yes
					textbox = {{ size = {{ 92 20 }} align = left|nobaseline text = "DPM_L_THRESHOLD" }}{btn("-", False)}{lv}{btn("+", True)}
				}}'''

def tb(raw, visible=None):
    v = f'\n\t\t\t\t\t\tvisible = "[{visible}]"' if visible else ""
    return f'''
					textbox = {{{v}
						autoresize = yes
						align = left|nobaseline
						raw_text = "{raw}"
					}}'''

gui = f'''# Debt Payoff Monitor (DPM) — an item in the outliner's "ongoing" list (inserted via gui/outliner.gui). GUI-only: no script, no on_action, no variables.
# Generated by tools/gen.py — edit that file and regenerate instead of editing here.
# UNTESTED IN GAME. Every data function below exists in the 1.12/1.13 data_type dump (tiger-tables),
# and the starred ones are also used in vanilla gui files (budget_panel.gui / graph_tooltips.gui / topbar.gui):
#   *GetInterestPayment *GetPrincipal *GetMaxCredit *GetCreditRatio *PredictWeeklyIncome *GetIncomeTaxIncome
#   *GetPollTaxIncome *PredictConsumptionTaxes *PredictDividendsTaxes *GetTaxIncomeTrend *GetTrendValue
#   *GetPrevTrendValue *GetGDP  GetInterestExpenseTrend GetYearlyInterestRate GetGDPTrend (dump only)

types dpm_types {{
	type dpm_box = widget {{
		name = "dpm_box"
		size = {{ 350 10 }}
		resizeparent = no

		background = {{
			using = default_background  # same solid panel as the vanilla outliner (dark_area_rounded is see-through)
			alpha = 1
		}}

		flowcontainer = {{
			name = "dpm_rows"
			direction = vertical
			spacing = 2
			margin = {{ 8 6 }}
			resizeparent = yes
			ignoreinvisible = yes

			### Header: click to collapse / expand (GUI-only variable, not saved)
			button = {{
				size = {{ 334 22 }}
				onclick = "[GetVariableSystem.Toggle('dpm_collapsed')]"
				tooltip = "DPM_TT_MAIN"
				using = tooltip_below
				textbox = {{
					parentanchor = left|vcenter
					autoresize = yes
					align = left|nobaseline
					text = "DPM_TITLE"
				}}
				### Verdict badge, always visible even when collapsed
				textbox = {{
					parentanchor = right|vcenter
					autoresize = yes
					align = right|nobaseline
					visible = "[And({TREND_READY}, GreaterThanOrEqualTo_CFixedPoint({NET}, {ZERO}))]"
					text = "DPM_VERDICT_GOOD"
				}}
				textbox = {{
					parentanchor = right|vcenter
					autoresize = yes
					align = right|nobaseline
					visible = "[And({TREND_READY}, LessThan_CFixedPoint({NET}, {ZERO}))]"
					text = "DPM_VERDICT_BAD"
				}}
				textbox = {{
					parentanchor = right|vcenter
					autoresize = yes
					align = right|nobaseline
					visible = "[Not({TREND_READY})]"
					text = "DPM_VERDICT_WAIT"
				}}
			}}

			### War-reserve warning: shown even when collapsed
			textbox = {{
				visible = "[{OVER}]"
				autoresize = yes
				align = left|nobaseline
				text = "DPM_WARN_CREDIT"
			}}

			flowcontainer = {{
				direction = vertical
				spacing = 2
				ignoreinvisible = yes
				visible = "[Not(GetVariableSystem.Exists('dpm_collapsed'))]"
{row("DPM_L_TAX", f"#variable @money![{TAX_NOW}|K]#!  ([{D_TAX}|=+K] / [{G_TAX}|=+%1])")}
{row("DPM_L_INTEREST", f"#N @money![{INT_NOW}|K]#!  ([{D_INT}|+K])", tooltip=RATE_TT)}
{row("DPM_L_INT_SHARE", f"#variable [{INT_SHARE_TAX}|%1]#! DPM_OF_TAX  /  [{INT_SHARE_INC}|%1] DPM_OF_INCOME")}
{row("DPM_L_NET", f"#bold [{NET}|=+K]#!")}
{row("DPM_L_DEBT", f"@money![{P}.GetPrincipal|K] / [{P}.GetMaxCredit|K]", extra=tb(f"(#variable [{DEBT_RATIO}|%0]#!)", visible=f"Not({OVER})") + tb(f"#N #bold ([{DEBT_RATIO}|%0])#!#!", visible=OVER))}
{threshold_row()}
{row("DPM_L_BUFFER", f"@money![{BUFFER}|K]", extra=tb(f"DPM_WEEKS_PREFIX#variable [{WEEKS}|0]#!DPM_WEEKS_SUFFIX", visible=IN_DEFICIT) + tb("DPM_SURPLUS", visible=f"Not({IN_DEFICIT})"), tooltip="DPM_TT_BUFFER")}
{row("DPM_L_RATE", f"#variable [{P}.GetYearlyInterestRate|%1]#!", extra=tb("", visible=RATE_HIGH).replace('raw_text = ""', 'text = "DPM_RATE_HIGH"'), tooltip=RATE_TT)}
{row("DPM_L_GDP", f"[{D_GDP}|=+%2]  (GDP [{P}.GetGDP|K])")}
			}}
		}}
	}}
}}

'''
# raw_text cannot hold loc keys; split those rows: replace inline loc words with literal text per language later.
gui = gui.replace("DPM_WEEKS_PREFIX", "").replace("DPM_WEEKS_SUFFIX", " wk").replace(" DPM_OF_TAX", " tax").replace(" DPM_OF_INCOME", " inc")
os.makedirs(f"{D}/gui", exist_ok=True)
open(f"{D}/gui/dpm_widget.gui", "w", encoding="utf-8-sig").write(gui)

# Outliner: copy the vanilla gui/outliner.gui and add one line to the "ongoing" list.
# This replaces a vanilla file: re-run this script after a game patch (and check other mods touching outliner.gui).
GAME = sys.argv[2] if len(sys.argv) > 2 else r"C:\Program Files (x86)\Steam\steamapps\common\Victoria 3\game"
src = open(os.path.join(GAME, "gui", "outliner.gui"), encoding="utf-8-sig", newline="").read()
ANCHOR = "outliner_election = {}"
assert src.count(ANCHOR) == 1, "outliner.gui changed: anchor 'outliner_election = {}' not found exactly once"
out = src.replace(ANCHOR, ANCHOR + "\n\t\t\t\tdpm_box = {}  # Debt Payoff Monitor (added by mod)")
open(f"{D}/gui/outliner.gui", "w", encoding="utf-8-sig", newline="").write(out)

L = {
 "japanese": {
  "DPM_TITLE": "#bold 借入の採算#!",
  "DPM_VERDICT_GOOD": "#P 効いている#!",
  "DPM_VERDICT_BAD": "#N 利払い優勢#!",
  "DPM_VERDICT_WAIT": "#weak データ待ち#!",
  "DPM_L_TAX": "税収/週",
  "DPM_L_INTEREST": "利払い/週",
  "DPM_L_INT_SHARE": "利払い比率",
  "DPM_L_NET": "伸びの差",
  "DPM_L_DEBT": "債務/上限",
  "DPM_L_RATE": "年利",
  "DPM_L_GDP": "GDP伸び",
  "DPM_RATE_HIGH": "#N 高金利#!",
  "DPM_L_THRESHOLD": "警告ライン",
  "DPM_L_BUFFER": "戦費余力",
  "DPM_SURPLUS": "#P 黒字#!",
  "DPM_WARN_CREDIT": "#N #bold 信用枠が警告ラインを超過：開戦されると危険#!#!",
  "DPM_TT_THRESHOLD": "信用枠の使用率（元本÷信用上限）がこの値を超えると、債務の行と見出し下が赤くなります。-/+ で 50〜90% を切り替え。設定はセーブされず、起動し直すと 60% に戻ります。",
  "DPM_TT_BUFFER": "金準備＋残りの信用枠。右の数字は「今の赤字ペースで何週もつか」（黒字なら『黒字』）。戦争中は動員・軍需品で赤字が膨らむので、平時の値より短くなります。",
 },
 "english": {
  "DPM_TITLE": "#bold Debt payoff#!",
  "DPM_VERDICT_GOOD": "#P paying off#!",
  "DPM_VERDICT_BAD": "#N interest wins#!",
  "DPM_VERDICT_WAIT": "#weak waiting#!",
  "DPM_L_TAX": "Tax/wk",
  "DPM_L_INTEREST": "Interest/wk",
  "DPM_L_INT_SHARE": "Int. share",
  "DPM_L_NET": "Growth gap",
  "DPM_L_DEBT": "Debt/limit",
  "DPM_L_RATE": "Yearly rate",
  "DPM_L_GDP": "GDP growth",
  "DPM_RATE_HIGH": "#N high#!",
  "DPM_L_THRESHOLD": "Warn at",
  "DPM_L_BUFFER": "War chest",
  "DPM_SURPLUS": "#P surplus#!",
  "DPM_WARN_CREDIT": "#N #bold Credit use above warning line: vulnerable to war#!#!",
  "DPM_TT_THRESHOLD": "When credit use (principal / credit limit) exceeds this, the debt row turns red. -/+ switches 50-90%. Not saved; resets to 60% on restart.",
  "DPM_TT_BUFFER": "Gold reserves + remaining credit. The number on the right is how many weeks that lasts at the current deficit. Wartime deficits are larger.",
 }}
TT = {
 "japanese": "#title 借入の採算モニター#!\\n"
  "\\n#bold 税収/週#!: 所得税+人頭税+消費税+配当税（予算画面と同じ内訳）。括弧内は税収グラフの直近2点の差と伸び率。"
  "\\n#bold 利払い/週#!: 現在の利払い額。括弧内は利払いグラフの直近2点の差。"
  "\\n#bold 利払い比率#!: 利払い ÷ 税収 (tax) / 利払い ÷ 総収入 (inc)。"
  "\\n#bold 伸びの差#!: 税収の増分 − 利払いの増分。プラスなら、借りて建てた分の税収増が利払い増を上回っている。"
  "\\n#bold 債務/上限#!: 元本 / 信用上限（％は上限の使用率。100％超で破産リスク）。"
  "\\n#bold 年利#!: 現在の年利。6％超で「高金利」表示。年利・利払いの行にカーソルを乗せると、利率の内訳（ジャーナル等の修正値）が出ます。"
  "\\n#bold GDP伸び#!: GDPグラフ直近2点の伸び（サブ指標。年利とは期間が違うので単純比較はしない）。"
  "\\n\\n見出しクリックで折りたたみ。",
 "english": "#title Debt payoff monitor#!\\n"
  "\\n#bold Tax/wk#!: income+poll+consumption+dividend taxes. Brackets: change and growth between the last two points of the tax graph."
  "\\n#bold Interest/wk#!: current interest payment. Brackets: change between the last two points of the interest graph."
  "\\n#bold Int. share#!: interest / tax, interest / total income."
  "\\n#bold Growth gap#!: tax increase minus interest increase. Positive means new revenue outpaces new interest."
  "\\n#bold Debt/limit#!: principal / credit limit."
  "\\n#bold Yearly rate#!: current rate, marked high above 6%. Hover the rate or interest row for the rate breakdown."
  "\\n#bold GDP growth#!: GDP change between the last two graph points (sub indicator; different period from the rate)."
  "\\n\\nClick the header to collapse.",
}
for lang, kv in L.items():
    p = f"{D}/localization/{lang}/dpm_l_{lang}.yml"
    os.makedirs(os.path.dirname(p), exist_ok=True)
    lines = [f"l_{lang}:"] + [f' {k}:0 "{v}"' for k, v in kv.items()] + [f' DPM_TT_MAIN:0 "{TT[lang]}"']
    open(p, "w", encoding="utf-8-sig").write("\n".join(lines) + "\n")
print("ok")
