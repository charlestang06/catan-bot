"""Audit canonical STAC archives as inert data. Python 3.9+, standard library."""

import argparse
import hashlib
import json
import re
import sys
import zipfile
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

ZIP_URL = 'https://www.irit.fr/STAC/stac-situated-2018-05-04.zip'
SQL_URL = 'https://raw.githubusercontent.com/sorinMD/StacSettlers/8185c5e8fb3d8feee5557e83d398423d92d9cc38/database/human.sql'
ZIP_SHA = '80b620d2cb937bc0948013093955dc2a67f854e23deac0914feaf79b11157312'
SQL_SHA = '9ff72a0e695ef5dfe846d85faec8023dd5a1dff4f4db189180eefb08ca56419d'
EVENT = re.compile(r':(SOC\w+):(.*)')
LAYOUT = re.compile(r'hexLayout=\{([^}]*)\}\|numberLayout=\{([^}]*)\}')
PIECE = re.compile(r'playerNumber=(\d+)\|pieceType=(\d+)\|coord=([\da-fA-F]+)')
RAW_PIPS = {-1: 0, 0: 2, 1: 3, 2: 4, 3: 5, 4: 6, 5: 8, 6: 9, 7: 10, 8: 11, 9: 12}
COVERAGE = ('SOCBoardLayout', 'SOCPutPiece', 'SOCDiceResult', 'SOCMoveRobber',
            'SOCDevCard', 'SOCMakeOffer', 'SOCAcceptOffer', 'SOCRejectOffer',
            'SOCClearOffer', 'SOCGameStats', 'SOCDiscard', 'SOCChoosePlayer')


def source(path, url, required_sha):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != required_sha:
        raise ValueError(f'Unexpected bytes for {path}; expected SHA-256 {required_sha}, got {digest}')
    return {'url': url, 'bytes': path.stat().st_size, 'sha256': digest}


def ints(value):
    return tuple(map(int, re.findall(r'-?\d+', value)))


def valid_draft(draft):
    settlers = [actor for actor, kind, coord in draft if kind == 1]
    seats = len(set(settlers))
    snake = settlers[:seats] + settlers[:seats][::-1]
    roads = [actor for actor, kind, coord in draft if kind == 0]
    return (seats > 0 and len(set(settlers[:seats])) == seats and settlers == snake
            and roads == settlers and [kind for _, kind, _ in draft] == [1, 0] * (2 * seats))


def read_copy_tables(path):
    tables = defaultdict(list)
    active = None
    with path.open() as f:
        for line in f:
            if line.startswith('COPY '):
                active = line.split()[1]
                tables[active]  # Include empty COPY blocks.
            elif line.startswith('\\.'):
                active = None
            elif active:
                tables[active].append(line.rstrip('\r\n').split('\t'))
    return tables


def sql_pieces(row):
    return {(int(kind), int(coord), int(actor)) for kind, coord, actor in
            re.findall(r'\{(-?\d+),(-?\d+),(-?\d+)\}', row[11]) if int(kind) >= 0}


def sql_summary(path):
    tables = read_copy_tables(path)
    stats = Counter()
    seat_counts = Counter()
    score_counts = Counter()
    board_index = {}
    details = {}
    for row in tables['games']:
        game_id, name, season = row[:3]
        states = {r[0]: r for r in tables['obsgamestates_' + game_id]}
        actions = sorted(tables['gameactions_' + game_id], key=lambda r: int(r[0]))
        scores = [int(s) for s in row[5:12:2] if s != r'\N']
        seats = len(scores)
        seat_counts[seats] += 1
        score_counts[seats] += max(scores) >= 10
        stats['action_rows'] += len(actions)
        stats['observed_state_rows'] += len(states)
        stats['extended_state_rows'] += len(tables['extgamestates_' + game_id])
        stats['actions_with_both_state_ids'] += sum(a[2] in states and a[3] in states for a in actions)
        layouts = {(ints(r[2]), ints(r[3])) for r in states.values()}
        assert len(layouts) == 1
        board = next(iter(layouts))
        assert board not in board_index
        board_index[board] = game_id
        draft = []
        for _, action_type, before, after, _ in actions:
            if before not in states or int(states[before][5]) not in (5, 6, 10, 11):
                continue
            if round(float(action_type), 1) not in (4.1, 4.2):
                continue
            added = sql_pieces(states[after]) - sql_pieces(states[before])
            assert len(added) == 1
            kind, coord, actor = next(iter(added))
            draft.append((actor, kind, coord))
        assert valid_draft(draft) and len(draft) == 4 * seats
        details[game_id] = {'name': name, 'season': season, 'seats': seats,
                            'scores': scores, 'draft': draft}
    return (dict(games=len(details), leagues=len(tables['leagues']), player_rows=len(tables['players']),
                 simulation_game_rows=len(tables['simulation_games']), by_seats=seat_counts,
                 score_at_least_10_by_seats=score_counts, complete_ordered_drafts=len(details),
                 four_seat_settlement_choices=seat_counts[4]*8, **stats), details, board_index)


