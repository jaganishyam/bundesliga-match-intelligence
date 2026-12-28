"""Animated match replay for the home page, pure CSS and SVG.

The ball is driven by real data: it reaches the goal at the minute the goal was
scored, on the side of the team that scored. The passes in between are invented.
"""
import random
from html import escape

from ui import BLUE, CHALK, GOLD, LINE, MUTED, ORANGE

SECONDS = 20          # length of one replay
PLAY = 86             # percent of the loop used for the 90 minutes, the rest shows the final score
W, H = 1050, 520      # pitch in SVG units


def _at(minute):
    """Minute of the match as percent of the animation."""
    return min(minute, 94) / 94 * PLAY


def _ball_path(goals, rng):
    """(percent, x, y) stops of the ball. The home team attacks to the right."""
    stops, last = [(0, W / 2, H / 2)], 0
    for g in goals:
        end = _at(g.minute)
        goal_x = W - 16 if g.home_scored else 16
        start = last + (1.2 if last else 0)
        passes = max(1, min(6, int((end - start) / 2.6)))
        for i in range(1, passes + 1):
            share = i / (passes + 1)
            # wander around midfield first, then move towards the goal
            x = W / 2 + (goal_x - W / 2) * share * 0.75 + rng.uniform(-150, 150) * (1 - share * 0.6)
            stops.append((start + (end - start) * share, min(max(x, 60), W - 60), rng.uniform(70, H - 70)))
        stops.append((end, goal_x, H / 2 + rng.uniform(-26, 26)))
        stops.append((end + 0.9, goal_x, H / 2))
        last = end + 1.0
        stops.append((last, W / 2, H / 2))
    if last < PLAY:
        for i in range(1, 5):
            stops.append((last + (PLAY - last) * i / 5, rng.uniform(250, W - 250), rng.uniform(80, H - 80)))
    stops.append((100, W / 2, H / 2))
    clean, previous = [], -1
    for percent, x, y in stops:  # two goals in the same minute: keep the order strictly rising
        percent = max(percent, previous + 0.05)
        clean.append((min(percent, 100), x, y))
        previous = percent
    return clean


