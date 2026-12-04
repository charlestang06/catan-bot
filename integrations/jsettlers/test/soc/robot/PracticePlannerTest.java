// SPDX-License-Identifier: GPL-3.0-only
package soc.robot;

import colonist.jsettlers.PlannerClient;
import java.util.Collections;
import soc.baseclient.ServerConnectInfo;
import soc.game.SOCCity;
import soc.game.SOCDevCardConstants;
import soc.game.SOCGame;
import soc.game.SOCInventory;
import soc.game.SOCPlayer;
import soc.game.SOCPlayingPiece;
import soc.game.SOCResourceConstants;
import soc.game.SOCResourceSet;
import soc.game.SOCRoad;
import soc.game.SOCSettlement;
import soc.game.SOCTradeOffer;
import soc.server.SOCServer;
import soc.util.CappedQueue;

/** Exercise the desktop adapter and its real Python worker without opening the GUI. */
public final class PracticePlannerTest {
    private static final ServerConnectInfo LOCAL = new ServerConnectInfo("practice", null);

    private static final class Loopback extends SOCRobotClient {
        int roads;
        int rolls;
        int bankTrades;
        int ends;

        Loopback() {
            super(LOCAL, "focal", "");
        }

        @Override
        public void playDevCard(SOCGame game, int type) {
            if (type != SOCDevCardConstants.ROADS || !game.canPlayRoadBuilding(0))
                throw new AssertionError("illegal card");
            game.playRoadBuilding();
        }

        @Override
        public void putPiece(SOCGame game, SOCPlayingPiece piece) {
            if (piece.getType() != SOCPlayingPiece.ROAD
                    || !game.getPlayer(0).isPotentialRoad(piece.getCoordinates()))
                throw new AssertionError("illegal road");
            game.putPiece(piece);
            roads++;
        }

        @Override
        public void rollDice(SOCGame game) {
            rolls++;
        }

        @Override
        public void bankTrade(SOCGame game, SOCResourceSet give, SOCResourceSet get) {
            if (!game.canMakeBankTrade(give, get))
                throw new AssertionError("illegal fallback bank trade");
            game.makeBankTrade(give, get);
            bankTrades++;
        }

        @Override
        public void buildRequest(SOCGame game, int piece) {
            if (piece != SOCPlayingPiece.ROAD || !game.couldBuildRoad(0))
                throw new AssertionError("expected the funded fallback road");
            game.buyRoad(0);
        }

        @Override
        public void endTurn(SOCGame game) {
            ends++;
        }
    }

    private static SOCGame newGame(String name, int turn) {
        SOCGame game = new SOCGame(name);
        game.getBoard().makeNewBoard(null);
        for (int seat = 0; seat < 4; seat++)
            game.addPlayer(seat == 0 ? "focal" : "opponent" + seat, seat);
        game.setCurrentPlayerNumber(turn);
        game.setFirstPlayer(0);
        game.setGameState(SOCGame.PLAY1);
        return game;
    }

    private static SOCRobotBrain newBrain(SOCGame game, Loopback client) {
        PlannerClient planner = new PlannerClient(LOCAL, "focal", "");
        SOCRobotBrain brain = planner.createBrain(SOCServer.ROBOT_PARAMS_DEFAULT, game, new CappedQueue<>());
        brain.client = client;
        brain.setOurPlayerData();
        return brain;
    }

