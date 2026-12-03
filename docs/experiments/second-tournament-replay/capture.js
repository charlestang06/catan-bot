// Receives the same four rendered-DOM readers as the Season 35 collection.
({ read, offset }) => {
    const visible = e => e && e.getClientRects().length > 0 &&
        getComputedStyle(e).display !== "none" && getComputedStyle(e).visibility !== "hidden";
    const slider = document.querySelector("input[type=range]");
    const grid = document.querySelector("svg.hexGrid");
    const feed = document.querySelector(".eventsTab");
    const pieces = read("pieces");
    const all = read("log");
    const scoreEvidence = [];
    const pieceColors = read("extras").pieceColors;
    for (const panel of document.querySelectorAll("#score-panels > [id^=score-]")) {
        if (!visible(panel)) continue;
        const color = panel.id.slice(6);
        if (!/^[a-z]+$/i.test(color)) continue;
        const row = {color, seat:pieceColors.indexOf(color)+1 || null,
            victoryPoints:null, resourceCount:null, developmentCount:null};
        const labels = panel.querySelectorAll("[aria-label],[title],img[alt]");
        for (const icon of labels) {
            if (!visible(icon)) continue;
            const values = [icon.getAttribute("aria-label"),icon.getAttribute("title"),icon.getAttribute("alt")];
            for (const value of values) {
                const match = value?.trim().match(/^(\d+)\s+(victory points?|resources?|development cards?)$/i);
                if (!match) continue;
                const key = match[2].toLowerCase().startsWith("victory") ? "victoryPoints" :
                    match[2].toLowerCase().startsWith("development") ? "developmentCount" : "resourceCount";
                row[key] = Number(match[1]);
            }
        }
        scoreEvidence.push(row);
    }
    const current = Number(slider.value);

    // Anchor a rendered robber glyph against the actual polygons on this board.
    const tiles = [...grid.querySelectorAll(".hexagon-group.land")].map(group => {
        const transform = group.getAttribute("transform").match(/translate\(([-\d.]+)[, ]+([-\d.]+)/);
        const box = group.querySelector("polygon").getBoundingClientRect();
        return { point:[Math.round(Number(transform[1])/4.330127),Math.round(Number(transform[2])/2.5)],
            x:box.x + box.width/2, y:box.y + box.height/2, width:box.width, height:box.height };
    });
    const glyphs = [...grid.querySelectorAll("use,image,[class]")].filter(e => {
        if (!visible(e) || e.closest("defs")) return false;
        const ref = e.getAttribute("href") || e.getAttribute("xlink:href") || "";
        const cls = e.getAttribute("class") || "";
        return /(?:^|[#/_.-])(robber|bandit)(?:$|[._-])/i.test(ref) ||
            /^(?:boardRobber|robberPiece|robber)$/i.test(cls);
    });
    const markers = glyphs.map(e => {
        const b = e.getBoundingClientRect();
        const x = b.x + b.width/2, y = b.y + b.height/2;
        const positions = tiles.map(t => ({point:t.point, distance:Math.hypot((x-t.x)/t.width,(y-t.y)/t.height)}))
            .sort((a,b)=>a.distance-b.distance);
        return positions.length && positions[0].distance < 0.49 ? positions[0].point : null;
    }).filter(Boolean);
    const robber = markers.length && markers.every(x=>x[0]===markers[0][0] && x[1]===markers[0][1])
        ? markers[0] : null;

    const prefix = [...feed.querySelectorAll(".eventMsg")];
    const seatColors = [];
    for (const row of prefix) {
        if (row.textContent.includes(" rolled ")) break;
        const color = row.querySelector(".playerName")?.style.color;
        if (color && row.querySelector("use")?.getAttribute("href")?.startsWith("#settlement-def-")
                && !seatColors.includes(color)) seatColors.push(color);
    }
    const offers = [];
    const explicit = /\b(offers?|offered|rejects?|declines?|refuses?|counteroffers?|proposes?|accepts?)\b/i;
    for (const [i, row] of prefix.entries()) {
        if (i < offset) continue;
        const words = [...row.querySelectorAll(".logText:not(.playerName)")].map(e=>e.textContent.trim()).join(" ");
        if (!explicit.test(words)) continue;
        const kind = /\b(reject|declin|refus)/i.test(words) ? "decline"
            : /\baccept/i.test(words) ? "accept" : /\bcounter/i.test(words) ? "counteroffer" : "offer";
        const persons = [...row.querySelectorAll(".playerName")].map(e=>seatColors.indexOf(e.style.color)+1 || null);
        const children = [...row.children];
        const boundary = children.findIndex(e=>/\bfor\s*$/i.test(e.textContent.trim()));
        const cards = nodes => nodes.filter(e=>e.tagName==="IMG").map(e=>
            e.getAttribute("src")?.match(/\/(wood|brick|sheep|wheat|ore)_icon-/)?.[1] || null);
        const give = boundary < 0 ? null : cards(children.slice(0,boundary));
        const receive = boundary < 0 ? null : cards(children.slice(boundary+1));
        offers.push({row:i, kind, actor:persons[0] ?? null, target:persons[1] ?? null,
            give:give?.length && give.every(Boolean) ? give : null,
            receive:receive?.length && receive.every(Boolean) ? receive : null});
    }

    return {at:current, buildings:pieces.buildings, roads:pieces.roads, robber,
        log:all.events, rawEventRows:prefix.length, scoreboard:scoreEvidence,
        activeSeat:null, ownHand:null, offers};
}
