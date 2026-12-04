// SPDX-License-Identifier: GPL-3.0-only
package soc.robot;

import colonist.jsettlers.PlannerClient;
import java.lang.reflect.Field;
import java.util.Arrays;
import java.util.Collections;
import java.util.Random;
import soc.baseclient.ServerConnectInfo;
import soc.game.SOCBoard;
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
import soc.message.SOCDevCardAction;
import soc.message.SOCAcceptOffer;
import soc.message.SOCMakeOffer;
import soc.message.SOCMessage;
import soc.message.SOCPutPiece;
import soc.message.SOCRejectOffer;
import soc.server.SOCServer;
import soc.util.CappedQueue;

/** Exercise the desktop adapter and its real Python worker without opening the GUI. */
public final class PracticePlannerTest {
    private static final ServerConnectInfo LOCAL = new ServerConnectInfo("practice", null);

    private static final class Loopback extends SOCRobotClient {
        int settlements;
        int roads;
        int rolls;
        int cardsBought;
        int citiesRequested;
        SOCResourceSet discarded;
        int bankTrades;
        int ends;
        SOCTradeOffer sent;

        Loopback() {
            this("focal");
        }

        Loopback(String nickname) {
            super(LOCAL, nickname, "");
        }

        @Override
        public void playDevCard(SOCGame game, int type) {
            if (type != SOCDevCardConstants.ROADS || !game.canPlayRoadBuilding(0))
                throw new AssertionError("illegal card");
            game.playRoadBuilding();
        }

        @Override
        public void putPiece(SOCGame game, SOCPlayingPiece piece) {
            SOCPlayer owner = piece.getPlayer();
            if (piece.getType() == SOCPlayingPiece.SETTLEMENT) {
                if (!owner.isPotentialSettlement(piece.getCoordinates()))
                    throw new AssertionError("illegal settlement");
                game.putPiece(piece);
                settlements++;
                return;
            }
            if (piece.getType() != SOCPlayingPiece.ROAD
                    || !owner.isPotentialRoad(piece.getCoordinates()))
                throw new AssertionError("illegal road");
            game.putPiece(piece);
            roads++;
        }

        @Override
        public void rollDice(SOCGame game) {
            rolls++;
        }

        @Override
        public void discard(SOCGame game, SOCResourceSet cards) {
            if (!game.canDiscard(0, cards))
                throw new AssertionError("illegal discard");
            discarded = cards;
        }

        @Override
        public void buyDevCard(SOCGame game) {
            if (!game.couldBuyDevCard(game.getCurrentPlayerNumber()))
                throw new AssertionError("illegal development purchase");
            cardsBought++;
        }

        @Override
        public void bankTrade(SOCGame game, SOCResourceSet give, SOCResourceSet get) {
            if (!game.canMakeBankTrade(give, get))
                throw new AssertionError("illegal fallback bank trade");
            game.makeBankTrade(give, get);
            bankTrades++;
        }

        @Override
        public void offerTrade(SOCGame game, SOCTradeOffer offer) {
            sent = offer;
        }

        @Override
        public void buildRequest(SOCGame game, int piece) {
            if (piece == SOCPlayingPiece.CITY && game.couldBuildCity(0)) {
                citiesRequested++;
                return;
            }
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
        PlannerClient planner = new PlannerClient(LOCAL, client.getNickname(), "");
        SOCRobotBrain brain = planner.createBrain(SOCServer.ROBOT_PARAMS_DEFAULT, game, new CappedQueue<>());
        brain.client = client;
        brain.setOurPlayerData();
        return brain;
    }

