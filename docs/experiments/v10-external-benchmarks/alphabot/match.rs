// Build as an additional catan-sim binary in the pinned upstream workspace.
use catan_core::{
    board::topology,
    game::{Action, CatanGame},
    players::Player,
    robber::get_stealable_players,
    trading::get_bank_trade_rate,
};
use catan_env::{alpha::AlphaBot, net::MlpNet};
use rand::{rngs::SmallRng, Rng, SeedableRng};
use serde_json::{json, Value};
use std::{
    env,
    io::{self, BufRead, Write},
    path::Path,
    sync::Arc,
    time::Instant,
};

fn describe(game: &CatanGame, a: Action) -> Value {
    use Action::*;
    match a {
        PlaceInitialSettlement { vertex, .. } | BuildSettlement { vertex, .. } => {
            json!(["BUILD_SETTLEMENT", vertex])
        }
        PlaceInitialRoad { edge, .. } | BuildRoad { edge, .. } => json!(["BUILD_ROAD", edge]),
        BuildCity { vertex, .. } => json!(["BUILD_CITY", vertex]),
        RollDice { .. } => json!(["ROLL"]),
        BuyDevCard { .. } => json!(["BUY_DEVELOPMENT_CARD"]),
        PlayKnight { .. } => json!(["PLAY_KNIGHT_CARD"]),
        PlayRoadBuilding { .. } => json!(["PLAY_ROAD_BUILDING"]),
        PlayYearOfPlenty { r1, r2, .. } => json!(["PLAY_YEAR_OF_PLENTY", r1, r2]),
        PlayMonopoly { resource, .. } => json!(["PLAY_MONOPOLY", resource]),
        MoveRobber { tile, .. } => json!([
            "MOVE_ROBBER",
            tile,
            get_stealable_players(&game.state, tile as usize)
        ]),
        StealResource { victim, .. } => json!(["STEAL", victim]),
        DiscardResource { resource, .. } => json!(["DISCARD_RESOURCE", resource]),
        TradeWithBank { player, give, recv } => json!([
            "MARITIME_TRADE",
            give,
            recv,
            get_bank_trade_rate(&game.state, player as usize, give as usize)
        ]),
        ProposeTrade {
            give,
            give_amount,
            recv,
            ..
        } => json!(["OFFER_TRADE", give, give_amount, recv]),
        RespondTrade { accept, .. } => json!([if accept {
            "ACCEPT_TRADE"
        } else {
            "REJECT_TRADE"
        }]),
        ConfirmTrade { partner, .. } => json!(["CONFIRM_TRADE", partner]),
        EndTurn { .. } => json!(["END_TURN"]),
    }
}

