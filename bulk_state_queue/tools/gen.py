# Bulk State Queue generator v0.2.1. Usage: python3 gen.py <output_dir>
import os, sys, json
OUT = sys.argv[1]
VERSION = "0.2.1"
def w(rel, text, bom=False):
    p = os.path.join(OUT, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8-sig' if bom else 'utf-8', newline='\n') as f: f.write(text)
def ind(s, n): return "\n".join(("\t"*n + l) if l.strip() else "" for l in s.split("\n"))

# ---------------------------------------------------------------- data
# Vanilla building keys, checked against the installed 1.15.3 game/common/buildings (2026-12-06)
BUILDINGS = """
building_food_industry building_textile_mill building_furniture_manufactory building_glassworks
building_tooling_workshop building_paper_mill building_chemical_plant building_synthetics_plant
building_steel_mill building_motor_industry building_automotive_industry building_shipyard
building_electrics_industry building_arms_industry building_artillery_foundry building_munition_plant
building_explosives_factory building_power_plant
building_iron_mine building_coal_mine building_lead_mine building_sulfur_mine building_gold_mine building_copper_mine
building_logging_camp building_fishing_wharf building_whaling_station building_oil_rig
building_wheat_farm building_rice_farm building_maize_farm building_millet_farm building_rye_farm
building_livestock_ranch building_cotton_plantation building_coffee_plantation building_tea_plantation
building_tobacco_plantation building_sugar_plantation building_dye_plantation building_opium_plantation
building_silk_plantation building_banana_plantation building_vineyard building_rubber_plantation
building_railway building_port building_university building_government_administration
building_construction_sector building_barrack building_naval_administration
""".split()
N = len(BUILDINGS)

# key: (trigger in state scope; $B$ = building; root = player country), ja, en, default_on
FILTERS = [
 ("can_build",   "can_construct_building = $B$",          "建設可能な州のみ",            "Can be built here", True),
 ("incorporated","is_incorporated = yes",                 "編入済みのみ",                "Incorporated only", False),
 ("homeland",    "is_homeland_of_country_cultures = root","主要文化の故地のみ",          "Homeland of primary cultures", False),
 ("coastal",     "is_coastal = yes",                      "沿岸州のみ",                  "Coastal only", False),
 ("no_capital",  "is_capital = no",                       "首都州を除く",                "Exclude capital", False),
 ("has_bld",     "has_building = $B$",                    "既にこの建物がある州のみ",    "Already has this building", False),
 ("no_bld",      "NOT = { has_building = $B$ }",          "この建物がない州のみ",        "Does not have this building", False),
 ("resource",    "has_potential_resource = $B$",          "この建物の資源がある州のみ",  "Has the resource for it", False),
 ("not_building","NOT = { any_scope_building = { is_building_type = $B$ is_under_construction = yes } }",
                                                          "この建物を建設中の州を除く",  "Not already constructing it", False),
 ("arable",      "free_arable_land >= 5",                 "空き耕作地5以上",            "Free arable land 5+", False),
 ("market",      "market_access >= 0.9",                  "市場アクセス90%以上",         "Market access 90%+", False),
 ("min_pop",     "state_population >= bsq_min_pop_abs_sv","人口が下限以上",              "Population at least the minimum", False),
 ("lv_cap",      "bsq_cur_level_sv < root.var:bsq_lv_cap", "現在レベルが上限未満",       "Current level below the cap", False),
]
# name: (default, min, max, ja, en)
STEPPERS = {
 "levels":  (1, 1, 100, "レベル数", "Levels"),
 "min_pop": (1, 0, 200, "人口下限(10万人)", "Min pop (100k)"),
 "lv_cap":  (10, 1, 300, "レベル上限", "Level cap"),
}
# name: (labels_ja, labels_en, default)  values are 1..n
ENUMS = {
 "fund":   (["政府建設", "民間建設（投資プール）", "即時建設（チート・実験的）"],
            ["Government", "Private (investment pool)", "Instant (cheat, experimental)"], 1),
 "lvmode": (["Nレベル追加", "目標レベルNまで"], ["Add N levels", "Up to level N"], 1),
 "sort":   (["並べ替えなし", "人口が多い順", "GDPが高い順", "対象建物レベルが低い順"],
            ["No sorting", "Population (high first)", "GDP (high first)", "Building level (low first)"], 1),
}
ENUM_JA = {"fund": "建設方式", "lvmode": "レベル指定", "sort": "並べ替え"}
ENUM_EN = {"fund": "Funding", "lvmode": "Level mode", "sort": "Sort"}
PRESETS = 5
PRESET_VARS = ["bidx"] + list(STEPPERS) + list(ENUMS)

def by_building(tmpl, joiner="OR"):
    """trigger: true if the chosen building index matches and tmpl holds for that building"""
    rows = "\n".join(f"\tAND = {{ root = {{ var:bsq_bidx = {i} }} {tmpl.replace('$B$', b)} }}" for i, b in enumerate(BUILDINGS, 1))
    return f"OR = {{\n{rows}\n}}"

# ---------------------------------------------------------------- metadata
w(".metadata/metadata.json", json.dumps({
  "name": "Bulk State Queue (BSQ)", "id": "bulk_state_queue", "version": VERSION,
  "supported_game_version": "1.15.*",
  "short_description": "Filter states, multi-select them and queue construction in bulk.",
  "tags": ["Gameplay", "GUI"], "relationships": [],
  "game_custom_data": {"multiplayer_synchronized": True}}, indent=2, ensure_ascii=False) + "\n")

# ---------------------------------------------------------------- triggers
T = ["# BSQ scripted triggers. State scope; root = the player country (scripted GUI root).",
     "# A filter is on when root has the variable bsq_f_<key>. Building = root.var:bsq_bidx.", ""]
for key, t, *_ in FILTERS:
    body = by_building(t) if "$B$" in t else t
    T.append(f"bsq_filter_{key}_ok = {{\n\ttrigger_if = {{\n\t\tlimit = {{ root = {{ has_variable = bsq_f_{key} }} }}\n{ind(body, 2)}\n\t}}\n}}\n")
T.append("bsq_state_matches_filters = {\n\towner = root\n\tNOT = { root = { is_target_in_variable_list = { name = bsq_excluded target = prev } } }\n"
         + "".join(f"\tbsq_filter_{k}_ok = yes\n" for k, *_ in FILTERS) + "}\n")
T.append("# Hard check at build time whatever the filters say (start_building_construction may not honour `possible`).\n"
         f"bsq_can_build_selected = {{\n{ind(by_building('can_construct_building = $B$'), 1)}\n}}\n")
w("common/scripted_triggers/bsq_triggers.txt", "\n".join(T), bom=True)

# ---------------------------------------------------------------- script values
cur = "\n".join(f"\t{'if' if i == 1 else 'else_if'} = {{\n\t\tlimit = {{ owner = {{ var:bsq_bidx = {i} }} has_building = {b} }}\n\t\tvalue = b:{b}.level\n\t}}"
                for i, b in enumerate(BUILDINGS, 1))
SV = f"""# Country-scope values are read by the GUI with GetPlayer.MakeScope.ScriptValue(...);
# state-scope values (bsq_cur_level_sv etc.) read the player's settings through owner.

# State scope: current level of the chosen building in this state (0 if none). Under-construction levels not counted.
bsq_cur_level_sv = {{
	value = 0
{cur}
}}
bsq_min_pop_abs_sv = {{
	value = owner.var:bsq_min_pop
	multiply = 100000
}}
bsq_sort_pop_sv = {{ value = state_population }}
bsq_sort_gdp_sv = {{ value = gdp }}
bsq_sort_lowlv_sv = {{
	value = 0
	subtract = bsq_cur_level_sv
}}

bsq_selected_count_sv = {{
	value = 0
	every_in_list = {{ variable = bsq_selected add = 1 }}
}}
bsq_candidate_count_sv = {{
	value = 0
	every_in_list = {{ variable = bsq_candidates add = 1 }}
}}
bsq_excluded_count_sv = {{
	value = 0
	every_in_list = {{ variable = bsq_excluded add = 1 }}
}}
"""
for name, (d, *_r) in list({"bidx": (1,)}.items()) + [(k, (v[0],)) for k, v in STEPPERS.items()] + [(k, (v[2],)) for k, v in ENUMS.items()]:
    SV += f"bsq_{name}_sv = {{\n\tvalue = {d}\n\tif = {{ limit = {{ has_variable = bsq_{name} }} value = var:bsq_{name} }}\n}}\n"
w("common/script_values/bsq_values.txt", SV, bom=True)

# ---------------------------------------------------------------- effects
init = ["bsq_init_effect = {"]
for name, d in [("bidx", 1)] + [(k, v[0]) for k, v in STEPPERS.items()] + [(k, v[2]) for k, v in ENUMS.items()]:
    init.append(f"\tif = {{ limit = {{ NOT = {{ has_variable = bsq_{name} }} }} set_variable = {{ name = bsq_{name} value = {d} }} }}")
init.append("\tif = { limit = { NOT = { has_variable = bsq_initialized } }\n\t\tset_variable = bsq_initialized\n"
            + "".join(f"\t\tset_variable = bsq_f_{k}\n" for k, *_, on in FILTERS if on) + "\t}\n}\n")

def add_cand(): return "save_temporary_scope_as = bsq_s\nroot = { add_to_variable_list = { name = bsq_candidates target = scope:bsq_s } }"
sorts = {2: "bsq_sort_pop_sv", 3: "bsq_sort_gdp_sv", 4: "bsq_sort_lowlv_sv"}
sort_branches = "\n".join(f"""else_if = {{
	limit = {{ var:bsq_sort = {n} }}
	ordered_scope_state = {{
		limit = {{ bsq_state_matches_filters = yes }}
		order_by = {sv}
		min = 0
		max = 999
		check_range_bounds = no
{ind(add_cand(), 2)}
	}}
}}""" for n, sv in sorts.items())

dispatch = "\n".join(f"{'if' if i == 1 else 'else_if'} = {{ limit = {{ root = {{ var:bsq_bidx = {i} }} }} bsq_queue_levels_effect = {{ B = {b} }} }}"
                     for i, b in enumerate(BUILDINGS, 1))

E = "# BSQ scripted effects.\n\n# Country scope. Defaults on first use.\n" + "\n".join(init) + f"""
# Country scope. Rebuilds bsq_candidates from the filters (sorted if asked), drops
# selected states that no longer match.
bsq_apply_filter_effect = {{
	bsq_init_effect = yes
	clear_variable_list = bsq_candidates
	if = {{
		limit = {{ var:bsq_sort = 1 }}
		every_scope_state = {{
			limit = {{ bsq_state_matches_filters = yes }}
{ind(add_cand(), 3)}
		}}
	}}
{ind(sort_branches, 1)}
	every_in_list = {{
		variable = bsq_selected
		limit = {{ NOT = {{ root = {{ is_target_in_variable_list = {{ name = bsq_candidates target = prev }} }} }} }}
		save_temporary_scope_as = bsq_s
		root = {{ remove_list_variable = {{ name = bsq_selected target = scope:bsq_s }} }}
	}}
}}

# State scope, root = country. Queues levels of $B$ by root.var:bsq_fund / bsq_lvmode.
bsq_queue_levels_effect = {{
	set_local_variable = {{ name = bsq_left value = root.var:bsq_levels }}
	if = {{
		limit = {{ root = {{ var:bsq_lvmode = 2 }} }}
		change_local_variable = {{ name = bsq_left subtract = bsq_cur_level_sv }}
	}}
	if = {{
		limit = {{ root = {{ var:bsq_fund = 1 }} }}
		while = {{
			limit = {{ local_var:bsq_left > 0 }}
			start_building_construction = $B$
			change_local_variable = {{ name = bsq_left subtract = 1 }}
		}}
	}}
	else_if = {{
		limit = {{ root = {{ var:bsq_fund = 2 }} }}
		while = {{
			limit = {{ local_var:bsq_left > 0 }}
			start_privately_funded_building_construction = $B$
			change_local_variable = {{ name = bsq_left subtract = 1 }}
		}}
	}}
	else_if = {{
		# Instant (cheat). EXPERIMENTAL: assumes create_building's level is the resulting level.
		limit = {{ root = {{ var:bsq_fund = 3 }} local_var:bsq_left > 0 }}
		set_local_variable = {{ name = bsq_total value = bsq_cur_level_sv }}
		change_local_variable = {{ name = bsq_total add = local_var:bsq_left }}
		create_building = {{
			building = $B$
			level = local_var:bsq_total
		}}
	}}
}}

# State scope, root = country.
bsq_queue_selected_building_effect = {{
	if = {{
		limit = {{ owner = root bsq_can_build_selected = yes }}
{ind(dispatch, 2)}
	}}
}}

# Country scope. The main action.
bsq_build_effect = {{
	bsq_init_effect = yes
	every_in_list = {{
		variable = bsq_selected
		bsq_queue_selected_building_effect = yes
	}}
	bsq_apply_filter_effect = yes
}}

bsq_bidx_step_effect = {{
	bsq_init_effect = yes
	change_variable = {{ name = bsq_bidx add = $STEP$ }}
	if = {{ limit = {{ var:bsq_bidx > {N} }} change_variable = {{ name = bsq_bidx subtract = {N} }} }}
	if = {{ limit = {{ var:bsq_bidx < 1 }} change_variable = {{ name = bsq_bidx add = {N} }} }}
	bsq_apply_filter_effect = yes
}}
bsq_bidx_set_effect = {{
	bsq_init_effect = yes
	set_variable = {{ name = bsq_bidx value = $I$ }}
	bsq_apply_filter_effect = yes
}}
"""
for name, (d, lo, hi, *_l) in STEPPERS.items():
    E += f"""bsq_{name}_step_effect = {{
	bsq_init_effect = yes
	change_variable = {{ name = bsq_{name} add = $STEP$ }}
	clamp_variable = {{ name = bsq_{name} min = {lo} max = {hi} }}
	bsq_apply_filter_effect = yes
}}
"""
for name, (lja, len_, d) in ENUMS.items():
    n = len(lja)
    E += f"""bsq_{name}_cycle_effect = {{
	bsq_init_effect = yes
	change_variable = {{ name = bsq_{name} add = 1 }}
	if = {{ limit = {{ var:bsq_{name} > {n} }} set_variable = {{ name = bsq_{name} value = 1 }} }}
	bsq_apply_filter_effect = yes
}}
"""
for k in range(1, PRESETS + 1):
    s = [f"bsq_preset_save_{k}_effect = {{", "\tbsq_init_effect = yes", f"\tset_variable = bsq_p{k}_used"]
    l = [f"bsq_preset_load_{k}_effect = {{", "\tbsq_init_effect = yes", f"\tif = {{\n\t\tlimit = {{ has_variable = bsq_p{k}_used }}"]
    for v in PRESET_VARS:
        s.append(f"\tset_variable = {{ name = bsq_p{k}_{v} value = var:bsq_{v} }}")
        l.append(f"\t\tset_variable = {{ name = bsq_{v} value = var:bsq_p{k}_{v} }}")
    for key, *_ in FILTERS:
        s.append(f"\tif = {{ limit = {{ has_variable = bsq_f_{key} }} set_variable = bsq_p{k}_f_{key} }}\n\telse = {{ remove_variable = bsq_p{k}_f_{key} }}")
        l.append(f"\t\tif = {{ limit = {{ has_variable = bsq_p{k}_f_{key} }} set_variable = bsq_f_{key} }}\n\t\telse = {{ remove_variable = bsq_f_{key} }}")
    s.append("}"); l.append("\t\tbsq_apply_filter_effect = yes\n\t}\n}")
    E += "\n" + "\n".join(s) + "\n" + "\n".join(l) + "\n"
w("common/scripted_effects/bsq_effects.txt", E, bom=True)

# ---------------------------------------------------------------- scripted guis
SG = ["# BSQ scripted GUIs. Root = the local player's country: GuiScope.SetRoot( GetPlayer.MakeScope ).End", ""]
def S(name, effect="", is_valid=None, is_shown=None, target=False):
    s = f"{name} = {{\n\tscope = country\n"
    if target: s += "\tsaved_scopes = { bsq_target }\n"
    if is_shown: s += f"\tis_shown = {{ {is_shown} }}\n"
    if is_valid: s += f"\tis_valid = {{ {is_valid} }}\n"
    s += (f"\teffect = {{\n{ind(effect, 2)}\n\t}}\n" if effect else "\teffect = { }\n") + "}\n"
    SG.append(s)
S("bsq_apply_filter", "bsq_apply_filter_effect = yes")
S("bsq_build", "bsq_build_effect = yes", is_valid="has_variable_list = bsq_selected")
S("bsq_build_one", "bsq_init_effect = yes\nscope:bsq_target = { bsq_queue_selected_building_effect = yes }\nbsq_apply_filter_effect = yes", target=True)
S("bsq_select_all", """bsq_init_effect = yes
every_in_list = {
	variable = bsq_candidates
	save_temporary_scope_as = bsq_s
	root = {
		if = {
			limit = { NOT = { is_target_in_variable_list = { name = bsq_selected target = scope:bsq_s } } }
			add_to_variable_list = { name = bsq_selected target = scope:bsq_s }
		}
	}
}""", is_valid="has_variable_list = bsq_candidates")
S("bsq_select_invert", """bsq_init_effect = yes
every_in_list = {
	variable = bsq_candidates
	save_temporary_scope_as = bsq_s
	root = {
		if = {
			limit = { is_target_in_variable_list = { name = bsq_selected target = scope:bsq_s } }
			remove_list_variable = { name = bsq_selected target = scope:bsq_s }
		}
		else = { add_to_variable_list = { name = bsq_selected target = scope:bsq_s } }
	}
}""", is_valid="has_variable_list = bsq_candidates")
S("bsq_clear_selection", "clear_variable_list = bsq_selected")
S("bsq_toggle_state", """if = {
	limit = { is_target_in_variable_list = { name = bsq_selected target = scope:bsq_target } }
	remove_list_variable = { name = bsq_selected target = scope:bsq_target }
}
else = { add_to_variable_list = { name = bsq_selected target = scope:bsq_target } }""", target=True)
S("bsq_state_selected", is_shown="is_target_in_variable_list = { name = bsq_selected target = scope:bsq_target }", target=True)
S("bsq_exclude_state", """add_to_variable_list = { name = bsq_excluded target = scope:bsq_target }
bsq_apply_filter_effect = yes""", target=True)
S("bsq_clear_excluded", "clear_variable_list = bsq_excluded\nbsq_apply_filter_effect = yes", is_valid="has_variable_list = bsq_excluded")
for st in (1, 5, -1, -5):
    S(f"bsq_bidx_{'next' if st > 0 else 'prev'}_{abs(st)}", f"bsq_bidx_step_effect = {{ STEP = {st} }}")
for i in range(1, N + 1):
    S(f"bsq_pick_b{i}", f"bsq_bidx_set_effect = {{ I = {i} }}")
for name in STEPPERS:
    for st in (1, 5, -1, -5):
        S(f"bsq_{name}_{'add' if st > 0 else 'sub'}_{abs(st)}", f"bsq_{name}_step_effect = {{ STEP = {st} }}")
for name in ENUMS:
    S(f"bsq_{name}_cycle", f"bsq_{name}_cycle_effect = yes")
for key, *_ in FILTERS:
    S(f"bsq_toggle_f_{key}", f"""bsq_init_effect = yes
if = {{ limit = {{ has_variable = bsq_f_{key} }} remove_variable = bsq_f_{key} }}
else = {{ set_variable = bsq_f_{key} }}
bsq_apply_filter_effect = yes""", is_shown=f"has_variable = bsq_f_{key}")   # is_shown = "checked"
for k in range(1, PRESETS + 1):
    S(f"bsq_preset_save_{k}", f"bsq_preset_save_{k}_effect = yes")
    S(f"bsq_preset_load_{k}", f"bsq_preset_load_{k}_effect = yes", is_valid=f"has_variable = bsq_p{k}_used")
w("common/scripted_guis/bsq_scripted_guis.txt", "\n".join(SG), bom=True)

# ---------------------------------------------------------------- GUI
R = "GuiScope.SetRoot( GetPlayer.MakeScope ).End"
RT = "GuiScope.SetRoot( GetPlayer.MakeScope ).AddScope( 'bsq_target', State.MakeScope ).End"
def btn(sgui, label, width=150, root=R, tooltip=None, extra=""):
    tt = f'tooltip = "{tooltip}"' if tooltip else f'tooltip = "[ScriptedGui.ExecuteTooltip( {root} )]"'
    return f"""button = {{
	using = default_button_action
	size = {{ {width} 28 }}
	datacontext = "[GetScriptedGui('{sgui}')]"
	onclick = "[ScriptedGui.Execute( {root} )]"
	enabled = "[ScriptedGui.IsValid( {root} )]"
	{tt}
{extra}	textbox = {{
		parentanchor = center
		align = center|nobaseline
		autoresize = yes
		max_width = {width - 8}
		{'text' if label.replace('_', '').isalnum() and label.isupper() else 'raw_text'} = "{label}"
	}}
}}"""
def row(*items, spacing=6):
    return "flowcontainer = {\n\tdirection = horizontal\n\tspacing = %d\n%s\n}" % (spacing, "\n".join(ind(i, 1) for i in items))
def label(text, width=150): return f'textbox = {{ size = {{ {width} 28 }} align = left|nobaseline text = "{text}" }}'
def header(text): return f'default_header = {{ blockoverride "text" {{ text = "{text}" }} }}'
def switch_text(sv, n, keyfmt, width):
    tbs = "\n".join(f"""textbox = {{
	visible = "[EqualTo_CFixedPoint( GetPlayer.MakeScope.ScriptValue('{sv}'), '(CFixedPoint){i}' )]"
	size = {{ {width} 28 }}
	align = center|nobaseline
	text = "{keyfmt.format(i)}"
}}""" for i in range(1, n + 1))
    return f"widget = {{\n\tsize = {{ {width} 28 }}\n{ind(tbs, 1)}\n}}"
def checkbox(sgui, text):
    return f"""button_checkbox_label = {{
	datacontext = "[GetScriptedGui('{sgui}')]"
	onclick = "[ScriptedGui.Execute( {R} )]"
	blockoverride "checkbox" {{ checked = "[ScriptedGui.IsShown( {R} )]" }}
	blockoverride "text" {{ text = "{text}" max_width = 300 }}
}}"""
def stepper(name):
    return row(label(f"BSQ_S_{name.upper()}", 130),
               btn(f"bsq_{name}_sub_5", "-5", 36), btn(f"bsq_{name}_sub_1", "-1", 36),
               f'textbox = {{ size = {{ 56 28 }} align = center|nobaseline text = "[GetPlayer.MakeScope.ScriptValue(\'bsq_{name}_sv\')|0]" }}',
               btn(f"bsq_{name}_add_1", "+1", 36), btn(f"bsq_{name}_add_5", "+5", 36))
def enum_row(name):
    n = len(ENUMS[name][0])
    return row(label(f"BSQ_E_{name.upper()}", 110), switch_text(f"bsq_{name}_sv", n, f"BSQ_E_{name.upper()}_{{}}", 230),
               btn(f"bsq_{name}_cycle", "BSQ_CHANGE", 80))
def vbox(*items, spacing=6, extra=""):
    return "flowcontainer = {\n\tdirection = vertical\n\tspacing = %d\n\tignoreinvisible = yes\n%s%s\n}" % (spacing, extra, "\n".join(ind(i, 1) for i in items))

picker_rows = [row(*[btn(f"bsq_pick_b{i}", f"BSQ_B_{i}", 150) for i in range(s, min(s + 3, N + 1))], spacing=4)
               for s in range(1, N + 1, 3)]
picker = vbox(*picker_rows, spacing=4, extra="\tvisible = \"[GetVariableSystem.Exists('bsq_picker')]\"\n")

building_sel = vbox(
    header("BSQ_H_BUILDING"),
    row(btn("bsq_bidx_prev_5", "<<", 34), btn("bsq_bidx_prev_1", "<", 30),
        switch_text("bsq_bidx_sv", N, "BSQ_B_{}", 250),
        btn("bsq_bidx_next_1", ">", 30), btn("bsq_bidx_next_5", ">>", 34)),
    row("""button = {
	using = default_button_action
	size = { 220 26 }
	onclick = "[GetVariableSystem.Toggle('bsq_picker')]"
	textbox = { parentanchor = center autoresize = yes align = center|nobaseline text = "BSQ_PICKER" }
}""", """button = {
	using = default_button_action
	size = { 220 26 }
	onclick = "[GetVariableSystem.Toggle('bsq_hide_settings')]"
	textbox = { parentanchor = center autoresize = yes align = center|nobaseline text = "BSQ_TOGGLE_SETTINGS" }
}"""),
    picker, extra="\tmargin = { 14 8 }\n")

settings = vbox(
    header("BSQ_H_HOW"), enum_row("fund"), enum_row("lvmode"), stepper("levels"),
    header("BSQ_H_FILTERS"), *[checkbox(f"bsq_toggle_f_{k}", f"BSQ_F_{k.upper()}") for k, *_ in FILTERS],
    stepper("min_pop"), stepper("lv_cap"),
    header("BSQ_H_SORT"), enum_row("sort"),
    header("BSQ_H_PRESETS"),
    *[row(label(f"BSQ_PRESET_{k}", 90), btn(f"bsq_preset_save_{k}", "BSQ_SAVE", 110), btn(f"bsq_preset_load_{k}", "BSQ_LOAD", 110))
      for k in range(1, PRESETS + 1)],
    extra="\tvisible = \"[Not( GetVariableSystem.Exists('bsq_hide_settings') )]\"\n")

states_head = vbox(
    header("BSQ_H_STATES"),
    row(btn("bsq_apply_filter", "BSQ_REFRESH", 100), btn("bsq_select_all", "BSQ_SELECT_ALL", 100),
        btn("bsq_select_invert", "BSQ_INVERT", 100), btn("bsq_clear_selection", "BSQ_CLEAR", 100)),
    row(btn("bsq_clear_excluded", "BSQ_CLEAR_EXCLUDED", 200)))

state_row = f"""type bsq_state_row = widget {{
	size = {{ 470 30 }}
	flowcontainer = {{
		parentanchor = left|vcenter
		direction = horizontal
		spacing = 4
		button_checkbox_label = {{
			datacontext = "[GetScriptedGui('bsq_state_selected')]"
			onclick = "[GetScriptedGui('bsq_toggle_state').Execute( {RT} )]"
			blockoverride "checkbox" {{ checked = "[ScriptedGui.IsShown( {RT} )]" }}
			blockoverride "text" {{ text = "[State.GetName]" max_width = 170 }}
		}}
		textbox = {{
			size = {{ 70 28 }}
			align = right|nobaseline
			text = "[State.GetPopulationSize|Kv]"
			tooltip = "BSQ_ROW_POP_TT"
		}}
		textbox = {{
			size = {{ 50 28 }}
			align = center|nobaseline
			text = "BSQ_ROW_LEVEL"
			tooltip = "BSQ_ROW_LEVEL_TT"
		}}
{ind(btn('bsq_build_one', 'BSQ_BUILD_ONE', 70, RT), 2)}
{ind(btn('bsq_exclude_state', 'BSQ_EXCLUDE', 60, RT, tooltip='BSQ_EXCLUDE_TT'), 2)}
	}}
}}"""

GUI = f"""# Bulk State Queue (BSQ) v{VERSION} — window + launcher. GENERATED by tools/gen.py: edit gen.py, not this file.
# Loaded through gui/scripted_widgets/bsq_widgets.txt (additive, no vanilla file replaced).
# UNTESTED IN GAME. Patterns copied from a working 1.12 mod (Timeline Extended).

types bsq_types {{
{ind(state_row, 1)}

	type bsq_panel = default_block_window {{
		name = "bsq_panel"
		blockoverride "window_header_name" {{ text = "BSQ_TITLE" }}
		blockoverride "header_back_button" {{ onclick = "[GetVariableSystem.Clear('bsq_open')]" }}
		blockoverride "header_close_button" {{ onclick = "[GetVariableSystem.Clear('bsq_open')]" }}

		blockoverride "fixed_top" {{
{ind(building_sel, 3)}
		}}

		blockoverride "scrollarea_content" {{
			flowcontainer = {{
				direction = vertical
				spacing = 6
				margin = {{ 14 4 }}
				ignoreinvisible = yes
{ind(settings, 4)}
{ind(states_head, 4)}
				flowcontainer = {{
					direction = vertical
					datamodel = "[GetPlayer.MakeScope.GetList('bsq_candidates')]"
					item = {{
						bsq_state_row = {{ datacontext = "[Scope.GetState]" }}
					}}
				}}
			}}
		}}

		blockoverride "fixed_bottom" {{
			flowcontainer = {{
				direction = vertical
				spacing = 4
				margin = {{ 14 8 }}
				textbox = {{ autoresize = yes text = "BSQ_COUNTS" }}
{ind(btn('bsq_build', 'BSQ_BUILD', 460, extra='	### Hotkey: see README. Shortcut names come from the game shortcuts file. UNTESTED.\n	# shortcut = "bsq_build"\n'), 4)}
			}}
		}}
	}}
}}

### Launcher: a small round button on the left edge. Position is a guess; tune in game.
widget = {{
	name = "bsq_launcher"
	layer = top
	parentanchor = top|left
	position = {{ 0 780 }}
	size = {{ 42 40 }}
	allow_outside = yes
	visible = "[And( GetMetaPlayer.GetPlayedOrObservedCountry.IsValid, Not( GetMetaPlayer.IsObserver ) )]"

	button_icon_round = {{
		size = {{ 40 40 }}
		tooltip = "BSQ_LAUNCHER_TT"
		onclick = "[GetVariableSystem.Toggle('bsq_open')]"
		onclick = "[GetScriptedGui('bsq_apply_filter').Execute( {R} )]"
		textbox = {{ parentanchor = center autoresize = yes text = "BSQ_LAUNCHER" }}
	}}
}}

### The window: a vanilla-style side panel on the left.
widget = {{
	name = "bsq_window"
	size = {{ 100% 100% }}
	layer = layer_ingame_menu
	visible = "[And( And( GetMetaPlayer.GetPlayedOrObservedCountry.IsValid, Not( GetMetaPlayer.IsObserver ) ), GetVariableSystem.Exists('bsq_open') )]"

	vbox = {{
		parentanchor = top|left
		layoutpolicy_horizontal = expanding
		layoutpolicy_vertical = expanding
		margin_top = 85
		hbox = {{
			layoutpolicy_horizontal = expanding
			layoutpolicy_vertical = expanding
			bsq_panel = {{}}
			expand = {{}}
		}}
	}}
}}
"""
w("gui/bsq_window.gui", GUI)
w("gui/scripted_widgets/bsq_widgets.txt",
  "# Bulk State Queue: created at startup on top of the HUD (additive).\ngui/bsq_window.gui = bsq_launcher\ngui/bsq_window.gui = bsq_window\n", bom=True)

# ---------------------------------------------------------------- localization
def counts(lang):
    c = "[GetPlayer.MakeScope.ScriptValue('bsq_candidate_count_sv')|0]"
    s = "[GetPlayer.MakeScope.ScriptValue('bsq_selected_count_sv')|0]"
    x = "[GetPlayer.MakeScope.ScriptValue('bsq_excluded_count_sv')|0]"
    return (f"候補 {c} 州 / 選択 {s} 州 / 除外 {x} 州" if lang == "ja" else f"Candidates {c} / Selected {s} / Excluded {x}")
lvl = "Lv [State.MakeScope.ScriptValue('bsq_cur_level_sv')|0]"
common = {
 "ja": [("BSQ_TITLE", "州フィルタ一括建設"), ("BSQ_LAUNCHER", "一括"), ("BSQ_LAUNCHER_TT", "州フィルタ一括建設を開く／閉じる"),
        ("BSQ_H_BUILDING", "建てる建物"), ("BSQ_PICKER", "一覧から選ぶ"), ("BSQ_TOGGLE_SETTINGS", "設定を隠す／表示"),
        ("BSQ_H_HOW", "建て方"), ("BSQ_H_FILTERS", "フィルタ"), ("BSQ_H_SORT", "並べ替え"), ("BSQ_H_PRESETS", "プリセット（このセーブ内に保存）"),
        ("BSQ_H_STATES", "対象州"), ("BSQ_REFRESH", "再フィルタ"), ("BSQ_SELECT_ALL", "全選択"), ("BSQ_INVERT", "選択反転"),
        ("BSQ_CLEAR", "選択解除"), ("BSQ_CLEAR_EXCLUDED", "除外リストをリセット"), ("BSQ_COUNTS", counts("ja")),
        ("BSQ_BUILD", "選択した州にまとめて建設"), ("BSQ_BUILD_ONE", "この州だけ"), ("BSQ_EXCLUDE", "除外"),
        ("BSQ_EXCLUDE_TT", "この州を以後の候補から外します（「除外リストをリセット」で戻せます）"),
        ("BSQ_ROW_LEVEL", lvl), ("BSQ_ROW_LEVEL_TT", "選んだ建物の現在レベル（建設中は含まない）"), ("BSQ_ROW_POP_TT", "人口"),
        ("BSQ_SAVE", "保存"), ("BSQ_LOAD", "読込"), ("BSQ_CHANGE", "切替")],
 "en": [("BSQ_TITLE", "Bulk State Queue"), ("BSQ_LAUNCHER", "BSQ"), ("BSQ_LAUNCHER_TT", "Open / close Bulk State Queue"),
        ("BSQ_H_BUILDING", "Building"), ("BSQ_PICKER", "Pick from list"), ("BSQ_TOGGLE_SETTINGS", "Hide / show settings"),
        ("BSQ_H_HOW", "How to build"), ("BSQ_H_FILTERS", "Filters"), ("BSQ_H_SORT", "Sorting"), ("BSQ_H_PRESETS", "Presets (saved in this save)"),
        ("BSQ_H_STATES", "States"), ("BSQ_REFRESH", "Refresh"), ("BSQ_SELECT_ALL", "Select all"), ("BSQ_INVERT", "Invert"),
        ("BSQ_CLEAR", "Clear"), ("BSQ_CLEAR_EXCLUDED", "Reset excluded list"), ("BSQ_COUNTS", counts("en")),
        ("BSQ_BUILD", "Build in all selected states"), ("BSQ_BUILD_ONE", "Only here"), ("BSQ_EXCLUDE", "Exclude"),
        ("BSQ_EXCLUDE_TT", "Hide this state from candidates (undo with Reset excluded list)"),
        ("BSQ_ROW_LEVEL", lvl), ("BSQ_ROW_LEVEL_TT", "Current level of the chosen building (not counting construction)"), ("BSQ_ROW_POP_TT", "Population"),
        ("BSQ_SAVE", "Save"), ("BSQ_LOAD", "Load"), ("BSQ_CHANGE", "Change")]}
for lang, langname in (("ja", "japanese"), ("en", "english")):
    rows = list(common[lang])
    rows += [(f"BSQ_PRESET_{k}", (f"スロット{k}" if lang == "ja" else f"Slot {k}")) for k in range(1, PRESETS + 1)]
    rows += [(f"BSQ_F_{k.upper()}", ja if lang == "ja" else en) for k, _t, ja, en, _d in FILTERS]
    rows += [(f"BSQ_S_{k.upper()}", v[3] if lang == "ja" else v[4]) for k, v in STEPPERS.items()]
    for name, (lja, len_, _d) in ENUMS.items():
        rows.append((f"BSQ_E_{name.upper()}", ENUM_JA[name] if lang == "ja" else ENUM_EN[name]))
        rows += [(f"BSQ_E_{name.upper()}_{i}", t) for i, t in enumerate(lja if lang == "ja" else len_, 1)]
    rows += [(f"BSQ_B_{i}", f"${b}$") for i, b in enumerate(BUILDINGS, 1)]
    w(f"localization/{langname}/bsq_l_{langname}.yml", f"l_{langname}:\n" + "".join(f' {k}: "{v}"\n' for k, v in rows), bom=True)
print("ok", N, "buildings,", len(FILTERS), "filters")
