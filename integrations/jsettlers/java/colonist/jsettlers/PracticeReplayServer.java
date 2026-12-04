// SPDX-License-Identifier: GPL-3.0-only
package colonist.jsettlers;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;
import java.util.Properties;
import java.util.TreeSet;
import soc.game.SOCBoard;
import soc.game.SOCGame;
import soc.game.SOCPlayer;
import soc.game.SOCPlayingPiece;
import soc.game.SOCResourceSet;
import soc.game.SOCTradeOffer;
import soc.message.*;
import soc.server.SOCServer;

/** Local journal of selected public server broadcasts, independent of the planner workers. */
public final class PracticeReplayServer extends SOCServer {
    private final Path directory;
    private final Map<String, SOCGame> games = new HashMap<>();
    private final Map<SOCGame, Path> files = new HashMap<>();

    public PracticeReplayServer(String port, Properties properties, Path directory) {
        super(port, properties);
        this.directory = directory;
    }

    @Override
    public boolean isRecordGameEventsActive() {
        return true;
    }

    @Override
    protected synchronized void startEmptyLog(SOCGame game, boolean reset) {
        files.remove(games.put(game.getName(), game));
    }

    @Override
    public synchronized void endLog(SOCGame game) {
        games.remove(game.getName(), game);
        files.remove(game);
    }

    // Only the all-player broadcast hook is implemented. Private draws, steals,
    // chat and incoming client requests never become part of this journal.
    @Override
    public synchronized void recordGameEvent(String name, SOCMessage message) {
        boolean starting = message instanceof SOCStartGame;
        SOCGame game = games.get(name);
        if (game == null || (!starting && !files.containsKey(game)))
            return;
        try {
            String event = eventFields(game, message);
            if (event == null)
                return;
            if (starting) {
                Files.createDirectories(directory);
                Path file = Files.createTempFile(directory, "practice-", ".jsonl");
                files.put(game, file);
                System.err.println("Practice public replay: " + file.toAbsolutePath());
            }
            int[] vp = new int[game.maxPlayers];
            int[] lengths = new int[game.maxPlayers];
            for (int seat = 0; seat < vp.length; seat++) {
                vp[seat] = game.getPlayer(seat).getPublicVP();
                lengths[seat] = game.getPlayer(seat).getLongestRoadLength();
            }
            String row = "{" + event + ",\"turn\":" + game.getTurnCount()
                    + ",\"active\":" + game.getCurrentPlayerNumber() + ",\"vp\":" + Arrays.toString(vp)
                    + ",\"lengths\":" + Arrays.toString(lengths)
                    + ",\"road\":" + seat(game.getPlayerWithLongestRoad())
                    + ",\"army\":" + seat(game.getPlayerWithLargestArmy()) + "}";
            Files.write(files.get(game), Collections.singletonList(row), StandardCharsets.UTF_8,
                    StandardOpenOption.APPEND);
            if (message instanceof SOCGameStats)
                endLog(game);
        } catch (IOException | RuntimeException ex) {
            endLog(game);
            System.err.println("Practice public replay stopped: " + ex);
        }
    }

    private static int seat(SOCPlayer player) {
        return player == null ? -1 : player.getPlayerNumber();
    }

    private static String resources(SOCResourceSet cards) {
        return Arrays.toString(PlannerView.resources(cards));
    }

    private static String price(SOCResourceSet give, SOCResourceSet get) {
        return ",\"give\":" + resources(give) + ",\"get\":" + resources(get);
    }

    private static String type(String kind) {
        return "\"type\":\"" + kind + "\"";
    }

    private static String actor(String kind, int seat) {
        return type(kind) + ",\"seat\":" + seat;
    }

