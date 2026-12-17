// Shared by the game (index.html) and the unit stats page (stats.html):
// colours, how units are drawn, and terrain descriptions.

// Terrain ids match sim/terrain.py: plain, forest, river, bridge, rocks.
const TERRAIN_COLORS = ["#dfe4cc", "#7fa060", "#6fa3cf", "#b08a5a", "#9a958c"];
const TEAM_COLORS = ["#2f5fb8", "#c2412f"];
const TEAM_DARK = ["#1c3a73", "#7a2519"];

// The outline of a unit, by type: militia circle, pikeman square, slinger
// triangle and rider oval (both pointing where the unit faces). Sizes keep
// roughly the same area as a circle of radius r.
function bodyPath(c, x, y, r, type, fx, fy) {
  c.beginPath();
  if (type === 1) { // pikeman: square
    const h = r * 0.88;
    c.rect(x - h, y - h, 2 * h, 2 * h);
  } else if (type === 2) { // slinger: triangle
    const R = r * 1.25;
    for (let k = 0; k < 3; k++) {
      const a = Math.atan2(fy, fx) + (k * 2 * Math.PI) / 3;
      const px = x + Math.cos(a) * R, py = y + Math.sin(a) * R;
      if (k === 0) c.moveTo(px, py); else c.lineTo(px, py);
    }
    c.closePath();
  } else if (type === 3) { // rider: oval, long along the facing
    c.ellipse(x, y, r * 1.15, r * 0.78, Math.atan2(fy, fx), 0, Math.PI * 2);
  } else { // militia: circle
    c.arc(x, y, r, 0, Math.PI * 2);
  }
}

// holdFrac: for a timed HOLD, the share of hold time left (1 during deployment); null otherwise.
function drawBody(c, x, y, r, type, team, facing, hp, order, dead, holdFrac = null) {
  if (dead) {
    c.strokeStyle = "rgba(60,50,40,0.25)";
    c.lineWidth = Math.max(1, r * 0.25);
    c.beginPath();
    c.moveTo(x - r * 0.6, y - r * 0.6); c.lineTo(x + r * 0.6, y + r * 0.6);
    c.moveTo(x + r * 0.6, y - r * 0.6); c.lineTo(x - r * 0.6, y + r * 0.6);
    c.stroke();
    return;
  }
  const fx = Math.cos(facing), fy = Math.sin(facing);
  if (type === 1) { // pikeman: the pike sticks out in front
    c.strokeStyle = "#5a4630";
    c.lineWidth = Math.max(1.5, r * 0.18);
    c.beginPath();
    c.moveTo(x - fx * r * 0.4, y - fy * r * 0.4);
    c.lineTo(x + fx * r * 2.6, y + fy * r * 2.6);
    c.stroke();
  }
  c.fillStyle = TEAM_COLORS[team];
  c.strokeStyle = TEAM_DARK[team];
  const timed = order === "hold" && holdFrac !== null;
  c.lineWidth = Math.max(1, r * (order === "hold" && !timed ? 0.32 : 0.14));
  bodyPath(c, x, y, r, type, fx, fy);
  c.fill();
  c.stroke();
  if (timed && holdFrac > 0) { // timed hold: dashed ring around the body that runs down like a clock
    c.lineWidth = Math.max(1.5, r * 0.24);
    c.setLineDash([Math.max(2, r * 0.45), Math.max(1.5, r * 0.3)]);
    c.beginPath();
    c.arc(x, y, r * 1.45, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * Math.min(holdFrac, 1));
    c.stroke();
    c.setLineDash([]);
  }
  if (order === "march" && r >= 4) { // small chevron pointing where the unit faces
    const tx = x + fx * r * 1.6, ty = y + fy * r * 1.6;
    c.fillStyle = TEAM_DARK[team];
    c.beginPath();
    c.moveTo(tx + fx * r * 0.35, ty + fy * r * 0.35);
    c.lineTo(tx - fy * r * 0.3, ty + fx * r * 0.3);
    c.lineTo(tx + fy * r * 0.3, ty - fx * r * 0.3);
    c.fill();
  }
  if (hp < 0.999) {
    const w = r * 2, h = Math.max(2, r * 0.25), bx = x - r, by = y - r - h * 2.2;
    c.fillStyle = "rgba(0,0,0,0.35)"; c.fillRect(bx, by, w, h);
    c.fillStyle = hp > 0.5 ? "#5da24a" : hp > 0.25 ? "#d9a62e" : "#c9452f";
    c.fillRect(bx, by, w * Math.max(hp, 0), h);
  }
}

function unitIcon(type, size = 44) {
  const cv = document.createElement("canvas");
  cv.width = cv.height = size;
  drawBody(cv.getContext("2d"), size / 2, size / 2, size * 0.38, type, 0, 0, 1, "march", false);
  return cv;
}

function terrainHelpFor(info, i) {
  const t = info.terrains[i], U = info.units;
  if (t.impassable) return `${t.name}: impassable; projectiles fly over it`;
  const fx = [];
  if (t.speed.some((v) => v !== 1)) fx.push("speed " + U.map((u, k) => `${u.name} ×${t.speed[k]}`).join(", "));
  if (t.ranged_taken !== 1) fx.push(`projectile damage taken ×${t.ranged_taken}`);
  const dealt = U.map((u, k) => [u.name, t.dealt[k]]).filter(([, v]) => v !== 1);
  if (dealt.length) fx.push("damage dealt " + dealt.map(([n, v]) => `${n} ×${v}`).join(", "));
  return `${t.name}: ${fx.length ? fx.join("; ") : "no effect"}`;
}
