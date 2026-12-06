#!/usr/bin/env python3
"""Victoria 3 save chronicle: saves -> SQLite -> charts (HTML) + AAR prompt.

Python 3.9+ standard library only. Reads PLAIN-TEXT saves (debug-mode saves);
binary/ironman saves are detected and rejected with an explanation.

Commands:
  watch   <autosave_dir> <archive_dir>   copy every new autosave into an archive
  probe   <save>                         show what the parser sees (for tuning config)
  ingest  <save|dir>... --db campaign.db parse saves into SQLite
  remap   --db campaign.db               recompute metrics after editing config.json
  report  --db campaign.db --out report.html
  aar     --db campaign.db --out aar_prompt.md
"""
import argparse
import hashlib
import html
import io
import json
import math
import os
import re
import shutil
import sqlite3
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "config.json")

# --------------------------------------------------------------------------
# Loading the save
# --------------------------------------------------------------------------

class BinarySaveError(Exception):
    pass


BINARY_HELP = (
    "このセーブはバイナリ形式です。このツールはテキスト形式のセーブだけ読めます。\n"
    "README_ja.md の「テキストセーブの作り方」を見て、-debug_mode で起動して保存し直してください。"
)


def load_gamestate(path):
    """Return gamestate text as bytes."""
    with open(path, "rb") as f:
        raw = f.read()
    body = raw
    if raw[:3] == b"SAV":
        nl = raw.find(b"\n")
        body = raw[nl + 1:] if nl >= 0 else b""
    if b"PK\x03\x04" in raw[:4096] or raw[:2] == b"PK":
        zf = zipfile.ZipFile(io.BytesIO(raw))
        names = zf.namelist()
        name = "gamestate" if "gamestate" in names else names[0]
        body = zf.read(name)
    if not looks_like_text(body):
        raise BinarySaveError(BINARY_HELP)
    return body


def looks_like_text(b):
    head = b[:4096]
    if not head:
        return False
    if head.count(b"\x00") > 0:
        return False
    printable = sum(1 for c in head if c in (9, 10, 13) or 32 <= c < 127 or c >= 0xC0 or 0x80 <= c < 0xC0)
    return printable / len(head) > 0.97 and b"=" in head


# --------------------------------------------------------------------------
# Clausewitz text parser
# --------------------------------------------------------------------------

TOKEN = re.compile(rb'\s*(?:#[^\n]*\s*)*("(?:[^"\\]|\\.)*"|[{}]|[<>!=]=|[=<>]|[^\s{}=<>"#]+)')
BRACE = re.compile(rb'"(?:[^"\\]|\\.)*"|[{}]')
NUM = re.compile(r"^-?\d+(\.\d+)?$")
OPS = {"=", "<", ">", "<=", ">=", "!=", "=="}


class Multi(list):
    """Values of a key that appears several times in one block."""


class Tokens:
    def __init__(self, data, pos=0):
        self.data = data
        self.pos = pos
        self.buf = None

    def next(self):
        if self.buf is not None:
            t, self.buf = self.buf, None
            return t
        m = TOKEN.match(self.data, self.pos)
        if not m:
            return None
        self.pos = m.end()
        return m.group(1).decode("utf-8", "replace")

    def peek(self):
        if self.buf is None:
            self.buf = self.next()
        return self.buf


def scalar(t):
    if t.startswith('"'):
        return t[1:-1]
    if NUM.match(t):
        return float(t) if "." in t else int(t)
    return t


def parse_block(tk):
    """Called after '{'. Returns dict or list."""
    d = {}
    items = []
    while True:
        t = tk.next()
        if t is None or t == "}":
            break
        if t == "{":
            items.append(parse_block(tk))
            continue
        nxt = tk.peek()
        if nxt in OPS:
            tk.next()
            val = parse_value(tk)
        elif nxt == "{" and not t.startswith('"'):
            tk.next()
            val = parse_block(tk)
        else:
            items.append(scalar(t))
            continue
        key = scalar(t)
        key = str(key)
        if key in d:
            cur = d[key]
            if isinstance(cur, Multi):
                cur.append(val)
            else:
                d[key] = Multi([cur, val])
        else:
            d[key] = val
    if d:
        if items:
            d["_list"] = items
        return d
    return items


def parse_value(tk):
    t = tk.next()
    if t == "{":
        return parse_block(tk)
    if t is None:
        return None
    if tk.peek() == "{" and not t.startswith('"') and not NUM.match(t):
        # tagged value like rgb { 1 2 3 }
        tk.next()
        return {"_tag": t, "_value": parse_block(tk)}
    return scalar(t)


def skip_block(data, pos):
    """pos is just after '{'. Return position after the matching '}'."""
    depth = 1
    for m in BRACE.finditer(data, pos):
        s = m.group(0)
        if s == b"{":
            depth += 1
        elif s == b"}":
            depth -= 1
            if depth == 0:
                return m.end()
    return len(data)


