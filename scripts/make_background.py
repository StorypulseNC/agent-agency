"""Draw a dark diamond-mosaic background (original artwork) as an SVG."""
import math, random, sys
W, H, S = 1920, 1080, 250          # canvas and diamond diagonal
random.seed(7)
cx = W / 2
out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMin slice">',
       f'<rect width="{W}" height="{H}" fill="#050505"/>']
def shade(x, y):
    # light from the top centre, a soft V of brighter tiles, fading to near black
    d = math.hypot((x - cx) / W, y / H * 1.25)
    base = max(0.0, 1 - d * 1.25)
    v = max(0.0, 1 - abs(abs(x - cx) - (H - y) * 0.95) / 230) * max(0.0, 1 - y / H) * 0.35
    g = 8 + 44 * base ** 1.5 + 30 * v + random.uniform(-2, 2)
    return int(max(5, min(70, g)))
h = S / 2
for j in range(-1, int(H / h) + 2):
    for i in range(-1, int(W / S) + 2):
        x = i * S + (h if j % 2 else 0); y = j * h
        g = shade(x, y)
        e = min(90, g + 6)
        out.append(f'<path d="M{x:.0f} {y-h:.0f}L{x+h:.0f} {y:.0f}L{x:.0f} {y+h:.0f}L{x-h:.0f} {y:.0f}Z" '
                   f'fill="rgb({g},{g},{g+1})" stroke="rgb({e},{e},{e+1})" stroke-width="1"/>')
out.append('</svg>')
open(sys.argv[1], "w", encoding="utf-8").write("\n".join(out))
