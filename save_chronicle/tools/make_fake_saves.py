#!/usr/bin/env python3
"""Make fake text saves (structure only approximates the real game) for testing vic3chron.py."""
import io, os, random, sys, zipfile

out = sys.argv[1] if len(sys.argv) > 1 else "fake_saves"
os.makedirs(out, exist_ok=True)
random.seed(1)

def country(cid, tag, year, k):
    gdp = 20e6 * (1.06 ** k) * (0.9 if 1917 <= year <= 1919 else 1)
    debt = 3e6 * (1 + k * 0.4)
    return f'''{cid}={{
	definition="{tag}"
	government="{'gov_council_republic' if year>=1918 and tag in ('RUS','SOV') else 'gov_absolute_monarchy'}"
	capital=123
	ruler={1000+ (k//4)}
	budget={{
		gold_reserves={max(0, 5e5 - k*1e5):.2f}
		principal={debt:.2f}
		max_credit={debt*1.4 + 1e6:.2f}
		weekly_income={gdp*0.004:.2f}
		weekly_expenses={gdp*0.0045:.2f}
	}}
	gdp={{ channels={{ 0={{ date=1836.1.1 index=3 values={{ {gdp*0.98:.1f} {gdp*0.99:.1f} {gdp:.1f} }} }} }} }}
	pop_statistics={{ population={int(60e6*1.01**k)} literacy={0.12+0.015*k:.3f} avg_sol={8+0.2*k:.2f} }}
	interest_rate={0.04 + (0.05 if year>=1912 else 0):.3f}
	innovation={50+3*k}
	prestige={200+10*k}
	infamy={max(0, 30 - 2*k)}
	legitimacy={70 - k}
	pops={{ 1 2 3 }}
	color=rgb {{ 10 20 30 }}
}}'''

years = list(range(1905, 1925))
for k, year in enumerate(years):
    player = 7
    tag = "SOV" if year >= 1922 else "RUS"
    laws = ['1={ law=law_autocracy country=7 }', '2={ law=law_serfdom country=7 }'] if year < 1918 else \
           ['3={ law=law_council_republic country=7 }', '4={ law=law_command_economy country=7 }']
    if year >= 1910: laws.append('5={ law=law_public_schools country=7 }')
    laws.append('9={ law=law_monarchy country=8 }')
    wars = []
    if 1914 <= year <= 1917: wars.append('11={ name="war_great" attacker=8 defender=7 }')
    if 1918 <= year <= 1920: wars.append('12={ name="war_russian_civil" country=7 }')
    jes = ['21={ type=je_entrenchment country=7 }'] if year >= 1912 else []
    if year >= 1906: jes.append('22={ type=je_ottoman_rivalry country=7 }')
    chars = "\n".join(f'{1000+i}={{ first_name="Leader{i}" last_name="Ivanov" }}' for i in range(10))
    gs = f'''meta_data={{ game_date={year}.1.1 version="1.15.0" player_country_name="{tag}" }}
date={year}.1.1.1
played_country={{ country={player} }}
pops={{ database={{ {' '.join(f'{i}={{ size={random.randint(1,9999)} }}' for i in range(3000))} }} }}
country_manager={{ database={{
{country(player, tag, year, k)}
{country(8, "TUR", year, k//2)}
{country(9, "GBR", year, k*2)}
10=none
}} }}
laws={{ database={{ {' '.join(laws)} }} }}
war_manager={{ database={{ {' '.join(wars)} }} }}
journal_entry_manager={{ database={{ {' '.join(jes)} }} }}
character_manager={{ database={{ {chars} }} }}
# a comment line
'''
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("meta", f'game_date={year}.1.1\n')
        z.writestr("gamestate", gs)
    with open(os.path.join(out, f"autosave_{year}.v3"), "wb") as f:
        f.write(b"SAV010200000000000000000000\n" + buf.getvalue())
# a binary-looking save to test rejection
with open(os.path.join(out, "zz_binary.v3"), "wb") as f:
    f.write(b"SAV0103000000\n" + bytes(range(256)) * 50)
print("wrote", out)