def parse_top(data, skip_keys, max_block_mb, log=None):
    """Parse top level. Blocks named in skip_keys or bigger than max_block_mb are skipped.
    Returns (dict, sizes) where sizes maps key -> bytes."""
    out = {}
    sizes = {}
    tk = Tokens(data)
    limit = max_block_mb * 1024 * 1024
    while True:
        t = tk.next()
        if t is None:
            break
        if t in ("{", "}"):
            continue
        nxt = tk.peek()
        if nxt in OPS:
            tk.next()
            nxt = tk.peek()
        if nxt == "{":
            tk.next()
            start = tk.pos
            key = scalar(t)
            key = str(key)
            if key in skip_keys:
                end = skip_block(data, start)
                sizes[key] = end - start
                tk = Tokens(data, end)
                continue
            # measure first (cheap), then parse if small enough
            end = skip_block(data, start)
            sizes[key] = end - start
            if end - start > limit:
                tk = Tokens(data, end)
                continue
            t0 = time.time()
            val = parse_block(Tokens(data, start))
            if log and time.time() - t0 > 5:
                log(f"  {key}: {time.time()-t0:.1f}s")
            tk = Tokens(data, end)
            if key in out:
                out[key] = Multi([out[key], val]) if not isinstance(out[key], Multi) else out[key] + [val]
            else:
                out[key] = val
        elif nxt is not None:
            tk.next()
            out[str(scalar(t))] = scalar(nxt) if nxt not in ("{", "}") else None
    return out, sizes


# --------------------------------------------------------------------------
# Interpreting the gamestate
# --------------------------------------------------------------------------

DATE_RE = re.compile(r"^(\d{1,4})\.(\d{1,2})\.(\d{1,2})")


def norm_date(s):
    m = DATE_RE.match(str(s or ""))
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    return f"{y:04d}-{mo:02d}-{d:02d}"


def database(block):
    """Return the id->entry dict of a manager block."""
    if isinstance(block, dict):
        if isinstance(block.get("database"), dict):
            return block["database"]
        if block and all(k.isdigit() for k in block.keys() if k != "_list"):
            return block
    return {}


def get_path(obj, path):
    cur = obj
    for p in path.split("."):
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        else:
            return None
    return cur


def find_date(gs, fallback=None):
    for p in ("date", "meta_data.game_date", "meta_data.date", "game_date"):
        v = get_path(gs, p)
        if v is not None and norm_date(v):
            return norm_date(v)
    return fallback


def find_player(gs, countries, tag_override=None):
    if tag_override:
        for cid, c in countries.items():
            if isinstance(c, dict) and str(c.get("definition")) == tag_override:
                return cid
    for p in ("played_country.country", "player_country", "played_country"):
        v = get_path(gs, p)
        if isinstance(v, (int, str)) and str(v) in countries:
            return str(v)
    pm = database(gs.get("player_manager"))
    for e in pm.values():
        if isinstance(e, dict) and str(e.get("country")) in countries:
            return str(e.get("country"))
    for p in ("meta_data.player_country_name", "meta_data.player_country", "meta_data.country"):
        tag = get_path(gs, p)
        if tag:
            for cid, c in countries.items():
                if isinstance(c, dict) and str(c.get("definition")) == str(tag):
                    return cid
    return None


SKIP_SEG = {"channels", "values", "value", "current", "[last]"}


def flatten(obj, prefix="", out=None, depth=0, max_depth=6):
    """Flatten into {path: number|str}. Numeric lists keep only their last element."""
    if out is None:
        out = {}
    if depth > max_depth:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            flatten(v, f"{prefix}.{k}" if prefix else k, out, depth + 1, max_depth)
    elif isinstance(obj, list):
        if obj and all(isinstance(x, (int, float)) for x in obj):
            out[prefix + "[last]"] = obj[-1]
        elif isinstance(obj, Multi) or (obj and isinstance(obj[-1], dict)):
            if len(obj) <= 3:
                for i, v in enumerate(obj):
                    flatten(v, f"{prefix}.{i}", out, depth + 1, max_depth)
    elif isinstance(obj, (int, float, str)):
        out[prefix] = obj
    return out


def semantic_key(path):
    segs = [s for s in re.split(r"\.|(?=\[last\])", path) if s]
    segs = [s for s in segs if s not in SKIP_SEG and not s.isdigit()]
    return segs[-1] if segs else path


def compute_metrics(flat, metric_cfg):
    """flat: {path: value}. Returns {metric: value}."""
    by_key = {}
    for path, v in flat.items():
        if isinstance(v, (int, float)):
            by_key.setdefault(semantic_key(path), []).append((path.count("."), len(path), path, v))
    out = {}
    for name, spec in metric_cfg.items():
        if "derive" in spec:
            continue
        for cand in spec.get("paths", []):
            if cand in flat and isinstance(flat[cand], (int, float)):
                out[name] = float(flat[cand])
                break
        else:
            for cand in spec.get("keys", []):
                if cand in by_key:
                    out[name] = float(sorted(by_key[cand])[0][3])
                    break
    for name, spec in metric_cfg.items():
        if "derive" in spec:
            try:
                val = eval(spec["derive"], {"__builtins__": {}}, dict(out))
                if val is not None:
                    out[name] = float(val)
            except Exception:
                pass
    return out


