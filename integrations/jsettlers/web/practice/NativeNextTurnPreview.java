// SPDX-License-Identifier: GPL-3.0-only
package osp.jsettlers;

import static osp.jsettlers.Json.array;
import static osp.jsettlers.Json.integer;
import static osp.jsettlers.Json.object;

import catanbot.jsettlers.TabletopPractice;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import soc.game.SOCBoard;
import soc.game.SOCDevCard;
import soc.game.SOCGame;
import soc.game.SOCPlayer;
import soc.game.SOCPlayingPiece;
import soc.game.SOCResourceSet;
import soc.web.NextTurnPreview;

/** Run an isolated Compact256 search on a hypothetical post-roll menu for the human seat. */
public final class NativeNextTurnPreview implements NextTurnPreview {
    private static final ExecutorService SEARCH = Executors.newSingleThreadExecutor(task -> {
        Thread thread = new Thread(task, "practice-turn-preview");
        thread.setDaemon(true);
        return thread;
    });
    private static final String[] RESOURCES = {"brick", "ore", "wool", "grain", "lumber"};
    private static final String[] DEVELOPMENT = {"knight", "road_building", "year_of_plenty", "monopoly", "victory_point"};
    private static final int[] DECK = {14, 2, 2, 2, 5};
    private static final long SEED = 917406L;
    private static final List<Object> PASS = array("end_turn");

    private String requestedKey;
    private String resultKey;
    private Future<List<?>> pending;
    private List<?> choice;
    private OSPGame osp;

    @Override
    @SuppressWarnings("unchecked")
    public Map<String, Object> view(SOCGame game, SOCPlayer player, String phase) {
        if (game.getRoundCount() < 1 || !(phase.equals("waiting") || phase.equals("roll"))
                || game.getGameState() >= SOCGame.OVER) {
            invalidate();
            return null;
        }
        if (osp == null || osp.game != game) osp = new OSPGame(game);

        // The web client's copy may be between messages for a roll or a trade.
        int[] bank = TabletopPractice.bankSnapshot(game);
        if (bank == null) return object("status", "thinking");
        int seat = osp.seatOf(player.getPlayerNumber());
        Map<String, Object> state = osp.state(seat);
        state.putAll(object("prompt", "main", "current", (long) seat, "on_turn", (long) seat,
                "free_roads", 0L, "offer", null));
        List<Map<String, Object>> players = (List<Map<String, Object>>) state.get("players");
        for (int i = 0; i < game.maxPlayers; i++) {
            // The seated client records opponents' development cards as unknown inventory items.
            players.get(i).put("development_size", (long) game.getPlayer(osp.playerOf(i)).getInventory().getTotal());
        }
        List<Object> legal = osp.purchases(seat);
        for (String give : RESOURCES) {
            int type = OSPGame.resourceType(give);
            int rate = player.getPortFlag(type) ? 2 : player.getPortFlag(SOCBoard.MISC_PORT) ? 3 : 4;
            if (player.getResources().getAmount(type) < rate) continue;
            for (String get : RESOURCES)
                if (!get.equals(give) && bank[OSPGame.resourceType(get) - 1] > 0)
                    legal.add(array("bank_trade", object("give", object(give, (long) rate), "get", object(get, 1L))));
        }
        legal.add(PASS);

        // Every payload is detached from the mutable client game before it reaches the worker.
        String key = Json.write(array(state, legal), true);
        if (pending != null && pending.isDone()) {
            resultKey = requestedKey;
            try {
                choice = pending.get();
            } catch (ExecutionException error) {
                choice = null;
                System.err.println("Practice turn preview: " + error.getCause());
            } catch (InterruptedException error) {
                Thread.currentThread().interrupt();
                choice = null;
            }
            pending = null;
        }
        if (legal.size() == 1) return describe(player, PASS);
        if (key.equals(resultKey)) return choice == null ? object("status", "unavailable") : describe(player, choice);
        if (pending == null) {
            if (!sampleHiddenCards(state, seat)) return object("status", "thinking");
            Map<String, Object> before = object("type", "before", "game_id", game.getName(), "seat", (long) seat,
                    "players", (long) game.maxPlayers, "ruleset", OSPRobotBrain.ruleset(game),
                    "budget", OSPRobotBrain.BUDGET, "seed", SEED, "board", osp.board.boardJson(), "state", state);
            requestedKey = key;
            pending = SEARCH.submit(() -> search(before, legal));
        }
        return object("status", "thinking");
    }

