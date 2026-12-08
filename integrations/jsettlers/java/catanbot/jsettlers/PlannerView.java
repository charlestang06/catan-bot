// SPDX-License-Identifier: GPL-3.0-only
package catanbot.jsettlers;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.TreeSet;
import soc.game.SOCBoard;
import soc.game.SOCDevCardConstants;
import soc.game.SOCGame;
import soc.game.SOCPlayer;
import soc.game.SOCPlayingPiece;
import soc.game.SOCResourceConstants;
import soc.game.SOCResourceSet;
import soc.game.SOCTradeOffer;

final class PlannerView {
    // Python's observation contracts use this order.
    static final int[] RESOURCES = {
        SOCResourceConstants.WOOD, SOCResourceConstants.CLAY, SOCResourceConstants.SHEEP,
        SOCResourceConstants.WHEAT, SOCResourceConstants.ORE
    };
    private static final int[] DEVELOPMENTS = {
        SOCDevCardConstants.KNIGHT, SOCDevCardConstants.DISC,
        SOCDevCardConstants.MONO, SOCDevCardConstants.ROADS
    };

    static final class Choice {
        final String kind;
        final Integer target, partner, resource, second;
        final SOCResourceSet give, receive;

        Choice(String kind) {
            this(kind, null, null, null, null, null, null);
        }

        Choice(String kind, int target) {
            this(kind, target, null, null, null, null, null);
        }

        Choice(String kind, Integer target, Integer partner, Integer resource, Integer second,
                SOCResourceSet give, SOCResourceSet receive) {
            this.kind = kind;
            this.target = target;
            this.partner = partner;
            this.resource = resource;
            this.second = second;
            this.give = give;
            this.receive = receive;
        }

        Object[] wire() {
            return new Object[] {kind, target, partner, resource, second,
                give == null ? null : resources(give), receive == null ? null : resources(receive)};
        }
    }

    final SOCGame game;
    final SOCBoard board;
    final int[] hexes;
    final TreeSet<Integer> nodes = new TreeSet<>();
    final TreeSet<Integer> edges = new TreeSet<>();
    private final Object[] tiles;
    private final Object[] ports;

    PlannerView(SOCGame game) {
        if (game.isAtServer || game.getBoard().getBoardEncodingFormat() != SOCBoard.BOARD_ENCODING_ORIGINAL)
            throw new IllegalArgumentException("Expected a classic JSettlers robot client board");
        this.game = game;
        board = game.getBoard();
        hexes = board.getLandHexCoords();
        tiles = new Object[hexes.length];
        for (int i = 0; i < hexes.length; i++) {
            int hex = hexes[i];
            int[] corners = board.getAdjacentNodesToHex_arr(hex);
            int[] sides = new int[corners.length];
            for (int j = 0; j < corners.length; j++) {
                nodes.add(corners[j]);
                sides[j] = board.getEdgeBetweenAdjacentNodes(corners[j], corners[(j + 1) % corners.length]);
                edges.add(sides[j]);
            }
            tiles[i] = new Object[] {hex, board.getHexTypeFromCoord(hex),
                Math.max(0, board.getNumberOnHexFromCoord(hex)), corners, sides};
        }
        int[] portEdges = board.getPortsEdges();
        ports = new Object[portEdges.length];
        for (int i = 0; i < portEdges.length; i++) {
            int[] ends = board.getAdjacentNodesToEdge_arr(portEdges[i]);
            ports[i] = new int[] {portEdges[i], board.getPortTypeFromNodeCoord(ends[0])};
        }
    }

    static int[] resources(SOCResourceSet set) {
        int[] cards = new int[RESOURCES.length];
        for (int i = 0; i < cards.length; i++)
            cards[i] = set.getAmount(RESOURCES[i]);
        return cards;
    }

    static int[] publicBank(SOCGame game) {
        int[] stock = TabletopPractice.bankSnapshot(game);
        if (stock == null)
            return null;
        int[] cards = new int[RESOURCES.length];
        for (int i = 0; i < cards.length; i++)
            cards[i] = stock[RESOURCES[i] - SOCResourceConstants.CLAY];
        return cards;
    }

