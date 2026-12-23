"""Draws the first seconds of a simulated call. Usage: ten-minutes | timeline.py > docs/call.svg"""
import re, sys
W, L, S = 960, 92, 23.0
rows = []
for line in sys.stdin:
    m = re.match(r"(\d+):(\d+\.\d+)\s+(\w+)\s+(.*)", line)
    if m: rows.append((int(m[1]) * 60 + float(m[2]), m[3], m[4]))
    elif "..." in line: break
X = lambda t: L + t * (W - L - 24) / S
spans, open_ = [], {}
for t, who, what in rows:
    if what.startswith("speaks"): open_[who] = t
    elif who in open_: spans.append((who, open_.pop(who), t, "cut off" in what))
out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} 190" font-family="ui-sans-serif,system-ui,sans-serif" role="img" aria-label="Timeline of a simulated call: the caller and the agent take turns, then the caller interrupts and the agent stops.">',
       f'<rect width="{W}" height="190" rx="12" fill="#12151c"/>']
for s in range(0, int(S) + 1, 5):
    out.append(f'<line x1="{X(s):.1f}" x2="{X(s):.1f}" y1="30" y2="140" stroke="#2a3040"/><text x="{X(s):.1f}" y="160" fill="#8b93a7" font-size="13" text-anchor="middle">{s} s</text>')
for who, y, name in (("caller", 38, "Caller"), ("agent", 90, "Agent")):
    out.append(f'<text x="22" y="{y + 25}" fill="#e6e9f0" font-size="15">{name}</text>')
    for w, a, b, cut in spans:
        if w == who and a < S:
            fill = "#ff5a5f" if cut else ("#5aa9ff" if who == "caller" else "#4fd1a1")
            out.append(f'<rect x="{X(a):.1f}" y="{y}" width="{X(min(b, S)) - X(a):.1f}" height="38" rx="6" fill="{fill}"/>')
            if cut: out.append(f'<text x="{(X(a) + X(b)) / 2:.1f}" y="{y + 24}" fill="#2b0608" font-size="14" text-anchor="middle">cut off</text>')
out.append("</svg>")
print("\n".join(out))