def label_of(entry, label_keys):
    if not isinstance(entry, dict):
        return str(entry)
    for k in label_keys:
        v = entry.get(k)
        if v is None:
            continue
        if isinstance(v, dict):
            for kk in ("key", "custom", "name", "type", "first", "_value"):
                if isinstance(v.get(kk), (str, int)):
                    return str(v[kk])
            continue
        if isinstance(v, (str, int, float)):
            return str(v)
    return ""


def refs_country(entry, cid, ref_re, depth=0):
    if depth > 2 or not isinstance(entry, dict):
        return False
    for k, v in entry.items():
        if ref_re.search(k):
            if str(v) == cid:
                return True
            if isinstance(v, list) and any(str(x) == cid for x in v if not isinstance(x, (dict, list))):
                return True
            if isinstance(v, dict) and (cid in v or any(str(x) == cid for x in v.values() if not isinstance(x, (dict, list)))):
                return True
        if isinstance(v, dict) and refs_country(v, cid, ref_re, depth + 1):
            return True
        if isinstance(v, Multi):
            for x in v:
                if isinstance(x, dict) and refs_country(x, cid, ref_re, depth + 1):
                    return True
    return False


def character_name(gs, char_id, cfg):
    if char_id is None:
        return None
    for mgr in cfg["character_managers"]:
        db = database(gs.get(mgr))
        ch = db.get(str(char_id))
        if isinstance(ch, dict):
            parts = []
            for k in ("first_name", "last_name"):
                v = ch.get(k)
                if isinstance(v, dict):
                    v = v.get("key") or v.get("name")
                if v:
                    parts.append(str(v))
            if parts:
                return " ".join(parts)
    return None


def analyze(path, cfg, tag=None, log=print):
    t0 = time.time()
    data = load_gamestate(path)
    log(f"  {len(data)/1e6:.1f} MB を読み込み")
    gs, sizes = parse_top(data, set(cfg["skip_top_level"]), cfg["max_block_mb"], log)
    del data
    countries = database(gs.get("country_manager")) or database(gs.get("countries"))
    date = find_date(gs)
    player = find_player(gs, countries, tag)
    res = {"file": os.path.basename(path), "date": date, "player": player, "sizes": sizes,
           "flat": {}, "entities": [], "rivals": {}, "seconds": 0}
    if player is None:
        res["seconds"] = time.time() - t0
        res["gs_keys"] = list(gs.keys())
        return res
    pc = countries[player]
    res["flat"] = flatten(pc, max_depth=cfg["flatten_depth"])
    for f in cfg["character_fields"]:
        name = character_name(gs, pc.get(f), cfg)
        if name:
            res["flat"][f + "_name"] = name
    # other countries: metrics only, for rankings
    for cid, c in countries.items():
        if not isinstance(c, dict):
            continue
        m = compute_metrics(flatten(c, max_depth=cfg["flatten_depth"]), {
            k: v for k, v in cfg["metrics"].items() if k in cfg["rank_metrics"]})
        if m:
            res["rivals"][str(c.get("definition", cid))] = m
    # player-related entities in other managers (laws, wars, journals...)
    ref_re = re.compile(cfg["country_ref_regex"])
    ev_re = re.compile(cfg["event_manager_regex"])
    for mgr, block in gs.items():
        if mgr in ("country_manager", "countries") or not ev_re.search(mgr):
            continue
        for eid, e in database(block).items():
            if isinstance(e, dict) and refs_country(e, player, ref_re):
                res["entities"].append((mgr, str(eid), label_of(e, cfg["label_keys"])))
    res["seconds"] = time.time() - t0
    return res


# --------------------------------------------------------------------------
# SQLite
# --------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots(
  id INTEGER PRIMARY KEY, file TEXT, sha1 TEXT UNIQUE, game_date TEXT,
  player_id TEXT, tag TEXT, ingested_at TEXT);
CREATE TABLE IF NOT EXISTS raw_values(
  snapshot_id INTEGER, path TEXT, num REAL, txt TEXT);
CREATE INDEX IF NOT EXISTS raw_by_snap ON raw_values(snapshot_id);
CREATE TABLE IF NOT EXISTS metrics(
  snapshot_id INTEGER, metric TEXT, value REAL, PRIMARY KEY(snapshot_id, metric));
CREATE TABLE IF NOT EXISTS rivals(
  snapshot_id INTEGER, tag TEXT, metric TEXT, value REAL);
CREATE TABLE IF NOT EXISTS entities(
  snapshot_id INTEGER, manager TEXT, entity_id TEXT, label TEXT);