    private void invalidate() {
        if (pending != null) pending.cancel(true);
        pending = null;
        resultKey = null;
        choice = null;
    }

    @Override
    public void close() {
        invalidate();
    }

    @SuppressWarnings("unchecked")
    static boolean sampleHiddenCards(Map<String, Object> state, int seat) {
        List<Map<String, Object>> players = (List<Map<String, Object>>) state.get("players");
        Map<String, Object> own = players.get(seat);
        Map<String, Object> bank = (Map<String, Object>) state.get("bank");
        Map<String, Object> hand = (Map<String, Object>) own.get("hand");
        Map<String, Object> cards = (Map<String, Object>) own.get("development");
        List<String> resources = new ArrayList<>(), development = new ArrayList<>();
        int expectedResources = 0, expectedCards = 0, playedKnights = 0;
        for (Map<String, Object> player : players) {
            playedKnights += integer(((Map<?, ?>) player.get("played")).get("knight"));
            if (player == own) continue;
            expectedResources += integer(player.get("hand_size"));
            expectedCards += integer(player.get("development_size"));
        }
        for (String resource : RESOURCES) {
            int hidden = 19 - integer(bank.get(resource)) - integer(hand.get(resource));
            if (hidden < 0) return false;
            resources.addAll(Collections.nCopies(hidden, resource));
        }
        for (int i = 0; i < DEVELOPMENT.length; i++) {
            String card = DEVELOPMENT[i];
            int hidden = DECK[i] - integer(cards.get(card)) - (i == 0 ? playedKnights : 0);
            if (hidden < 0) return false;
            development.addAll(Collections.nCopies(hidden, card));
        }
        if (resources.size() != expectedResources || development.size() < expectedCards + integer(bank.get("development")))
            return false;
        // The remaining unobserved development cards include the deck and previously played non-Knights.
        Random random = new Random(SEED);
        Collections.shuffle(resources, random);
        Collections.shuffle(development, random);
        for (Map<String, Object> player : players) {
            if (player == own) continue;
            Map<String, Object> sampled = draw(development, DEVELOPMENT, integer(player.get("development_size")));
            player.put("hand", draw(resources, RESOURCES, integer(player.get("hand_size"))));
            player.put("development", sampled);
            player.put("vp", (long) integer(player.get("public_vp")) + integer(sampled.get("victory_point")));
        }
        return true;
    }

    private static Map<String, Object> draw(List<String> pool, String[] types, int count) {
        Map<String, Object> result = object();
        for (String type : types) result.put(type, 0L);
        for (int i = 0; i < count; i++) {
            String type = pool.remove(pool.size() - 1);
            result.put(type, (long) integer(result.get(type)) + 1);
        }
        return result;
    }

    private static List<?> search(Map<String, Object> before, List<Object> legal) throws Exception {
        String python = System.getProperty("osp.v12.python");
        try (AgentProcess agent = new AgentProcess(
                List.of(python, "-B", "-m", "catan_bot.adapters.compact256_practice"), null)) {
            agent.send(object("type", "handshake", "protocol", "osp", "version", 2L));
            Map<String, Object> handshake = agent.receive(10_000);
            if (!"handshake".equals(handshake.get("type")) || !"truth".equals(handshake.get("needs")))
                throw new IOException("Compact256 handshake failed");
            Object game = before.get("game_id");
            agent.send(before);
            Map<String, Object> ready = agent.receive(10_000);
            if (!"ready".equals(ready.get("type")) || !game.equals(ready.get("game_id")))
                throw new IOException("Compact256 rejected the preview position: " + ready);
            agent.send(object("type", "decide", "game_id", game, "seat", before.get("seat"),
                    "n", 0L, "state", before.get("state"), "legal", legal, "hash", OSPGame.hash(before.get("state"))));
            Map<String, Object> reply = agent.receive(10_000);
            Object action = reply.get("action");
            if (!"decide".equals(reply.get("type")) || !game.equals(reply.get("game_id"))
                    || !Long.valueOf(0).equals(reply.get("n")) || !legal.contains(action))
                throw new IOException("Compact256 returned no valid preview move: " + reply);
            return (List<?>) action;
        }
    }