    private static void preRollWin() {
        SOCGame game = newGame("pre-roll win", 0);
        SOCPlayer focal = game.getPlayer(0);
        for (int node : new int[] {0x67, 0x89, 0x45}) {
            game.putPiece(new SOCSettlement(focal, node, null));
            if (node != 0x45)
                game.putPiece(new SOCCity(focal, node, null));
        }
        for (int edge : new int[] {0x67, 0x78, 0x88})
            game.putPiece(new SOCRoad(focal, edge, null));
        for (int point : new int[] {SOCDevCardConstants.MARKET, SOCDevCardConstants.UNIV, SOCDevCardConstants.CAP})
            focal.getInventory().addDevCard(1, SOCInventory.OLD, point);
        focal.getInventory().addDevCard(1, SOCInventory.OLD, SOCDevCardConstants.ROADS);
        game.setCurrentDice(0);
        game.setGameState(SOCGame.ROLL_OR_CARD);
        if (focal.getTotalVP() != 8 || focal.getLongestRoadLength() != 3)
            throw new AssertionError("expected eight points and a three-road chain");

        Loopback client = new Loopback();
        SOCRobotBrain brain = newBrain(game, client);
        brain.ourTurn = true;
        brain.waitingForOurTurn = false;
        brain.rollOrPlayKnightOrExpectDice();
        if (game.getGameState() != SOCGame.PLACING_FREE_ROAD1)
            throw new AssertionError("missed pre-roll Road Building win");
        for (int step = 0; step < 2; step++) {
            brain.handleGAMESTATE(game.getGameState());
            brain.placeIfExpectPlacing();
        }
        game.checkForWinner();
        if (client.roads != 2 || game.getPlayerWithWin() != focal || client.rolls != 0)
            throw new AssertionError("expected two legal roads to claim Longest Road and win before rolling");
        if (brain.expectPLAY1)
            throw new AssertionError("pre-roll Road Building cannot expect a post-roll continuation");
    }

    private static void cityTrade() {
        SOCGame game = newGame("city trade", 1);
        game.setFirstPlayer(2);  // Exercise the adapter's native-to-planner seat rotation.
        game.setCurrentDice(6);
        SOCPlayer proposer = game.getPlayer(1);
        for (int node : new int[] {0x67, 0x89, 0x45, 0xab}) {
            game.putPiece(new SOCSettlement(proposer, node, null));
            if (node == 0x67 || node == 0x89)
                game.putPiece(new SOCCity(proposer, node, null));
        }
        proposer.setNumKnights(3);
        game.setPlayerWithLargestArmy(proposer);
        proposer.getResources().add(3, SOCResourceConstants.ORE);
        proposer.getResources().add(1, SOCResourceConstants.WHEAT);
        proposer.getResources().add(1, SOCResourceConstants.WOOD);
        proposer.getResources().add(1, SOCResourceConstants.SHEEP);
        SOCPlayer focal = game.getPlayer(0);
        int[] focalSites = new int[5];
        for (int i = 0; i < focalSites.length; i++) {
            focalSites[i] = Collections.min(focal.getLegalSettlements());
            game.putPiece(new SOCSettlement(focal, focalSites[i], null));
            if (i < 2)
                game.putPiece(new SOCCity(focal, focalSites[i], null));
        }
        focal.getResources().add(3, SOCResourceConstants.WHEAT);
        focal.getResources().add(1, SOCResourceConstants.CLAY);

        SOCResourceSet give = new SOCResourceSet();
        give.add(1, SOCResourceConstants.WOOD);
        SOCResourceSet get = new SOCResourceSet();
        get.add(1, SOCResourceConstants.WHEAT);
        SOCTradeOffer offer = new SOCTradeOffer(game.getName(), 1,
                new boolean[] {true, false, false, false}, give, get);
        proposer.setCurrentOffer(offer);
        SOCRobotBrain brain = newBrain(game, new Loopback());
        if (!game.canMakeTrade(1, 0) || focal.getPublicVP() != 7 || proposer.getPublicVP() != 8
                || !focal.hasPotentialRoad() || game.couldBuildRoad(0))
            throw new AssertionError("expected a legal trade for the last card of a road at seven vs eight");
        if (brain.considerOffer(offer) != SOCRobotNegotiator.REJECT_OFFER)
            throw new AssertionError("should decline the higher-scoring player even for the missing wood");

        game.putPiece(new SOCCity(focal, focalSites[2], null));
        if (focal.getPublicVP() != proposer.getPublicVP())
            throw new AssertionError("expected tied visible scores");
        if (brain.considerOffer(offer) != SOCRobotNegotiator.ACCEPT_OFFER)
            throw new AssertionError("should accept the same road-funding trade with a tied player");

        SOCResourceSet sheep = new SOCResourceSet();
        sheep.add(1, SOCResourceConstants.SHEEP);
        SOCTradeOffer neutral = new SOCTradeOffer(game.getName(), 1,
                new boolean[] {true, false, false, false}, sheep, get);
        proposer.setCurrentOffer(neutral);
        if (!game.canMakeTrade(1, 0) || brain.considerOffer(neutral) != SOCRobotNegotiator.REJECT_OFFER)
            throw new AssertionError("should decline affordable sheep for wheat that funds no purchase");

        proposer.setCurrentOffer(offer);
        game.putPiece(new SOCCity(proposer, 0x45, null));
        game.putPiece(new SOCCity(focal, focalSites[3], null));
        if (proposer.getPublicVP() != 9 || focal.getPublicVP() != 9 || game.couldBuildCity(1))
            throw new AssertionError("expected the proposer to be one wheat short of a winning city");
        if (brain.considerOffer(offer) != SOCRobotNegotiator.REJECT_OFFER)
            throw new AssertionError("should reject the exchange that funds the winning city");

        // Resolve the other branch under native rules to establish what accepting would allow.
        game.makeTrade(1, 0);
        if (!game.couldBuildCity(1))
            throw new AssertionError("trade failed to fund the final city");
        game.buyCity(1);
        game.putPiece(new SOCCity(proposer, 0xab, null));
        game.checkForWinner();
        if (game.getPlayerWithWin() != proposer)
            throw new AssertionError("expected the proposer to win with the funded city");
    }