    private static void threeOpenings() {
        SOCGame game = newGame("Practice opponent selection", 0);
        for (int seat = 0; seat < 3; seat++) {
            game.setCurrentPlayerNumber(seat);
            game.setGameState(SOCGame.START1A);
            Loopback client = new Loopback(game.getPlayer(seat).getName());
            SOCRobotBrain brain = newBrain(game, client);
            brain.placeFirstSettlement(-1);
            game.setGameState(SOCGame.START1B);
            brain.planAndPlaceInitRoad();
            if (client.settlements != 1 || client.roads != 1)
                throw new AssertionError("expected a legal opening from seat " + seat);
            if (seat == 2) {
                game.setGameState(SOCGame.PLAY1);
                game.setCurrentDice(6);
                game.setNumDevCards(25);
                SOCResourceSet hand = game.getPlayer(seat).getResources();
                hand.add(1, SOCResourceConstants.SHEEP);
                hand.add(1, SOCResourceConstants.WHEAT);
                hand.add(1, SOCResourceConstants.ORE);
                if (!game.couldBuyDevCard(seat))
                    throw new AssertionError("expected a funded development card");
                brain.planAndDoActionForPLAY1();
                if (client.cardsBought + client.ends != 1)
                    throw new AssertionError("expected a post-roll spending decision");
            }
        }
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

    private static void developmentHistory() {
        SOCGame game = newGame("public card history", 2);
        game.setFirstPlayer(2);
        Loopback client = new Loopback();
        SOCRobotBrain brain = newBrain(game, client);
        String name = game.getName();
        game.setGameState(SOCGame.START1A);
        brain.resetFieldsAndBuildingPlan();
        brain.handlePUTPIECE_updateGameData(new SOCPutPiece(name, 2, SOCPlayingPiece.SETTLEMENT, 0x67));
        for (int turn = 0; turn <= 18; turn++) {
            int seat = (2 + turn) % 4;
            // These are the same updates SOCRobotBrain applies on a TURN message.
            game.setGameState(SOCGame.ROLL_OR_CARD);
            game.setCurrentPlayerNumber(seat);
            game.updateAtTurn();
            brain.resetFieldsAndBuildingPlan();
            brain.resetFieldsAndBuildingPlan();
            if (turn == 0) {
                for (int i = 0; i < 2; i++)
                    brain.handleDEVCARDACTION(new SOCDevCardAction(name, seat,
                            SOCDevCardAction.DRAW, SOCDevCardConstants.UNKNOWN));
            } else if (turn == 2) {
                brain.handleDEVCARDACTION(new SOCDevCardAction(name, seat,
                        SOCDevCardAction.DRAW, SOCDevCardConstants.MARKET));
            } else if (turn == 4) {
                brain.handleDEVCARDACTION(new SOCDevCardAction(name, seat,
                        SOCDevCardAction.PLAY, SOCDevCardConstants.KNIGHT));
            } else if (turn == 16) {
                game.setGameState(SOCGame.PLACING_FREE_ROAD1);
                brain.handlePUTPIECE_updateGameData(new SOCPutPiece(name, seat, SOCPlayingPiece.ROAD, 0x67));
                game.setGameState(SOCGame.PLAY1);
                brain.handlePUTPIECE_updateGameData(new SOCPutPiece(name, seat, SOCPlayingPiece.ROAD, 0x78));
                game.setGameState(SOCGame.PLACING_SETTLEMENT);
                brain.handlePUTPIECE_updateGameData(new SOCPutPiece(name, seat, SOCPlayingPiece.SETTLEMENT, 0x89));
                game.setGameState(SOCGame.PLACING_CITY);
                brain.handlePUTPIECE_updateGameData(new SOCPutPiece(name, seat, SOCPlayingPiece.CITY, 0x67));
            }
        }
        // Public supply can be empty while the players still hold cards.
        game.setNumDevCards(0);
        brain.ourTurn = true;
        brain.waitingForOurTurn = false;
        brain.rollOrPlayKnightOrExpectDice();
        if (client.rolls != 1)
            throw new AssertionError("expected the real Practice worker to roll");
    }

    private static SOCGame marketGame(int firstPlayer) throws Exception {
        SOCGame game = new SOCGame("shop for a city");
        Field random = SOCBoard.class.getDeclaredField("rand");
        random.setAccessible(true);
        ((Random) random.get(game.getBoard())).setSeed(2604);
        game.getBoard().makeNewBoard(null);
        for (int seat = 0; seat < 4; seat++)
            game.addPlayer(seat == 0 ? "focal" : "other" + seat, seat);
        game.setFirstPlayer(firstPlayer); // Native and policy seat numbers differ.
        game.setCurrentPlayerNumber(0);
        game.setGameState(SOCGame.ROLL_OR_CARD);
        game.updateAtTurn();
        game.setGameState(SOCGame.PLAY1);
        game.setCurrentDice(6);
        game.setNumDevCards(25);
        game.putPiece(new SOCSettlement(game.getPlayer(0), 0x67, null));
        return game;
    }

    private static SOCRobotBrain marketBrain(SOCGame game, Loopback client, PlannerClient planner) {
        CappedQueue<SOCMessage> incoming = new CappedQueue<>();
        SOCRobotBrain brain = planner.createBrain(SOCServer.ROBOT_PARAMS_DEFAULT, game, incoming);
        planner.robotBrains.put(game.getName(), brain);
        planner.brainQs.put(game.getName(), incoming);
        brain.client = client;
        brain.setOurPlayerData();
        return brain;
    }

    /** Forward even a duplicated refusal to the proposing worker just once. */
    private static void directedReply() throws Exception {
        SOCGame game = marketGame(3);
        game.putPiece(new SOCSettlement(game.getPlayer(1), 0x89, null));
        SOCResourceSet focal = game.getPlayer(0).getResources();
        focal.add(3, SOCResourceConstants.ORE);
        focal.add(1, SOCResourceConstants.WHEAT);
        focal.add(2, SOCResourceConstants.WOOD);
        game.getPlayer(1).getResources().add(2, SOCResourceConstants.WHEAT);
        Loopback client = new Loopback();
        PlannerClient planner = new PlannerClient(LOCAL, "focal", "");
        SOCRobotBrain brain = marketBrain(game, client, planner);
        brain.planAndDoActionForPLAY1();
        SOCTradeOffer offer = client.sent;
        if (offer == null || !offer.getTo()[1] || !game.canMakeTrade(0, 1))
            throw new AssertionError("expected a funded directed offer to native seat 1");
        planner.treat(new SOCMakeOffer(game.getName(), offer));
        planner.treat(new SOCRejectOffer(game.getName(), 1));
        planner.treat(new SOCRejectOffer(game.getName(), 1));
        brain.handleTradeResponse(1, false);
        client.sent = null;
        brain.planAndDoActionForPLAY1();
        if (client.sent != null)
            throw new AssertionError("directed V9 may submit only one offer per turn");
    }

    /** Drive two native transfers through the real Python V9 worker and its normal play menu. */
    private static void dynamicCity() throws Exception {
        SOCGame game = marketGame(2);
        SOCResourceSet focal = game.getPlayer(0).getResources();
        focal.add(2, SOCResourceConstants.WHEAT);
        focal.add(2, SOCResourceConstants.WOOD);
        focal.add(1, SOCResourceConstants.ORE);
        for (int seat = 1; seat <= 2; seat++)
            game.getPlayer(seat).getResources().add(1, SOCResourceConstants.ORE);
        Loopback client = new Loopback();
        PlannerClient planner = new PlannerClient(LOCAL, "focal", "");
        SOCRobotBrain brain = marketBrain(game, client, planner);
        for (int seat = 1; seat <= 2; seat++) {
            client.sent = null;
            brain.planAndDoActionForPLAY1();
            SOCTradeOffer offer = client.sent;
            if (offer == null || !offer.getTo()[seat] || !offer.getTo()[2] || offer.getTo()[0]
                    || offer.getTo()[3] || !game.canMakeTrade(0, seat))
                throw new AssertionError("expected a funded offer to ore seller " + seat);
            if (offer.getGiveSet().getAmount(SOCResourceConstants.WOOD) != 1
                    || offer.getGetSet().getAmount(SOCResourceConstants.ORE) != 1)
                throw new AssertionError("expected one wood for one ore");
            planner.treat(new SOCMakeOffer(game.getName(), offer));
            game.makeTrade(0, seat);
            planner.treat(new SOCAcceptOffer(game.getName(), seat, 0, offer.getGiveSet(), offer.getGetSet()));
            brain.handleTradeResponse(seat, true);
            game.getPlayer(0).setCurrentOffer(null);
        }
        if (!game.couldBuildCity(0))
            throw new AssertionError("two transfers must fund the city this turn");
        brain.planAndDoActionForPLAY1();
        if (client.citiesRequested != 1)
            throw new AssertionError("expected the worker to request the funded city");

        // Another seat rolls seven. The worker chooses per card and Java submits the bundle.
        game.setCurrentPlayerNumber(3);
        game.setCurrentDice(7);
        game.setGameState(SOCGame.WAITING_FOR_DISCARDS);
        game.getPlayer(0).setNeedToDiscard(true);
        focal.add(4, SOCResourceConstants.WOOD);
        brain.discard(focal.getTotal() / 2);
        if (client.discarded == null || client.discarded.getTotal() != 4)
            throw new AssertionError("expected a legal four-card discard from nine");
    }

    private static void settleTeamOffer(SOCGame game, SOCRobotBrain proposer, Loopback outbound,
            int sender, SOCRobotBrain receiver, int recipient, int sent, int requested) {
        SOCTradeOffer offer = outbound.sent;
        boolean[] audience = new boolean[game.maxPlayers];
        audience[recipient] = true;
        if (offer == null || offer.getFrom() != sender || !Arrays.equals(offer.getTo(), audience)
                || offer.getGiveSet().getTotal() != sent || offer.getGetSet().getTotal() != requested)
            throw new AssertionError("unexpected team offer: " + offer);
        if (receiver.considerOffer(offer) != SOCRobotNegotiator.ACCEPT_OFFER
                || !game.canMakeTrade(sender, recipient))
            throw new AssertionError("team offer must be accepted and legal in JSettlers");
        game.makeTrade(sender, recipient);
        proposer.handleTradeResponse(recipient, true);
        game.getPlayer(sender).setCurrentOffer(null);
        outbound.sent = null;
    }

    private static void coalitionCity() {
        SOCGame game = newGame("V10 Joke city", 1);
        game.isPractice = true;
        game.setFirstPlayer(2);
        game.setCurrentDice(6);
        game.setNumDevCards(25);
        Loopback[] clients = new Loopback[3];
        SOCRobotBrain[] brains = new SOCRobotBrain[3];
        for (int seat = 0; seat < brains.length; seat++)
            game.getPlayer(seat).setRobotFlag(true, false);
        for (int seat = 0; seat < brains.length; seat++) {
            clients[seat] = new Loopback(game.getPlayer(seat).getName());
            brains[seat] = newBrain(game, clients[seat]);
        }
        SOCPlayer carry = game.getPlayer(0); // The human is seat 3.
        game.putPiece(new SOCSettlement(carry, 0x67, null));
        carry.getResources().add(2, SOCResourceConstants.WOOD);
        carry.getResources().add(1, SOCResourceConstants.WHEAT);
        SOCResourceSet feeder = game.getPlayer(1).getResources();
        feeder.add(2, SOCResourceConstants.ORE);
        feeder.add(1, SOCResourceConstants.SHEEP);
        game.getPlayer(2).getResources().add(2, SOCResourceConstants.WHEAT);

        brains[1].planAndDoActionForPLAY1();
        settleTeamOffer(game, brains[1], clients[1], 1, brains[0], 0, 3, 1);
        brains[1].planAndDoActionForPLAY1();
        if (clients[1].ends != 1 || clients[1].sent != null)
            throw new AssertionError("the helper should end its turn after donating");

        SOCResourceSet ore = new SOCResourceSet(0, 2, 0, 0, 0, 0);
        SOCResourceSet wood = new SOCResourceSet(0, 0, 0, 0, 1, 0);
        game.setCurrentPlayerNumber(3);
        game.getPlayer(3).getResources().add(ore);
        SOCTradeOffer humanOffer = new SOCTradeOffer(game.getName(), 3,
                new boolean[] {true, false, false, false}, ore, wood);
        game.getPlayer(3).setCurrentOffer(humanOffer);
        if (!game.canMakeTrade(3, 0)
                || brains[0].considerOffer(humanOffer) != SOCRobotNegotiator.REJECT_OFFER)
            throw new AssertionError("the carry should decline a funded human offer");
        game.getPlayer(3).setCurrentOffer(null);

        feeder.add(2, SOCResourceConstants.ORE);
        game.setCurrentPlayerNumber(0);
        brains[0].planAndDoActionForPLAY1();
        settleTeamOffer(game, brains[0], clients[0], 0, brains[1], 1, 1, 3);
        brains[0].planAndDoActionForPLAY1();
        settleTeamOffer(game, brains[0], clients[0], 0, brains[2], 2, 1, 2);
        brains[0].planAndDoActionForPLAY1();
        if (clients[0].citiesRequested != 1 || clients[0].sent != null)
            throw new AssertionError("both helpers should fund a city for the carry");
    }

    public static void main(String[] args) throws Exception {
        switch (args[0]) {
        case "three-openings": threeOpenings(); break;
        case "pre-roll-roads": preRollWin(); break;
        case "winning-city-trade": cityTrade(); break;
        case "failed-worker-trades": failedWorkerTrades(); break;
        case "development-history": developmentHistory(); break;
        case "dynamic-city": dynamicCity(); break;
        case "coalition-city": coalitionCity(); break;
        case "directed-reply": directedReply(); break;
        default: throw new IllegalArgumentException(args[0]);
        }
    }
}