    private Map<String, Object> describe(SOCPlayer player, List<?> move) {
        String kind = (String) move.get(0);
        Map<String, Object> result = object("status", "ready");
        switch (kind) {
            case "build_road":
                int edge = osp.board.edge(move.get(1));
                result.putAll(object("piece", "road", "coordinate", edge));
                if (player.getNumPieces(SOCPlayingPiece.SETTLEMENT) > 0) {
                    for (int end : osp.game.getBoard().getAdjacentNodesToEdge_arr(edge)) {
                        if (player.isLegalSettlement(end) && !player.isPotentialSettlement(end)) {
                            result.put("opensSettlement", end);
                            SOCResourceSet remaining = new SOCResourceSet(player.getResources());
                            remaining.subtract(SOCPlayingPiece.getResourcesToBuild(SOCPlayingPiece.ROAD));
                            SOCResourceSet missing = shortfall(remaining,
                                    SOCPlayingPiece.getResourcesToBuild(SOCPlayingPiece.SETTLEMENT));
                            if (missing.getTotal() > 0) result.put("detail", "Then I’d need " + basket(missing)
                                    + " to afford a settlement there.");
                            break;
                        }
                    }
                }
                break;
            case "build_settlement":
            case "build_city":
                result.putAll(object("piece", kind.substring("build_".length()), "coordinate", osp.board.node(move.get(1))));
                break;
            case "buy_development":
                result.put("move", "I’d buy a development card.");
                break;
            case "bank_trade":
                Map<?, ?> trade = (Map<?, ?>) move.get(1);
                SOCResourceSet give = OSPGame.resourceSet(trade.get("give")), get = OSPGame.resourceSet(trade.get("get"));
                result.put("move", "I’d trade " + basket(give) + " for " + basket(get) + " at the bank.");
                SOCResourceSet after = new SOCResourceSet(player.getResources());
                after.subtract(give);
                after.add(get);
                result.put("detail", nextPurchase(player, after, true));
                break;
            default:
                result.put("move", "I’d hold these cards.");
                result.put("detail", nextPurchase(player, player.getResources(), false));
        }
        return result;
    }

    private String nextPurchase(SOCPlayer player, SOCResourceSet hand, boolean afterTrade) {
        int[] pieces = {SOCPlayingPiece.SETTLEMENT, SOCPlayingPiece.CITY, SOCPlayingPiece.ROAD, -2};
        String[] names = {"a settlement", "a city", "a road", "a development card"};
        boolean[] sites = {player.hasPotentialSettlement(), player.hasPotentialCity(), player.hasPotentialRoad(),
                osp.game.getNumDevCards() > 0};
        int closest = Integer.MAX_VALUE;
        String detail = null;
        for (int i = 0; i < pieces.length; i++) {
            int type = pieces[i];
            if (!sites[i] || (type >= 0 && player.getNumPieces(type) == 0)) continue;
            SOCResourceSet cost = type >= 0 ? SOCPlayingPiece.getResourcesToBuild(type) : SOCDevCard.COST;
            if (afterTrade) {
                if (hand.contains(cost) && !player.getResources().contains(cost))
                    return "That would make " + names[i] + " affordable.";
            } else {
                SOCResourceSet missing = shortfall(hand, cost);
                if (missing.getTotal() > 0 && missing.getTotal() < closest) {
                    closest = missing.getTotal();
                    detail = "You’re " + basket(missing) + " short of " + names[i] + ".";
                }
            }
        }
        return detail;
    }

    private static SOCResourceSet shortfall(SOCResourceSet hand, SOCResourceSet cost) {
        SOCResourceSet missing = new SOCResourceSet(cost);
        missing.subtract(hand);
        return missing;
    }

    private static String basket(SOCResourceSet cards) {
        List<String> terms = new ArrayList<>();
        for (String resource : RESOURCES) {
            int count = cards.getAmount(OSPGame.resourceType(resource));
            if (count > 0) terms.add(count + " " + resource);
        }
        return String.join(" and ", terms);
    }
}