    private static String start(SOCGame game) {
        boolean[] robots = new boolean[game.maxPlayers], occupied = new boolean[game.maxPlayers];
        for (int i = 0; i < robots.length; i++) {
            robots[i] = game.getPlayer(i).isRobot();
            occupied[i] = !game.isSeatVacant(i);
        }
        SOCBoard board = game.getBoard();
        int[] hexes = board.getLandHexCoords(), portEdges = board.getPortsEdges();
        int[][] tiles = new int[hexes.length][9], ports = new int[portEdges.length][3];
        for (int i = 0; i < hexes.length; i++) {
            int hex = hexes[i];
            tiles[i][0] = hex;
            tiles[i][1] = board.getHexTypeFromCoord(hex);
            tiles[i][2] = Math.max(0, board.getNumberOnHexFromCoord(hex));
            System.arraycopy(board.getAdjacentNodesToHex_arr(hex), 0, tiles[i], 3, 6);
        }
        for (int i = 0; i < portEdges.length; i++) {
            int[] ends = board.getAdjacentNodesToEdge_arr(portEdges[i]);
            ports[i] = new int[] {board.getPortTypeFromNodeCoord(ends[0]), ends[0], ends[1]};
        }
        TreeSet<Integer> legalRoads = new TreeSet<>(board.initPlayerLegalRoads());
        int[][] edges = new int[legalRoads.size()][];
        int index = 0;
        for (int edge : legalRoads) {
            int[] ends = board.getAdjacentNodesToEdge_arr(edge);
            edges[index++] = new int[] {edge, ends[0], ends[1]};
        }
        return type("start") + ",\"schema\":1,\"target\":" + game.vp_winner
                + ",\"practice_opponent\":\"" + PlannerClient.opponentName() + "\""
                + ",\"robots\":" + Arrays.toString(robots) + ",\"occupied\":" + Arrays.toString(occupied)
                + ",\"tiles\":" + Arrays.deepToString(tiles) + ",\"ports\":" + Arrays.deepToString(ports)
                + ",\"edges\":" + Arrays.deepToString(edges) + ",\"robber\":" + board.getRobberHex();
    }

    private static String eventFields(SOCGame game, SOCMessage message) {
        if (message instanceof SOCStartGame)
            return start(game);
        if (message instanceof SOCTurn)
            return actor("turn", ((SOCTurn) message).getPlayerNumber());
        if (message instanceof SOCDiceResult)
            return type("roll") + ",\"dice\":" + ((SOCDiceResult) message).getResult();
        if (message instanceof SOCDiceResultResources) {
            int[][] gains = new int[game.maxPlayers][5];
            // The outgoing message exposes decoded player lists only on clients.
            // The server populates its wire data from these public per-roll gains.
            for (int seat = 0; seat < gains.length; seat++)
                if (!game.isSeatVacant(seat))
                    gains[seat] = PlannerView.resources(game.getPlayer(seat).getRolledResources());
            return type("production") + ",\"gains\":" + Arrays.deepToString(gains);
        }
        if (message instanceof SOCPutPiece) {
            SOCPutPiece move = (SOCPutPiece) message;
            String piece;
            switch (move.getPieceType()) {
            case SOCPlayingPiece.ROAD: piece = "road"; break;
            case SOCPlayingPiece.SETTLEMENT: piece = "settlement"; break;
            case SOCPlayingPiece.CITY: piece = "city"; break;
            default: return null;
            }
            return actor("build", move.getPlayerNumber()) + ",\"piece\":\"" + piece
                    + "\",\"coord\":" + move.getCoordinates();
        }
        if (message instanceof SOCMakeOffer) {
            SOCTradeOffer offer = ((SOCMakeOffer) message).getOffer();
            return actor("offer", offer.getFrom()) + ",\"to\":" + Arrays.toString(offer.getTo())
                    + price(offer.getGiveSet(), offer.getGetSet());
        }
        if (message instanceof SOCRejectOffer)
            return actor("reject", ((SOCRejectOffer) message).getPlayerNumber());
        if (message instanceof SOCAcceptOffer) {
            SOCAcceptOffer done = (SOCAcceptOffer) message;
            if (done.getResToAcceptingPlayer() == null || done.getResToOfferingPlayer() == null)
                return null;
            return actor("trade", done.getOfferingNumber()) + ",\"partner\":" + done.getAcceptingNumber()
                    + price(done.getResToAcceptingPlayer(), done.getResToOfferingPlayer());
        }
        if (message instanceof SOCBankTrade) {
            SOCBankTrade trade = (SOCBankTrade) message;
            return actor("bank", trade.getPlayerNumber()) + price(trade.getGiveSet(), trade.getGetSet());
        }
        if (message instanceof SOCMoveRobber) {
            SOCMoveRobber move = (SOCMoveRobber) message;
            return actor("robber", move.getPlayerNumber()) + ",\"coord\":" + move.getCoordinates();
        }
        if (message instanceof SOCSimpleAction) {
            SOCSimpleAction action = (SOCSimpleAction) message;
            if (action.getActionType() == SOCSimpleAction.DEVCARD_BOUGHT)
                return actor("buy_dev", action.getPlayerNumber());
        }
        if (message instanceof SOCDevCardAction) {
            SOCDevCardAction action = (SOCDevCardAction) message;
            if (action.getAction() == SOCDevCardAction.PLAY)
                return actor("play_dev", action.getPlayerNumber()) + ",\"card\":" + action.getCardType();
        }
        if (message instanceof SOCGameStats && game.getGameState() == SOCGame.OVER) {
            return type("finish") + ",\"winner\":" + seat(game.getPlayerWithWin())
                    + ",\"scores\":" + Arrays.toString(((SOCGameStats) message).getScores());
        }
        return null;
    }
}