    static void addResourceCardChoices(SOCGame game, List<Choice> menu, boolean monopoly, boolean plenty) {
        int[] bank = plenty ? publicBank(game) : null;
        int count = 0;
        if (plenty && (bank != null || !TabletopPractice.enabled(game)))
            count = bank == null ? 2 : Math.min(2, Arrays.stream(bank).sum());
        for (int i = 0; i < RESOURCES.length; i++) {
            int resource = RESOURCES[i];
            if (monopoly)
                menu.add(new Choice("PLAY_MONOPOLY", null, null, resource, null, null, null));
            if (count == 0 || (bank != null && bank[i] == 0))
                continue;
            if (count == 1) {
                menu.add(new Choice("PLAY_YEAR_OF_PLENTY", null, null, resource, null, null, null));
                continue;
            }
            for (int j = i; j < RESOURCES.length; j++)
                if (bank == null || bank[j] > (j == i ? 1 : 0))
                    menu.add(new Choice("PLAY_YEAR_OF_PLENTY", null, null, resource, RESOURCES[j], null, null));
        }
    }

    static SOCResourceSet resourceSet(int[] cards, int offset) {
        SOCResourceSet set = new SOCResourceSet();
        for (int i = 0; i < RESOURCES.length; i++)
            set.setAmount(cards[offset + i], RESOURCES[i]);
        return set;
    }

    static SOCResourceSet cards(int resource, int count) {
        SOCResourceSet set = new SOCResourceSet();
        set.add(count, resource);
        return set;
    }

    Object[] request(int seat, int sequence, boolean newGame, String phase, int discardRemaining,
            int freeRoads, List<Choice> menu, boolean propose, SOCTradeOffer offer,
            SOCResourceSet hand, List<Object[]> events) {
        SOCPlayer own = game.getPlayer(seat);
        SOCPlayer turn = game.getPlayer(game.getCurrentPlayerNumber());
        List<Object[]> players = new ArrayList<>();
        List<int[]> buildings = new ArrayList<>();
        List<int[]> roads = new ArrayList<>();
        for (int i = 0; i < game.maxPlayers; i++) {
            if (game.isSeatVacant(i))
                continue;
            SOCPlayer p = game.getPlayer(i);
            SOCResourceSet seen = i == seat ? hand : p.getResources();
            players.add(new Object[] {i, p.getPublicVP(), seen.getTotal(),
                p.getInventory().getTotal(), p.getNumPieces(SOCPlayingPiece.ROAD),
                p.getNumPieces(SOCPlayingPiece.SETTLEMENT), p.getNumPieces(SOCPlayingPiece.CITY),
                p.getLongestRoadLength(), p.getNumKnights(), p.hasLongestRoad(), p.hasLargestArmy(),
                resources(seen)});
            for (SOCPlayingPiece piece : p.getPieces()) {
                int coord = piece.getCoordinates();
                switch (piece.getType()) {
                case SOCPlayingPiece.SETTLEMENT:
                    buildings.add(new int[] {coord, i, 1});
                    break;
                case SOCPlayingPiece.CITY:
                    buildings.add(new int[] {coord, i, 2});
                    break;
                case SOCPlayingPiece.ROAD:
                    roads.add(new int[] {coord, i});
                    break;
                default:
                    throw new IllegalStateException("Unexpected classic board piece");
                }
            }
        }
        int[] dev = new int[5];
        for (int i = 0; i < DEVELOPMENTS.length; i++)
            dev[i] = own.getInventory().getAmount(DEVELOPMENTS[i]);
        dev[4] = own.getInventory().getNumVPItems();

        Object[] trade = offer == null ? null : new Object[] {offer.getFrom(),
            resources(offer.getGiveSet()), resources(offer.getGetSet())};
        return new Object[] {newGame ? new Object[] {tiles, ports} : null, seat,
            game.getFirstPlayer(), game.vp_winner, phase, sequence, game.getTurnCount(),
            turn.getPlayerNumber(), game.getCurrentDice() > 0, turn.hasPlayedDevCard(),
            discardRemaining, freeRoads, trade, players.toArray(), resources(hand),
            dev, buildings.toArray(), roads.toArray(), board.getRobberHex(),
            menu.stream().map(Choice::wire).toArray(), propose, events.toArray()};
    }
}