def replay(match):
    """HTML for one match. match: goals of one match from mart_comeback, ordered by goal_no."""
    first, goals = match.iloc[0], list(match.itertuples())
    uid = f"m{int(first.match_id)}"
    stops = _ball_path(goals, random.Random(int(first.match_id)))
    ball = "".join(f"{p:.2f}%{{transform:translate({x:.0f}px,{y:.0f}px)}}" for p, x, y in stops)

    # Every score is its own layer, visible from its goal until the next one.
    scores, css, marks, events = [], [], [], []
    times = [0] + [_at(g.minute) for g in goals] + [100]
    values = [(0, 0)] + [(g.score_home_after, g.score_away_after) for g in goals]
    for i, (home, away) in enumerate(values):
        start, end = times[i], max(times[i + 1], times[i] + 0.1)
        last = i == len(values) - 1
        css.append(f"@keyframes {uid}s{i}{{0%,{max(start - .01, 0):.2f}%{{opacity:{1 if i == 0 else 0}}}{start:.2f}%{{opacity:1}}"
                   + ("100%{opacity:1}}" if last else f"{end - .01:.2f}%{{opacity:1}}{end:.2f}%,100%{{opacity:0}}}}"))
        scores.append(f'<span class="score{" final" if last else ""}" style="animation-name:{uid}s{i}">{int(home)}:{int(away)}</span>')

    for i, g in enumerate(goals):
        at = _at(g.minute)
        colour = BLUE if g.home_scored else ORANGE
        css.append(f"@keyframes {uid}g{i}{{0%,{at - .01:.2f}%{{opacity:.18}}{at:.2f}%,100%{{opacity:1}}}}")
        marks.append(f'<i style="left:{at / PLAY * 100:.1f}%;background:{colour};animation-name:{uid}g{i}"></i>')
        events.append(f'<li style="animation-name:{uid}g{i}"><b style="color:{CHALK}">{int(g.score_home_after)}:{int(g.score_away_after)}</b> '
                      f"{escape(str(g.scorer_name or 'unknown'))} {int(g.minute)}'</li>")

    box = f'fill="none" stroke="{CHALK}" stroke-opacity=".55" stroke-width="2.5"'
    stripes = "".join(f'<rect x="{i * W / 10:.0f}" width="{W / 10:.0f}" height="{H}" fill="{"#17553f" if i % 2 else "#14493a"}"/>' for i in range(10))
    pitch = (
        f'{stripes}<rect x="20" y="20" width="{W - 40}" height="{H - 40}" {box}/><line x1="{W / 2}" x2="{W / 2}" y1="20" y2="{H - 20}" {box}/>'
        f'<circle cx="{W / 2}" cy="{H / 2}" r="68" {box}/>'
        f'<rect x="20" y="{H / 2 - 148}" width="122" height="296" {box}/><rect x="20" y="{H / 2 - 66}" width="42" height="132" {box}/>'
        f'<rect x="{W - 142}" y="{H / 2 - 148}" width="122" height="296" {box}/><rect x="{W - 62}" y="{H / 2 - 66}" width="42" height="132" {box}/>'
        f'<rect x="4" y="{H / 2 - 34}" width="16" height="68" {box}/><rect x="{W - 20}" y="{H / 2 - 34}" width="16" height="68" {box}/>')

    return f"""
<style>
.replay {{ position: relative; border: 1px solid {LINE}; overflow: hidden; margin: .2rem 0 1.4rem; background: #091524; }}
.replay svg {{ display: block; width: 100%; height: auto; }}
.replay .board {{ display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 1.2rem; padding: .7rem 1.2rem;
  font-family: 'Barlow Condensed', sans-serif; font-weight: 700; font-size: clamp(1.05rem, 2.6vw, 2rem); line-height: 1.1; }}
.replay .board div:first-child {{ text-align: right; }}
.replay .board span.side {{ border-bottom: 5px solid; padding-bottom: .12em; }}
.replay .scores {{ position: relative; width: 3.2em; height: 1.35em; background: {GOLD}; color: #0D1B2E; font-size: 1.35em; }}
.replay .score {{ position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; opacity: 0;
  animation: {SECONDS}s linear infinite; font-variant-numeric: tabular-nums; }}
.replay .ball-{uid} {{ animation: {uid}b {SECONDS}s ease-in-out infinite; }}
.replay .track {{ position: relative; height: 6px; background: #1c2f49; margin: 1rem 1.2rem .3rem; }}
.replay .track em {{ position: absolute; inset: 0; background: {MUTED}; opacity: .55; transform-origin: left; animation: {uid}t {SECONDS}s linear infinite; }}
.replay .track i {{ position: absolute; top: -4px; width: 14px; height: 14px; margin-left: -7px; border-radius: 50%;
  border: 2px solid #091524; animation: {SECONDS}s linear infinite; }}
.replay ol {{ list-style: none; display: flex; flex-wrap: wrap; gap: .1rem 1.4rem; margin: 0; padding: .5rem 1.2rem .9rem; color: {MUTED}; }}
.replay li {{ margin: 0; animation: {SECONDS}s linear infinite; }}
@keyframes {uid}b {{ {ball} }}
@keyframes {uid}t {{ 0% {{ transform: scaleX(0) }} {PLAY}%, 100% {{ transform: scaleX(1) }} }}
{"".join(css)}
@media (prefers-reduced-motion: reduce) {{
  .replay * {{ animation: none !important; }} .replay .score.final {{ opacity: 1; }}
}}
</style>
<div class="replay" role="img" aria-label="Replay: {escape(first.home_team)} against {escape(first.away_team)}, final score {int(values[-1][0])} to {int(values[-1][1])}">
  <div class="board"><div><span class="side" style="border-color:{BLUE}">{escape(first.home_team)}</span></div><div class="scores">{"".join(scores)}</div>
  <div><span class="side" style="border-color:{ORANGE}">{escape(first.away_team)}</span></div></div>
  <svg viewBox="0 0 {W} {H}">{pitch}<g class="ball-{uid}"><circle r="15" fill="#000" fill-opacity=".25" cx="3" cy="5"/><circle r="12" fill="#fff"/>
  <path d="M0-6 5.7-1.9 3.5 4.9H-3.5L-5.7-1.9Z" fill="#0D1B2E"/></g></svg>
  <div class="track"><em></em>{"".join(marks)}</div><ol>{"".join(events)}</ol>
</div>"""