def raw_draft(events):
    draft = []
    seen = set()
    for kind, value in events:
        if kind == 'SOCDiceResult':
            break
        if kind == 'SOCPutPiece':
            match = PIECE.search(value)
            if match:
                actor, kind_id, hex_coord = match.groups()
                piece = (int(actor), int(kind_id), int(hex_coord, 16))
                if piece not in seen:
                    draft.append(piece)
                    seen.add(piece)
    return draft


def trade_annotations(z):
    act_types = {'Offer', 'Accept', 'Refusal', 'Counteroffer'}
    docs = [n for n in z.namelist() if '/units/GOLD/' in n and n.endswith('.aa')]
    counts = defaultdict(Counter)
    for doc in docs:
        spans, acts = [], []
        for unit in ElementTree.fromstring(z.read(doc)).findall('unit'):
            tag = unit.findtext('characterisation/type')
            if tag not in act_types and tag not in ('Turn', 'NonplayerTurn'):
                continue
            lo = int(unit.find('positioning/start/singlePosition').get('index'))
            hi = int(unit.find('positioning/end/singlePosition').get('index'))
            (acts if tag in act_types else spans).append((lo, hi, tag))
        spans.sort()
        offsets = [lo for lo, _, _ in spans]
        for lo, hi, tag in acts:
            idx = bisect_right(offsets, lo) - 1
            assert idx >= 0 and hi <= spans[idx][1]
            counts[spans[idx][2]][tag] += 1
    return {'documents': len(docs), 'speaker_type_and_label': counts}


def cohort(raw_id, sql_name):
    if raw_id.startswith('pilot'):
        return 'pilot'
    if 'practice' in (raw_id + ' ' + sql_name).lower():
        return 'practice'
    return 'league' if re.fullmatch(r's[12]-league[\w]+-game\d+', raw_id) else 'unclassified'


def inspect(zip_path, sql_path):
    sources = {'situated_zip': source(zip_path, ZIP_URL, ZIP_SHA),
               'sql_dump': source(sql_path, SQL_URL, SQL_SHA)}
    sql_stats, sql_games, board_index = sql_summary(sql_path)
    counts, event_coverage, seat_counts, clean_seats = Counter(), Counter(), Counter(), Counter()
    by_cohort = defaultdict(Counter)
    robot_flags = Counter()
    selected, exceptions, joins = [], [], []
    with zipfile.ZipFile(zip_path) as z:
        for member in sorted(n for n in z.namelist() if n.endswith('.soclog')):
            game = PurePosixPath(member).parts[4]
            events = [m.groups() for line in z.read(member).decode(errors='replace').splitlines()
                      if (m := EVENT.search(line))]
            event_coverage.update({kind for kind, _ in events if kind in COVERAGE})
            matches = set()
            for kind, value in events:
                if kind == 'SOCBoardLayout':
                    terrain, indexes = LAYOUT.search(value).groups()
                    board = (ints(terrain), tuple(RAW_PIPS[i] for i in ints(indexes)))
                    if board in board_index:
                        matches.add(board_index[board])
                    else:
                        counts['unmatched_layout_messages'] += 1
                elif kind == 'SOCSitDown':
                    robot_flags[value.rsplit('robotFlag=', 1)[-1]] += 1
            assert len(matches) == 1
            game_id = next(iter(matches))
            record = sql_games[game_id]
            draft = raw_draft(events)
            seats = len({p[0] for p in draft})
            seat_counts[seats] += 1
            clean = valid_draft(draft)
            if clean:
                clean_seats[seats] += 1
            category = cohort(game, record['name'])
            by_cohort[category][seats] += 1
            exact_draft = draft == record['draft']
            counts['identical_sql_and_raw_full_draft'] += exact_draft
            if not clean or not exact_draft:
                exceptions.append({'raw_id': game, 'sql_id': int(game_id), 'valid_wire_snake': clean,
                                   'ordered_wire_pieces': len(draft), 'ordered_sql_pieces': len(record['draft']),
                                   'identical_draft': exact_draft})
            if seats == 4 and category == 'league' and clean and exact_draft and max(record['scores']) >= 10:
                selected.append(game)
            joins.append((game, game_id))
        annotations = trade_annotations(z)
    assert len({game_id for _, game_id in joins}) == len(joins)
    return {
        'sources': sources,
        'raw': {'games': len(joins), 'by_seats': seat_counts, 'clean_snake_by_seats': clean_seats,
                'cohort_by_seats': by_cohort, 'with_event_type': event_coverage,
                'sitdown_messages_by_robot_flag': robot_flags, 'gold_annotations': annotations},
        'sql': sql_stats,
        'overlap': {'unique_layout_and_pips_one_to_one': len(joins), 'sql_only_games': len(sql_games)-len(joins),
                    **counts, 'draft_exceptions': exceptions},
        'completed_four_seat_league_with_agreeing_drafts': {
            'games': sorted(selected), 'count': len(selected), 'settlement_choices': 8*len(selected)},
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('situated_zip', type=Path)
    parser.add_argument('human_sql', type=Path)
    args = parser.parse_args()
    json.dump(inspect(args.situated_zip, args.human_sql), sys.stdout, indent=2, sort_keys=True)
    print()