fn main() {
    let args: Vec<_> = env::args().collect();
    let seed: u64 = args[2].parse().unwrap();
    let lineup = args[3].as_bytes();
    assert!(lineup.len() == 4 && lineup.iter().all(|&c| c == b'A' || c == b'V'));
    let net = Arc::new(MlpNet::load(Path::new(&args[1])));
    let mut rng = SmallRng::seed_from_u64(seed);
    let mut agents: Vec<_> = (0..4)
        .map(|_| AlphaBot::new(rng.gen(), net.clone(), 8, 96, 300))
        .collect();
    let mut g = CatanGame::new(4, seed);
    g.record_history = false;
    let t = topology();
    println!(
        "{}",
        json!({"board":[g.state.tile_resources,g.state.tile_numbers,g.state.port_types,t.port_vertices,t.tile_vertices,t.edge_vertices.to_vec()]})
    );
    let mut lines = io::stdin().lock().lines();
    let mut audience = Vec::<usize>::new();
    let mut offer_id: Option<usize> = None;
    let mut victim: i8 = -1;
    let mut steps = 0;
    let max_turns = args[4].parse().unwrap();
    let max_steps = args[5].parse().unwrap();
    let mut decisions: [Vec<u64>; 4] = std::array::from_fn(|_| Vec::new());
    while !g.is_game_over() && g.state.turn < max_turns && steps < max_steps {
        let p = g.current_player();
        let s = &g.state;
        let valid = g.valid_actions();
        assert!(!valid.is_empty());
        let a = if matches!(valid[0], Action::RespondTrade { .. }) && !audience.contains(&p) {
            Action::RespondTrade {
                player: p as u8,
                accept: false,
            }
        } else if lineup[p] == b'A' {
            let started = Instant::now();
            let action = agents[p].choose_action(&g, &valid);
            decisions[p].push(started.elapsed().as_micros() as u64);
            action
        } else if matches!(valid[0], Action::StealResource { .. }) {
            Action::StealResource {
                player: p as u8,
                victim,
                forced: None,
            }
        } else {
            let started = Instant::now();
            let players: Vec<_> = (0..4)
                .map(|q| {
                    json!([
                        q,
                        s.calculate_victory_points(q) - s.dev_cards[q][1] as i32,
                        s.total_resources(q),
                        s.dev_cards[q].iter().sum::<i8>(),
                        15 - s.roads_built[q],
                        5 - s.settlements_built[q],
                        4 - s.cities_built[q],
                        s.road_lengths[q],
                        s.knights_played[q],
                        s.longest_road_player == q as i8,
                        s.largest_army_player == q as i8
                    ])
                })
                .collect();
            println!(
                "{}",
                json!({"seat":p,"turn":s.turn,"owner":s.current_player,"played":s.dev_card_played_this_turn,
                "rolled":s.has_rolled,"phase":format!("{:?}",g.game_phase),"turn_phase":format!("{:?}",g.turn_phase),
                "discard":g.pending_discards.get(g.discard_idx).map_or(0,|x|x.1),"free":g.roads_to_place,
                "offer":g.trade_offer.map(|o|json!([offer_id.unwrap(),o.proposer,o.give,o.give_amount,o.recv,audience])),"players":players,
                "hand":s.resources[p],"dev":s.dev_cards[p],"vertices":s.vertices.to_vec(),"edges":s.edges.to_vec(),
                "bank":s.bank,"development_left":s.dev_deck.len()-s.dev_deck_idx,
                "robber":s.robber_tile,"version":steps,"menu":valid.iter().map(|&a|describe(&g,a)).collect::<Vec<_>>()})
            );
            io::stdout().flush().unwrap();
            let (index, target, seats): (usize, i8, Vec<usize>) =
                serde_json::from_str(&lines.next().unwrap().unwrap()).unwrap();
            decisions[p].push(started.elapsed().as_micros() as u64);
            let selected = valid[index];
            match selected {
                Action::MoveRobber { .. } => victim = target,
                Action::ProposeTrade { .. } => {
                    assert!(!seats.is_empty() && seats.iter().all(|&seat| seat < 4 && seat != p));
                    audience = seats;
                }
                _ => {}
            }
            selected
        };
        if matches!(a, Action::ProposeTrade { .. }) {
            offer_id = Some(steps);
            if lineup[p] == b'A' {
                audience = (0..4).filter(|&seat| seat != p).collect();
            }
        }
        let offered = matches!(a, Action::ProposeTrade { .. }).then_some(&audience);
        let invited = audience.contains(&p);
        assert!(valid.contains(&a));
        let before = s.resources;
        let label = describe(&g, a);
        assert!(g.execute_action(&a));
        let delta: Vec<[i16; 5]> = (0..4)
            .map(|q| std::array::from_fn(|r| g.state.resources[q][r] - before[q][r]))
            .collect();
        println!(
            "{}",
            json!({"event":label,"actor":p,"delta":delta,"roll":g.state.dice_roll,
                "version":steps,"offer_id":offer_id,"audience":offered,"invited":invited,
                "offer_open":g.trade_offer.is_some()})
        );
        if g.trade_offer.is_none() {
            audience.clear();
            offer_id = None;
        }
        steps += 1;
    }
    let latency: Vec<_> = decisions
        .iter_mut()
        .map(|values| {
            values.sort_unstable();
            let count = values.len();
            json!({"count": count, "sum_us": values.iter().sum::<u64>(),
               "p95_us": count.checked_sub(1).map(|_| values[(95 * count).div_ceil(100) - 1]),
               "max_us": values.last()})
        })
        .collect();
    println!(
        "{}",
        json!({"winner":g.winner(),"turns":g.state.turn,"steps":steps,"latency":latency,
               "vp":(0..4).map(|q|g.state.calculate_victory_points(q)).collect::<Vec<_>>()})
    );
}