"""


def open_db(path):
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db


def sha1_of(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def store(db, res, sha, cfg):
    flat = res["flat"]
    cur = db.execute(
        "INSERT INTO snapshots(file, sha1, game_date, player_id, tag, ingested_at) VALUES(?,?,?,?,?,datetime('now'))",
        (res["file"], sha, res["date"], res["player"], str(flat.get("definition", ""))))
    sid = cur.lastrowid
    db.executemany("INSERT INTO raw_values VALUES(?,?,?,?)", [
        (sid, p, v if isinstance(v, (int, float)) else None, v if isinstance(v, str) else None)
        for p, v in flat.items()])
    for m, v in compute_metrics(flat, cfg["metrics"]).items():
        db.execute("INSERT OR REPLACE INTO metrics VALUES(?,?,?)", (sid, m, v))
    for tag, ms in res["rivals"].items():
        db.executemany("INSERT INTO rivals VALUES(?,?,?,?)", [(sid, tag, k, v) for k, v in ms.items()])
    db.executemany("INSERT INTO entities VALUES(?,?,?,?)", [(sid, *e) for e in res["entities"]])
    db.commit()
    return sid


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def load_cfg(path):
    with open(path or DEFAULT_CONFIG, encoding="utf-8") as f:
        return json.load(f)


def iter_saves(paths):
    for p in paths:
        if os.path.isdir(p):
            for name in sorted(os.listdir(p)):
                if name.lower().endswith(".v3"):
                    yield os.path.join(p, name)
        else:
            yield p


def cmd_ingest(a):
    cfg = load_cfg(a.config)
    db = open_db(a.db)
    ok = 0
    for path in iter_saves(a.saves):
        sha = sha1_of(path)
        if db.execute("SELECT 1 FROM snapshots WHERE sha1=?", (sha,)).fetchone():
            print(f"skip（取り込み済み）: {path}")
            continue
        print(f"解析中: {path}")
        try:
            res = analyze(path, cfg, a.tag)
        except BinarySaveError as e:
            print("  " + str(e).replace("\n", "\n  "))
            continue
        if res["player"] is None:
            print("  プレイヤー国が見つかりませんでした。--tag RUS のように指定してください。")
            print("  トップレベルのキー:", ", ".join(res.get("gs_keys", [])[:60]))
            continue
        store(db, res, sha, cfg)
        ok += 1
        print(f"  {res['date']} {res['flat'].get('definition','?')} "
              f"数値{len(res['flat'])}件 / 出来事候補{len(res['entities'])}件 ({res['seconds']:.0f}秒)")
    print(f"{ok} 件を取り込みました -> {a.db}")


def cmd_probe(a):
    cfg = load_cfg(a.config)
    res = analyze(a.save, cfg, a.tag)
    print(f"日付: {res['date']}  プレイヤー国ID: {res['player']}")
    print("\n[トップレベルのブロック（大きい順, MB）]")
    for k, v in sorted(res["sizes"].items(), key=lambda kv: -kv[1])[:40]:
        flag = "skip" if k in cfg["skip_top_level"] or v > cfg["max_block_mb"] * 2**20 else ""
        print(f"  {k:40s} {v/2**20:8.2f} {flag}")
    if res["player"] is None:
        print("プレイヤー国が見つかりません。--tag を指定してください。")
        return
    print("\n[メトリクス（config.json の対応づけ結果）]")
    met = compute_metrics(res["flat"], cfg["metrics"])
    for name in cfg["metrics"]:
        print(f"  {name:22s} {met.get(name, '— 見つからず')}")
    print("\n[出来事の候補（マネージャー別件数）]")
    counts = {}
    for m, _, _ in res["entities"]:
        counts[m] = counts.get(m, 0) + 1
    for m, n in sorted(counts.items()):
        print(f"  {m:40s} {n}")
    pat = re.compile(a.grep, re.I) if a.grep else None
    print("\n[プレイヤー国の値（--grep で絞り込み）]")
    for p, v in sorted(res["flat"].items()):
        if pat is None or pat.search(p):
            print(f"  {p} = {v}")


def cmd_remap(a):
    cfg = load_cfg(a.config)
    db = open_db(a.db)
    db.execute("DELETE FROM metrics")
    for (sid,) in db.execute("SELECT id FROM snapshots").fetchall():
        flat = {p: (n if n is not None else t) for p, n, t in
                db.execute("SELECT path, num, txt FROM raw_values WHERE snapshot_id=?", (sid,))}
        for m, v in compute_metrics(flat, cfg["metrics"]).items():
            db.execute("INSERT OR REPLACE INTO metrics VALUES(?,?,?)", (sid, m, v))
    db.commit()
    print("メトリクスを再計算しました。")


def cmd_watch(a):
    os.makedirs(a.archive, exist_ok=True)
    seen = {}
    print(f"監視中: {a.autosave_dir} -> {a.archive}（Ctrl+C で終了）")
    while True:
        try:
            for name in os.listdir(a.autosave_dir):
                if not name.lower().endswith(".v3") or (a.pattern and not re.search(a.pattern, name)):
                    continue
                p = os.path.join(a.autosave_dir, name)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                key = (st.st_mtime, st.st_size)
                if seen.get(p) == key:
                    continue
                if p in seen and time.time() - st.st_mtime < 5:
                    continue  # still being written
                first = p not in seen
                seen[p] = key
                if first and not a.copy_existing:
                    continue
                stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(st.st_mtime))
                dst = os.path.join(a.archive, f"{os.path.splitext(name)[0]}_{stamp}.v3")
                if not os.path.exists(dst):
                    shutil.copy2(p, dst)
                    print(f"保存: {dst}")
        except KeyboardInterrupt:
            break
        try:
            time.sleep(a.interval)
        except KeyboardInterrupt:
            break


# --------------------------------------------------------------------------
# Reading the DB for report / AAR
# --------------------------------------------------------------------------

def load_series(db):
    snaps = db.execute("SELECT id, game_date, tag FROM snapshots WHERE game_date IS NOT NULL ORDER BY game_date").fetchall()
    rows = []
    for sid, date, tag in snaps:
        m = dict(db.execute("SELECT metric, value FROM metrics WHERE snapshot_id=?", (sid,)).fetchall())
        rows.append({"id": sid, "date": date, "tag": tag, "m": m})
    return rows


def load_loc(game_dir, lang):
    loc = {}
    if not game_dir:
        return loc
    base = os.path.join(game_dir, "game", "localization", lang)
    if not os.path.isdir(base):
        base = os.path.join(game_dir, "localization", lang)
    line_re = re.compile(r'^\s*([\w.\-]+):\d*\s*"(.*)"\s*$')
    for root, _, files in os.walk(base):
        for fn in files:
            if fn.endswith(".yml"):
                with open(os.path.join(root, fn), encoding="utf-8-sig", errors="replace") as f:
                    for line in f:
                        m = line_re.match(line)
                        if m:
                            loc.setdefault(m.group(1), m.group(2))
    return loc


def nice(label, loc):
    if not label:
        return ""
    for k in (label, label.lower()):
        if k in loc:
            return re.sub(r"\[[^\]]*\]|\$[^$]*\$|#\w+!?|#!", "", loc[k]).strip() or label
    return label


def load_events(db, cfg, loc):
    """Diff consecutive snapshots: entities added/removed + watched text fields changed."""
    snaps = db.execute("SELECT id, game_date FROM snapshots WHERE game_date IS NOT NULL ORDER BY game_date").fetchall()
    names = cfg["manager_names_ja"]
    events = []
    prev_e, prev_t = None, None
    for sid, date in snaps:
        ents = {(m, eid): lab for m, eid, lab in
                db.execute("SELECT manager, entity_id, label FROM entities WHERE snapshot_id=?", (sid,))}
        texts = {}
        for f in cfg["watched_fields"]:
            r = db.execute("SELECT txt, num FROM raw_values WHERE snapshot_id=? AND path=?", (sid, f)).fetchone()
            if r:
                texts[f] = r[0] if r[0] is not None else r[1]
        if prev_e is not None:
            for k in ents.keys() - prev_e.keys():
                mn = names.get(k[0], k[0])
                events.append((date, "start", mn, nice(ents[k], loc)))
            for k in prev_e.keys() - ents.keys():
                mn = names.get(k[0], k[0])
                events.append((date, "end", mn, nice(prev_e[k], loc)))
            for f, v in texts.items():
                if f in prev_t and prev_t[f] != v:
                    fn = cfg["watched_fields_ja"].get(f, f)
                    events.append((date, "change", fn, f"{nice(str(prev_t[f]), loc)} → {nice(str(v), loc)}"))
        prev_e, prev_t = ents, texts
    return sorted(events)


def fmt(v, kind):
    if v is None:
        return "—"
    if kind == "pct":
        return f"{v*100:.1f}%"
    if kind == "pct100":
        return f"{v:.1f}%"
    a = abs(v)
    if a >= 1e9:
        return f"{v/1e9:.2f}B"
    if a >= 1e6:
        return f"{v/1e6:.2f}M"
    if a >= 1e4:
        return f"{v/1e3:.1f}K"
    if a >= 100:
        return f"{v:.0f}"
    return f"{v:.2f}"


# --------------------------------------------------------------------------
# HTML report
# --------------------------------------------------------------------------

def svg_chart(cid, title, pts, kind, ev_dates):
    W, H, L, R, T, B = 460, 210, 52, 14, 14, 26
    if not pts:
        return f'<div class="card"><h3>{html.escape(title)}</h3><p class="muted">データなし（probe で config.json を調整）</p></div>'
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x0, x1 = min(xs), max(xs)
    if x1 == x0:
        x1 = x0 + 1
    y0, y1 = min(0, min(ys)), max(ys)
    if y1 == y0:
        y1 = y0 + 1
    raw = (y1 - y0) / 4
    mag = 10 ** math.floor(math.log10(raw))
    tick = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    y0 = math.floor(y0 / tick) * tick
    y1 = math.ceil(y1 / tick) * tick
    nt = int(round((y1 - y0) / tick))
    sx = lambda x: L + (x - x0) / (x1 - x0) * (W - L - R)
    sy = lambda y: T + (1 - (y - y0) / (y1 - y0)) * (H - T - B)
    grid = []
    for i in range(nt + 1):
        v = y0 + tick * i
        y = sy(v)
        grid.append(f'<line x1="{L}" x2="{W-R}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>'
                    f'<text x="{L-6}" y="{y+4:.1f}" class="ax" text-anchor="end">{fmt(v, kind)}</text>')
    yr0, yr1 = int(x0), int(x1)
    step = max(1, (yr1 - yr0) // 6 or 1)
    for yr in range(yr0, yr1 + 1, step):
        x = sx(yr)
        grid.append(f'<text x="{x:.1f}" y="{H-8}" class="ax" text-anchor="middle">{yr}</text>')
    evl = "".join(f'<line x1="{sx(d):.1f}" x2="{sx(d):.1f}" y1="{T}" y2="{H-B}" class="ev"/>'
                  for d in ev_dates if x0 <= d <= x1)
    path = " ".join(f"{'M' if i == 0 else 'L'}{sx(x):.1f},{sy(y):.1f}" for i, (x, y, _) in enumerate(pts))
    data = json.dumps([[round(sx(x), 1), round(sy(y), 1), lab, fmt(y, kind)] for x, y, lab in pts])
    return f'''<div class="card"><h3>{html.escape(title)}</h3>
<svg id="{cid}" viewBox="0 0 {W} {H}" data-pts='{html.escape(data, quote=True)}'>
{''.join(grid)}{evl}<line x1="{L}" x2="{W-R}" y1="{sy(y0):.1f}" y2="{sy(y0):.1f}" class="base"/>
<path d="{path}" class="line"/>
<line class="cross" y1="{T}" y2="{H-B}" x1="0" x2="0" style="display:none"/><circle class="dot" r="4.5" cx="0" cy="0" style="display:none"/>
<rect x="{L}" y="{T}" width="{W-L-R}" height="{H-T-B}" fill="transparent" class="hit"/>
</svg><div class="tip"></div></div>'''


def year_frac(d):
    y, m, dd = (int(x) for x in d.split("-"))
    return y + (m - 1) / 12 + (dd - 1) / 365


def cmd_report(a):
    cfg = load_cfg(a.config)
    db = open_db(a.db)
    loc = load_loc(a.game_dir, a.lang)
    rows = load_series(db)
    events = load_events(db, cfg, loc)
    if not rows:
        sys.exit("データがありません。先に ingest してください。")
    war_dates = [year_frac(d) for d, kind, mgr, _ in events if kind == "start" and "戦" in mgr]
    charts = []
    for name in cfg["chart_order"]:
        spec = cfg["metrics"].get(name, {})
        pts = [(year_frac(r["date"]), r["m"][name], r["date"]) for r in rows if name in r["m"]]
        charts.append(svg_chart("c_" + name, spec.get("ja", name), pts, spec.get("fmt", "num"), war_dates))
    # table
    cols = [c for c in cfg["chart_order"] if any(c in r["m"] for r in rows)]
    thead = "".join(f"<th>{html.escape(cfg['metrics'][c].get('ja', c))}</th>" for c in cols)
    tbody = "".join(
        "<tr><td>" + r["date"] + "</td><td>" + html.escape(r["tag"] or "") + "</td>" +
        "".join(f"<td>{fmt(r['m'].get(c), cfg['metrics'][c].get('fmt', 'num'))}</td>" for c in cols) + "</tr>"
        for r in rows)
    evhtml = "".join(
        f'<li><span class="d">{d}</span> <span class="k k-{k}">{ {"start":"開始","end":"終了","change":"変化"}[k] }</span> '
        f'{html.escape(mgr)}: {html.escape(lab)}</li>' for d, k, mgr, lab in events)
    first, last = rows[0], rows[-1]
    title = f"{last['tag'] or ''} {first['date'][:4]}–{last['date'][:4]} プレイ分析"
    doc = REPORT_TEMPLATE.replace("{{TITLE}}", html.escape(title)) \
        .replace("{{CHARTS}}", "\n".join(charts)).replace("{{THEAD}}", thead) \
        .replace("{{TBODY}}", tbody).replace("{{EVENTS}}", evhtml or "<li>出来事はまだありません（セーブが2つ以上必要）</li>") \
        .replace("{{N}}", str(len(rows)))
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(doc)
    print(f"レポートを書き出しました: {a.out}")


REPORT_TEMPLATE = """<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><title>{{TITLE}}</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
.viz-root{color-scheme:light;--surface-1:#ffffff;--surface-2:#f6f6f4;--text-primary:#191919;--text-secondary:#666666;
--grid:#e6e6e6;--series-1:#257de0;--event:#ec4647;}
@media (prefers-color-scheme: dark){.viz-root{color-scheme:dark;--surface-1:#191919;--surface-2:#222222;
--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333333;--series-1:#338ced;--event:#eb6263;}}
body{margin:0;font-family:system-ui,"Yu Gothic UI","Hiragino Sans",sans-serif}
.viz-root{background:var(--surface-2);color:var(--text-primary);min-height:100vh;padding:24px}
h1{font-size:22px;margin:0 0 4px} h2{font-size:17px;margin:28px 0 10px}
.muted{color:var(--text-secondary);font-size:13px}
.grid-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:14px}
.card{background:var(--surface-1);border-radius:10px;padding:12px 14px;position:relative}
.card h3{font-size:14px;margin:0 0 6px;font-weight:600}
svg{width:100%;height:auto;display:block;overflow:visible}
.grid{stroke:var(--grid);stroke-width:1}.base{stroke:var(--text-secondary);stroke-width:1}
.ax{fill:var(--text-secondary);font-size:11px}
.line{fill:none;stroke:var(--series-1);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.ev{stroke:var(--event);stroke-width:1;stroke-dasharray:3 3;opacity:.6}
.cross{stroke:var(--text-secondary);stroke-width:1}.dot{fill:var(--series-1);stroke:var(--surface-1);stroke-width:2}
.tip{position:absolute;pointer-events:none;background:var(--surface-1);color:var(--text-primary);border:1px solid var(--grid);
border-radius:6px;padding:4px 8px;font-size:12px;display:none;white-space:nowrap;box-shadow:0 2px 8px rgba(0,0,0,.15)}
table{border-collapse:collapse;background:var(--surface-1);font-size:12px;border-radius:8px;overflow:hidden}
th,td{padding:5px 9px;text-align:right;border-bottom:1px solid var(--grid)}th{color:var(--text-secondary);font-weight:600}
td:first-child,th:first-child,td:nth-child(2){text-align:left}
ul.events{list-style:none;padding:0;margin:0;background:var(--surface-1);border-radius:8px;font-size:13px}
ul.events li{padding:5px 12px;border-bottom:1px solid var(--grid)}
.d{color:var(--text-secondary);font-variant-numeric:tabular-nums}
.k{display:inline-block;font-size:11px;padding:0 6px;border-radius:4px;border:1px solid var(--grid)}
details summary{cursor:pointer;margin:20px 0 8px;font-weight:600}
</style></head><body><div class="viz-root">
<h1>{{TITLE}}</h1>
<p class="muted">スナップショット {{N}} 件。赤い点線は戦争の開始時期。</p>
<div class="grid-cards">{{CHARTS}}</div>
<h2>出来事の年表</h2><ul class="events">{{EVENTS}}</ul>
<details><summary>数値の表</summary><div style="overflow-x:auto"><table><thead><tr><th>日付</th><th>国</th>{{THEAD}}</tr></thead><tbody>{{TBODY}}</tbody></table></div></details>
</div>
<script>
document.querySelectorAll('svg[data-pts]').forEach(function(svg){
  var pts=JSON.parse(svg.getAttribute('data-pts')), tip=svg.parentNode.querySelector('.tip');
  var cross=svg.querySelector('.cross'), dot=svg.querySelector('.dot');
  function move(ev){
    var r=svg.getBoundingClientRect(), vb=svg.viewBox.baseVal, x=(ev.clientX-r.left)*vb.width/r.width;
    var best=pts[0];pts.forEach(function(p){if(Math.abs(p[0]-x)<Math.abs(best[0]-x))best=p;});
    cross.style.display='';dot.style.display='';cross.setAttribute('x1',best[0]);cross.setAttribute('x2',best[0]);dot.setAttribute('cx',best[0]);dot.setAttribute('cy',best[1]);
    tip.textContent=best[2]+'  '+best[3];tip.style.display='block';
    var px=best[0]*r.width/vb.width+svg.offsetLeft, py=best[1]*r.height/vb.height+svg.offsetTop;
    tip.style.left=Math.min(px+10, svg.parentNode.clientWidth-tip.offsetWidth-4)+'px';tip.style.top=(py-30)+'px';
  }
  svg.addEventListener('mousemove',move);
  svg.addEventListener('mouseleave',function(){tip.style.display='none';cross.style.display='none';dot.style.display='none';});
});
</script></body></html>"""


# --------------------------------------------------------------------------
# AAR prompt
# --------------------------------------------------------------------------

def cmd_aar(a):
    cfg = load_cfg(a.config)
    db = open_db(a.db)
    loc = load_loc(a.game_dir, a.lang)
    rows = load_series(db)
    events = load_events(db, cfg, loc)
    if not rows:
        sys.exit("データがありません。先に ingest してください。")
    # one row per year (last snapshot of each year)
    yearly = {}
    for r in rows:
        yearly[r["date"][:4]] = r
    names = [n for n in cfg["aar_metrics"] if any(n in r["m"] for r in rows)]
    lines = []
    lines.append("| 年 | 国 | " + " | ".join(cfg["metrics"][n].get("ja", n) for n in names) + " |")
    lines.append("|" + "---|" * (len(names) + 2))
    for y, r in sorted(yearly.items()):
        lines.append(f"| {y} | {r['tag']} | " + " | ".join(
            fmt(r["m"].get(n), cfg["metrics"][n].get("fmt", "num")) for n in names) + " |")
    # rankings at last snapshot
    rank_txt = []
    last = rows[-1]
    for metric in cfg["rank_metrics"]:
        vals = db.execute("SELECT tag, value FROM rivals WHERE snapshot_id=? AND metric=? ORDER BY value DESC",
                          (last["id"], metric)).fetchall()
        if vals:
            pos = next((i + 1 for i, (t, _) in enumerate(vals) if t == last["tag"]), None)
            top = ", ".join(f"{nice(t, loc)} {fmt(v, cfg['metrics'][metric].get('fmt','num'))}" for t, v in vals[:5])
            rank_txt.append(f"- {cfg['metrics'][metric].get('ja', metric)}: 自国 {pos} 位 / 上位: {top}")
    ev_lines = [f"- {d} [{ {'start':'開始','end':'終了','change':'変化'}[k] }] {mgr}: {lab}" for d, k, mgr, lab in events]
    country = nice(last["tag"], loc)
    out = AAR_TEMPLATE.format(
        country=country, start=rows[0]["date"], end=last["date"],
        style=a.style, table="\n".join(lines),
        ranks="\n".join(rank_txt) or "- （データなし）",
        events="\n".join(ev_lines) or "- （セーブが2つ以上あると、ここに法律・戦争・ジャーナルの変化が並びます）",
        notes=a.notes or "（なし）")
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(out)
    print(f"AAR用の資料を書き出しました: {a.out}\nこのファイルの中身をそのまま Claude に貼り付けてください。")


AAR_TEMPLATE = """# 依頼：Victoria 3 のプレイ記録から AAR（戦記）を書いてください

あなたは歴史物語の書き手です。以下は Victoria 3 のあるキャンペーンを、セーブデータから機械的に抜き出した記録です。
これをもとに、日本語の AAR（After Action Report）を書いてください。

## 書き方
- 文体：{style}
- 章立て：おおむね10〜20年ごとに1章。各章に見出しをつける。
- 数値は物語の裏付けとして要所で使う（GDP、債務、識字率など）。全部を並べない。
- 年表にない出来事は創作しない。行間の心情や情景の描写は自由。
- 法律名・ジャーナル名が内部キー（law_xxx, je_xxx）のままなら、意味の通る日本語に言い換える。
- 最後に「この国の歩みを振り返って」という短い総括をつける。

## 基本情報
- 国：{country}
- 期間：{start} 〜 {end}
- プレイヤーのメモ：{notes}

## 年ごとの数値（各年の最後のセーブ時点）
{table}

## 最終時点の国際順位
{ranks}

## 出来事の年表（セーブ間の差分から自動抽出）
{events}
"""


# --------------------------------------------------------------------------

def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Victoria 3 save -> SQLite -> charts / AAR")
    ap.add_argument("--config", default=None, help="config.json のパス（省略時はスクリプトと同じフォルダ）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("watch", help="オートセーブを監視してコピーを溜める")
    p.add_argument("autosave_dir")
    p.add_argument("archive")
    p.add_argument("--interval", type=float, default=10)
    p.add_argument("--pattern", default=r"^autosave", help="対象ファイル名の正規表現（既定: autosave で始まるもの）")
    p.add_argument("--copy-existing", action="store_true", help="起動時にすでにあるファイルもコピーする")
    p.set_defaults(func=cmd_watch)

    p = sub.add_parser("probe", help="1つのセーブを解析して中身を表示（設定の調整用）")
    p.add_argument("save")
    p.add_argument("--tag")
    p.add_argument("--grep", help="表示するパスを正規表現で絞り込む")
    p.set_defaults(func=cmd_probe)

    p = sub.add_parser("ingest", help="セーブを SQLite に取り込む")
    p.add_argument("saves", nargs="+")
    p.add_argument("--db", default="campaign.db")
    p.add_argument("--tag", help="プレイヤー国のタグ（自動判定できないとき）")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("remap", help="config.json を直した後にメトリクスだけ再計算")
    p.add_argument("--db", default="campaign.db")
    p.set_defaults(func=cmd_remap)

    for name, func, out in (("report", cmd_report, "report.html"), ("aar", cmd_aar, "aar_prompt.md")):
        p = sub.add_parser(name)
        p.add_argument("--db", default="campaign.db")
        p.add_argument("--out", default=out)
        p.add_argument("--game-dir", help="Victoria 3 のインストール先（法律名などを日本語にする）")
        p.add_argument("--lang", default="japanese")
        if name == "aar":
            p.add_argument("--style", default="重厚な歴史叙述調。ときどき当時の人物の視点を挟む")
            p.add_argument("--notes", help="AARに入れたい補足（例：『ロシア→ソ連ルート』）")
        p.set_defaults(func=func)

    a = ap.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