    private static void failedWorkerTrades() {
        SOCGame game = newGame("failed worker trades", 1);
        game.setCurrentDice(6);
        SOCPlayer focal = game.getPlayer(0);
        game.putPiece(new SOCSettlement(focal, 0x67, null));
        focal.getResources().add(4, SOCResourceConstants.ORE);
        focal.getResources().add(1, SOCResourceConstants.WOOD);
        SOCResourceSet give = new SOCResourceSet();
        SOCResourceSet get = new SOCResourceSet();
        give.add(1, SOCResourceConstants.CLAY);
        get.add(1, SOCResourceConstants.ORE);
        game.getPlayer(1).getResources().add(give);
        SOCTradeOffer offer = new SOCTradeOffer(game.getName(), 1,
                new boolean[] {true, false, false, false}, give, get);
        game.getPlayer(1).setCurrentOffer(offer);
        Loopback client = new Loopback();
        SOCRobotBrain brain = newBrain(game, client);
        brain.negotiator = new SOCRobotNegotiator(brain) {
            @Override
            public int considerOffer2(SOCTradeOffer deal, int seat) {
                throw new AssertionError("unverified incoming player trade reached the native negotiator");
            }
            @Override
            public SOCTradeOffer makeOffer(SOCBuildPlan plan) {
                throw new AssertionError("unverified outgoing player trade reached the native negotiator");
            }
        };
        if (!game.canMakeTrade(1, 0) || brain.considerOffer(offer) != SOCRobotNegotiator.REJECT_OFFER)
            throw new AssertionError("expected the failed worker to decline a legal offer");

        game.getPlayer(1).setCurrentOffer(null);
        game.setCurrentPlayerNumber(0);
        brain.ourTurn = true;
        brain.waitingForOurTurn = false;
        brain.setDoneTrading(false);
        brain.buildingPlan.push(new SOCPossibleRoad(focal, 0x67, Collections.emptyList()));
        brain.planAndDoActionForPLAY1();
        if (!brain.doneTrading || brain.waitingForTradeResponse || client.bankTrades != 1)
            throw new AssertionError("expected fallback to bank for brick without waiting on another player");
        brain.clearTradingFlags(false, false, false);
        brain.planAndDoActionForPLAY1();
        brain.handleGAMESTATE(game.getGameState());
        brain.placeIfExpectPlacing();
        brain.handleGAMESTATE(SOCGame.PLAY1);
        brain.planAndDoActionForPLAY1();
        if (client.roads != 1 || client.ends != 1)
            throw new AssertionError("expected fallback to place its road and end the turn");
    }

    public static void main(String[] args) {
        switch (args[0]) {
        case "pre-roll-roads": preRollWin(); break;
        case "winning-city-trade": cityTrade(); break;
        case "failed-worker-trades": failedWorkerTrades(); break;
        default: throw new IllegalArgumentException(args[0]);
        }
    }
}
