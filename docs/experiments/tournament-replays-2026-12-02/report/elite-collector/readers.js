(reader) => {
    const board = () => {
        let g = document.querySelector('svg.hexGrid');
        let trans = e => (e?.getAttribute('transform')?.match(/translate\(([-\d.]+)[, ]+([-\d.]+)/) || []).slice(1, 3).map(Number);
        let numbers = [...g.querySelectorAll('.numberSquare')].map(n => [...trans(n), Number(n.querySelector('text.pips')?.textContent)]);
        let tiles = [...g.querySelectorAll('.hexagon-group.land')].map(h => {
            let [x, y] = trans(h);
            let r = h.querySelector('polygon').getAttribute('fill').match(/-(wood|brick|sheep|wheat|ore|desert)-/i)?.[1];
            let near = numbers.filter(([cx, cy]) => Math.abs(cx - x) < 1 && Math.abs(cy - y) < 2);
            return [Math.round(x / 4.330127), Math.round(y / 2.5), r, near[0]?.[2] || 0];
        }).sort((a, b) => a[1] - b[1] || a[0] - b[0]);
        let ports = [...g.querySelectorAll('.port')].map(p => {
            let ends = [...p.children].slice(0, 2).map(e => {
                let [x, y] = trans(e);
                return [Math.round(x / 4.330127), Math.round(y / 2.5)];
            });
            let spec = p.querySelector('circle[style*="pip-"]')?.getAttribute('style')?.match(/#pip-(\w+)/)?.[1];
            return [p.textContent.includes('3:1') ? 'generic' : spec || 'unknown', ...ends];
        });
        return { tiles, ports };
    };
    const pieces = () => {
        let g = document.querySelector('svg.hexGrid');
        let buildings = [...g.querySelectorAll('.boardStructure use')].map(v => {
            let m = v.parentElement.parentElement.getAttribute('transform').match(/translate\(([-\d.]+)[, ]+([-\d.]+)/);
            return [v.getAttribute('href').slice(1), Math.round(Number(m[1]) / 4.330127), Math.round(Number(m[2]) / 2.5)];
        });
        let roads = [...g.querySelectorAll('.boardRoad use')].map(v => {
            let m = v.parentElement.parentElement;
            return [
                v.getAttribute('href').slice(1),
                Math.round(2 * Number(m.getAttribute('x')) / 4.330127),
                Math.round(2 * Number(m.getAttribute('y')) / 2.5)
            ];
        });
        return { at: Number(document.querySelector('input[type=range]').value), buildings, roads };
    };
    const log = () => {
        let feed = document.querySelector('.eventsTab');
        let all = [...feed.querySelectorAll('.eventMsg')];
        let colors = [], names = new Map();
        for (let e of all) {
            if ((e.textContent || '').includes('rolled'))
                break;
            let h = e.querySelector('use')?.getAttribute('href');
            let person = e.querySelector('.playerName');
            if (h?.startsWith('#settlement-def-') && person && !colors.includes(person.style.color))
                colors.push(person.style.color);
        }
        let resource = k => k.getAttribute('src')?.match(/\/(wood|brick|sheep|wheat|ore)_icon-/)?.[1] || 'unknown';
        let events = [];
        for (let e of all) {
            let actors = [...e.querySelectorAll('.playerName')].map(v => {
                let s = colors.indexOf(v.style.color) + 1;
                if (s)
                    names.set(v.textContent.trim(), s);
                return s;
            });
            let s = actors[0] || 0;
            let txt = [...e.querySelectorAll('.logText:not(.playerName)')].map(v => v.textContent.trim());
            let x = txt.join(' ');
            if (!x && e.querySelector('[role=separator]'))
                continue;
            let imgs = [...e.querySelectorAll('img')];
            let use = e.querySelector('use')?.getAttribute('href') || '';
            let kind;
            if (x.startsWith('built a'))
                kind = ['build', s, use.match(/^#(settlement|city|road)-def-/)?.[1] || 'unknown'];
            else if (x.startsWith('rolled'))
                kind = ['roll', s, ...imgs.filter(i => i.alt?.match(/^dice icon \d$/)).map(i => Number(i.alt.slice(-1)))];
            else if (x.startsWith('received'))
                kind = ['production_or_grant', s, ...imgs.map(resource)];
            else if (x.startsWith('traded')) {
                let children = [...e.children];
                let forAt = children.findIndex(c => /\bfor$/.test(c.textContent.trim()));
                if (forAt < 0) {
                    events.push(['trade_unparsed', s]);
                    continue;
                }
                let a = children.slice(0, forAt).filter(c => c.tagName === 'IMG').map(resource),
                    b = children.slice(forAt + 1).filter(c => c.tagName === 'IMG').map(resource);
                kind = ['trade', s, x.includes('bank') ? 'bank' : actors[1] || 0, a, b];
            }
            else if (x.startsWith('ends turn'))
                kind = ['end', s];
            else if (x.startsWith('bought a'))
                kind = ['buy_dev', s];
            else if (x.startsWith('played'))
                kind = ['play_dev', s,
                    /knight/i.test(x) ? 'knight' :
                    /road/i.test(x) ? 'road_building' :
                    /plenty/i.test(x) ? 'year_of_plenty' :
                    /monopoly/i.test(x) ? 'monopoly' : 'unknown'
                ];
            else if (x.startsWith('stole'))
                kind = ['rob', s, actors[1] || 0];
            else if (x.startsWith('moved'))
                kind = ['move_robber', s];
            else if (x.startsWith('discarded'))
                kind = ['discard', s];
            else if (x.includes('longest road'))
                kind = ['longest_road', s];
            else if (x.includes('largest army'))
                kind = ['largest_army', s];
            else if (x.toLowerCase().includes('bank') && x.includes('enough'))
                kind = ['bank_shortage'];
            else
                kind = ['other', s];
            events.push(kind);
        }
        let winner = document.querySelector('h1')?.textContent?.match(/^(.+) Victory!$/)?.[1];
        let scoreRows = [...document.querySelectorAll('tr')]
            .map(r => [...r.querySelectorAll('td')])
            .filter(c => c.length >= 3 && /^\d+$/.test(c[2].textContent.trim()))
            .map(c => [names.get(c[0].textContent.trim()) || 0, Number(c[2].textContent.trim())]);
        return {
            events,
            winner: names.get(winner) || 0,
            scoresBySeat: scoreRows,
            sliderMax: Number(document.querySelector('input[type=range]').max),
            explicitOfferRows: all.filter(e =>
                /\b(offers?|offered|rejects?|declines?|refuses?|counteroffers?|proposes?|accepts?)\b/i.test(
                    [...e.querySelectorAll('.logText:not(.playerName)')].map(v => v.textContent).join(' ')
                )
            ).length
        };
    };
    const extras = () => {
        let es = [...document.querySelector('.eventsTab').querySelectorAll('.eventMsg')];
        let pieceColors = [];
        for (let e of es) {
            if (e.textContent.includes(' rolled '))
                break;
            let m = e.querySelector('use')?.getAttribute('href')?.match(/^#settlement-def-(.+)$/);
            if (m && !pieceColors.includes(m[1]))
                pieceColors.push(m[1]);
        }
        return {
            pieceColors,
            sliderAtEnd: Number(document.querySelector('input[type=range]').value),
            lastEventIsDivider: !!es.at(-1)?.querySelector('[role=separator]'),
            rawEventNodes: es.length
        };
    };
    return { board, pieces, log, extras }[reader]();
}
