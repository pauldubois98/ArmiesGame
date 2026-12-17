// The unit stats page: every number comes from data.json, the same file the
// game's simulation reads, so the page can't disagree with the rules.

const $ = (id) => document.getElementById(id);

function buildStats(info) {
  const U = info.units, B = info.bonus;
  const fmt = (v, d = 1) => (Number.isInteger(v) ? String(v) : v.toFixed(d));
  const name = (i) => U[i].name[0].toUpperCase() + U[i].name.slice(1);
  const dps = (u) => u.damage / u.interval;
  const strong = (i) => B[i].map((m, j) => (m > 1 ? `${name(j)} ×${m}` : null)).filter(Boolean).join(", ") || "—";
  const weak = (i) => B.map((row, j) => (row[i] > 1 ? `${name(j)} ×${row[i]}` : null)).filter(Boolean).join(", ") || "—";

  // [label, value(u, i), format, higher is better? (true / false / null = no highlight)]
  const rows = [
    ["Basics"],
    ["Cost", (u) => u.cost, (v) => v, null],
    ["Kind", (u) => (u.ranged ? "ranged" : "melee"), (v) => v, null],
    ["Combat"],
    ["HP", (u) => u.hp, fmt, true],
    ["Damage", (u) => u.damage, fmt, true],
    ["Attack every", (u) => u.interval, (v) => `${fmt(v)} s`, false],
    ["DPS", dps, (v) => fmt(v, 2), true],
    ["Range", (u) => u.range, fmt, true],
    ["Projectile speed", (u) => u.projectile_speed || null, (v) => (v ? fmt(v) : "—"), null],
    ["Movement"],
    ["Speed", (u) => u.speed, fmt, true],
    ["Body radius", (u) => u.radius, (v) => fmt(v, 2), null],
    ["Value per cost point"],
    ["HP / cost", (u) => u.hp / u.cost, (v) => fmt(v, 1), true],
    ["DPS / cost", (u) => dps(u) / u.cost, (v) => fmt(v, 2), true],
    ["Counters"],
    ["Strong vs", (u, i) => strong(i), (v) => v, null, "text"],
    ["Weak vs", (u, i) => weak(i), (v) => v, null, "text"],
  ];

  const table = $("stats-table");
  table.innerHTML = "";
  const head = table.createTHead().insertRow();
  head.append(document.createElement("th"));
  U.forEach((u, i) => {
    const th = document.createElement("th");
    th.append(unitIcon(i), u.name);
    head.append(th);
  });
  const body = table.createTBody();
  for (const [label, get, show, higher, cls] of rows) {
    const tr = body.insertRow();
    if (!get) {
      tr.className = "group";
      const td = tr.insertCell();
      td.colSpan = U.length + 1;
      td.textContent = label;
      continue;
    }
    tr.insertCell().textContent = label;
    const vals = U.map((u, i) => get(u, i));
    const nums = vals.filter((v) => typeof v === "number");
    const best = higher === null || nums.length < 2 ? null : higher ? Math.max(...nums) : Math.min(...nums);
    vals.forEach((v, i) => {
      const td = tr.insertCell();
      td.textContent = show(v);
      if (cls) td.className = cls;
      if (best !== null && v === best) td.classList.add("best");
    });
  }

  const bt = $("bonus-table");
  bt.innerHTML = "";
  const bh = bt.createTHead().insertRow();
  const corner = document.createElement("th");
  corner.textContent = "hits →";
  bh.append(corner);
  U.forEach((u, j) => { const th = document.createElement("th"); th.append(unitIcon(j)); th.title = u.name; bh.append(th); });
  const bb = bt.createTBody();
  U.forEach((u, i) => {
    const tr = bb.insertRow();
    tr.insertCell().textContent = name(i);
    B[i].forEach((m) => {
      const td = tr.insertCell();
      td.textContent = `×${m}`;
      if (m > 1) td.className = "up";
    });
  });

  const tt = $("terrain-table");
  tt.innerHTML = "";
  const thr = tt.insertRow();
  thr.insertCell().textContent = "";
  U.forEach((u, i) => { const th = document.createElement("th"); th.append(unitIcon(i, 26)); th.title = u.name; thr.append(th); });
  info.terrains.forEach((t, k) => {
    const tr = tt.insertRow();
    const name = tr.insertCell();
    name.className = "name";
    name.innerHTML = `<span class="swatch" style="background:${TERRAIN_COLORS[k]}"></span>${t.name}`;
    name.title = terrainHelpFor(info, k);
    if (t.impassable) {
      const td = tr.insertCell(); td.colSpan = U.length; td.className = "fx"; td.textContent = "impassable";
      return;
    }
    U.forEach((u, i) => {
      const td = tr.insertCell();
      td.textContent = "×" + t.speed[i];
      if (t.speed[i] < 1) td.className = "slow";
      const extra = [];
      if (t.dealt[i] !== 1) extra.push(`deals ×${t.dealt[i]}`);
      if (t.ranged_taken !== 1) extra.push(`takes ×${t.ranged_taken} from projectiles`);
      td.title = `${u.name} on ${t.name}: speed ×${t.speed[i]}` + (extra.length ? "; " + extra.join("; ") : "");
      if (t.dealt[i] !== 1) td.textContent += ` · dmg ×${t.dealt[i]}`;
    });
  });
  const cover = info.terrains.filter((t) => t.ranged_taken !== 1).map((t) => `${t.name} (×${t.ranged_taken})`);
  if (cover.length) {
    const tr = tt.insertRow(); const td = tr.insertCell(); td.colSpan = U.length + 1; td.className = "fx";
    td.textContent = `Cover: projectile damage taken in ${cover.join(", ")}.`;
  }

  const c = info;
  $("rules").innerHTML = [
    `Arena ${c.width} × ${c.height}; each side deploys in a ${c.deploy_depth}-deep strip.`,
    `<b>March</b>: go for the nearest enemy and attack once in range.`,
    `<b>Hold</b>: stay at the post; step out up to ${c.hold_leash} to fight enemies that come close. Timed holds then march.`,
    `If nothing moves and no damage is dealt for ${c.stall_seconds} s, every holding unit marches.`,
    `Battle ends when a side is wiped out; after ${(c.max_ticks * c.dt).toFixed(0)} s it is a draw.`,
    `Rivers and rocks block movement: units walk around them (over bridges) when the straight way is blocked. Projectiles fly over.`,
    `Forest slows units (riders most), gives cover from projectiles and blunts pikemen and riders fighting from it.`,
    `No randomness: the same deployments and map always give the same battle. Every unit can strike as soon as an enemy is in range.`,
  ].map((t) => `<li>${t}</li>`).join("");
}

fetch("data.json")
  .then((r) => {
    if (!r.ok) throw new Error(`Could not fetch data.json: ${r.status}`);
    return r.json();
  })
  .then((data) => buildStats(data.info))
  .catch((e) => { $("rules").innerHTML = `<li>Error: ${e.message}</li>`; });
