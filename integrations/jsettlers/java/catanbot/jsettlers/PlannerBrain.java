// SPDX-License-Identifier: GPL-3.0-only
package catanbot.jsettlers;

import catanbot.jsettlers.PlannerView.Choice;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.function.IntPredicate;
import soc.game.SOCBoard;
import soc.game.SOCCity;
import soc.game.SOCDevCardConstants;
import soc.game.SOCGame;
import soc.game.SOCPlayer;
import soc.game.SOCPlayingPiece;
import soc.game.SOCResourceSet;
import soc.game.SOCRoad;
import soc.game.SOCSettlement;
import soc.game.SOCTradeOffer;
import soc.message.SOCDevCardAction;
import soc.message.SOCMakeOffer;
import soc.message.SOCMessage;
import soc.message.SOCPutPiece;
import soc.message.SOCRejectOffer;
import soc.robot.RobberStrategy;
import soc.robot.SOCRobotBrain;
import soc.robot.SOCRobotNegotiator;
import soc.util.CappedQueue;
import soc.util.CutoffExceededException;
import soc.util.SOCRobotParameters;

import static catanbot.jsettlers.PlannerView.RESOURCES;
import static catanbot.jsettlers.PlannerView.cards;

final class PlannerBrain extends SOCRobotBrain {
    private PlannerBridge bridge;
    private PlannerView view;
    private final ForecastMessages forecastMessages;
    private boolean workerFailed;
    private boolean plannerRoadBuilding;
    private final boolean trace = Boolean.getBoolean("catan.trace");
    private final List<Object[]> developmentEvents = new ArrayList<>();
    private final ArrayDeque<Integer> recentTurnEnds = new ArrayDeque<>();
    private int lastTurnOwner = -1;
    private int sequence;
    private int offeredTurn = -1;
    private int offersThisTurn;
    private final boolean dynamicTrading = PlannerClient.usesDynamicTrading(PlannerClient.opponentName());
    private final boolean recordsTradeReplies = dynamicTrading || PlannerClient.opponentName().startsWith("v9");
    private final boolean jokeMode = PlannerClient.JOKE_OPPONENT.equals(PlannerClient.opponentName());
    private int coalitionInvited;
    private boolean replyingAsCoalition;
    final MarketReplies tradeReplies = new MarketReplies(!dynamicTrading);
    private Integer robberPartner;
    // Market frames and pending submissions are applied by the brain thread, in wire order.
    private TabletopPractice.Offer tabletopOffer;
    private long tabletopClosedThrough;
    private SOCTradeOffer tabletopPendingOffer;
    private long tabletopPendingGeneration;
    private long tabletopSent;

    PlannerBrain(PlannerClient client, SOCRobotParameters params, SOCGame game,
            CappedQueue<SOCMessage> messages) {
        this(client, params, game, messages, PlannerClient.usesHandForecast(PlannerClient.opponentName())
                ? new ForecastMessages(messages) : null);
    }

    private PlannerBrain(PlannerClient client, SOCRobotParameters params, SOCGame game,
            CappedQueue<SOCMessage> messages, ForecastMessages forecast) {
        super(client, params, game, forecast == null ? messages : forecast);
        forecastMessages = forecast;
    }

    @Override
    public void run() {
        try {
            super.run();
        } finally {
            if (bridge != null)
                bridge.close();
        }
    }

    private PlannerView view() {
        if (view == null)
            view = new PlannerView(game);
        return view;
    }

    private PracticeCoalition coalition() {
        return jokeMode ? PracticeCoalition.at(game) : null;
    }

    private Choice choose(String phase, List<Choice> menu) {
        return choose(phase, menu, 0, 0, ourPlayerData.getResources(), false, null);
    }

    private Choice choose(String phase, List<Choice> menu, int discards, int freeRoads,
            SOCResourceSet hand, boolean propose, SOCTradeOffer offer) {
        if (workerFailed || menu.isEmpty())
            return null;
        try {
            boolean first = bridge == null;
            if (first) {
                bridge = new PlannerBridge();
                PracticeCoalition team = coalition();
                if (team != null && ourPlayerNumber == team.carry)
                    System.err.println("V10 Joke carry: " + ourPlayerName
                            + " (seat " + ourPlayerNumber + ") vs " + game.getPlayer(team.human).getName());
            }
            Object[] request = view().request(ourPlayerNumber, ++sequence, first,
                    phase, discards, freeRoads, menu, propose, offer, hand, developmentEvents);
            if (recordsTradeReplies) {
                request = Arrays.copyOf(request, request.length + 1);
                request[request.length - 1] = tradeReplies.take();
            }
            // Archived experiment workers retain their original wire contract.
            if (!bridge.archivedWorker) {
                request = Arrays.copyOf(request, 24);
                request[23] = game.getNumDevCards();
            }
            if (forecastMessages != null) {
                request = Arrays.copyOf(request, 25);
                request[24] = forecastMessages.take(ourPlayerData.getResources());
            }
            if (!bridge.archivedWorker) {
                int[] bank = PlannerView.publicBank(game);
                if (bank != null) {
                    request = Arrays.copyOf(request, 26);
                    request[25] = bank;
                }
            }
            int[] answer = bridge.choose(request);
            if (answer.length == 12 && answer[0] == (dynamicTrading ? -2 : -1) && propose) {
                SOCTradeOffer outgoing = outgoingTrade(answer);
                if (outgoing == null)
                    throw new IllegalArgumentException("Python planner returned an invalid trade");
                sendOffer(outgoing, recordsTradeReplies);
                log("OFFER_TRADE", outgoing);
                return null;
            }
            if (answer.length != 1 || answer[0] < 0 || answer[0] >= menu.size())
                throw new IllegalArgumentException("Python planner returned an invalid menu index");
            Choice choice = menu.get(answer[0]);
            log(choice.kind, offer);
            return choice;
        } catch (Exception error) {
            workerFailed = true;
            if (bridge != null) {
                bridge.close();
                bridge = null;
            }
            System.err.println("Catan Agent " + ourPlayerName + " fell back to JSettlers for "
                    + game.getName() + ": " + error);
            return null;
        }
    }

    private void log(String action, SOCTradeOffer offer) {
        if (!trace)
            return;
        String line = "Catan Agent " + ourPlayerName + " " + action;
        if (offer != null) {
            SOCPlayer proposer = game.getPlayer(offer.getFrom());
            line += " turn=" + game.getTurnCount() + " proposer=" + proposer.getName()
                    + " publicVP=" + proposer.getPublicVP()
                    + " gives=" + Arrays.toString(PlannerView.resources(offer.getGiveSet()))
                    + " asks=" + Arrays.toString(PlannerView.resources(offer.getGetSet()));
        }
        System.err.println(line);
    }

    @Override
    protected void handleDEVCARDACTION(SOCDevCardAction message) {
        super.handleDEVCARDACTION(message);
        if (message.getAction() == SOCDevCardAction.DRAW) {
            // The buyer receives a private face, everyone else receives UNKNOWN.
            // The purchase itself is public in both cases.
            developmentEvents.add(new Object[] {++sequence, "BUY_DEVELOPMENT_CARD", message.getPlayerNumber()});
        } else if (message.getAction() == SOCDevCardAction.PLAY) {
            String kind;
            switch (message.getCardType()) {
            case SOCDevCardConstants.KNIGHT: kind = "PLAY_KNIGHT_CARD"; break;
            case SOCDevCardConstants.DISC: kind = "PLAY_YEAR_OF_PLENTY"; break;
            case SOCDevCardConstants.MONO: kind = "PLAY_MONOPOLY"; break;
            case SOCDevCardConstants.ROADS: kind = "PLAY_ROAD_BUILDING"; break;
            default: return;
            }
            developmentEvents.add(new Object[] {++sequence, kind, message.getPlayerNumber()});
        }
    }

    @Override
    protected void resetFieldsAndBuildingPlan() {
        super.resetFieldsAndBuildingPlan();
        // SOCRobotBrain calls this after a TURN has updated its owner and count.
        // It can also call it again for a declined request in the same turn.
        int owner = game.getCurrentPlayerNumber();
        if (game.getTurnCount() <= 0 || owner == lastTurnOwner)
            return;
        if (TabletopPractice.enabled(game)) {
            if (tabletopOffer != null) {
                tabletopClosedThrough = tabletopOffer.generation;
                tabletopOffer = null;
            }
            if (tabletopPendingOffer != null)
                finishTabletopWait();
            tradeReplies.expire();
        }
        if (lastTurnOwner >= 0) {
            developmentEvents.add(new Object[] {++sequence, "END_TURN", lastTurnOwner});
            recentTurnEnds.addLast(sequence);
            // Keep four full rounds of spending and at least two completed turns
            // per player. Purchases and revealed cards are deck-bounded and persist.
            if (recentTurnEnds.size() > 16) {
                int cutoff = recentTurnEnds.removeFirst();
                developmentEvents.removeIf(event -> (int) event[0] <= cutoff
                        && ("END_TURN".equals(event[1]) || ((String) event[1]).startsWith("BUILD_")));
            }
        }
        lastTurnOwner = owner;
    }

    @Override
    protected void handlePUTPIECE_updateGameData(SOCPutPiece message) {
        int state = game.getGameState();
        super.handlePUTPIECE_updateGameData(message);
        // Piece broadcasts also occur during setup and for free Road Building placements.
        if (state != SOCGame.PLAY1 && state != SOCGame.PLACING_ROAD
                && state != SOCGame.PLACING_SETTLEMENT && state != SOCGame.PLACING_CITY)
            return;
        String kind;
        switch (message.getPieceType()) {
        case SOCPlayingPiece.ROAD: kind = "BUILD_ROAD"; break;
        case SOCPlayingPiece.SETTLEMENT: kind = "BUILD_SETTLEMENT"; break;
        case SOCPlayingPiece.CITY: kind = "BUILD_CITY"; break;
        default: return;
        }
        developmentEvents.add(new Object[] {++sequence, kind, message.getPlayerNumber()});
    }

    private void addTargets(List<Choice> menu, String kind, Iterable<Integer> coordinates,
            IntPredicate legal) {
        for (int coord : coordinates)
            if (legal.test(coord))
                menu.add(new Choice(kind, coord));
    }

    private int settlement(int fallback) {
        List<Choice> menu = new ArrayList<>();
        addTargets(menu, "BUILD_SETTLEMENT", view().nodes, ourPlayerData::isPotentialSettlement);
        Choice action = choose("BUILD_INITIAL_SETTLEMENT", menu);
        return action == null ? fallback : action.target;
    }

    @Override
    protected void placeFirstSettlement(int fallback) {
        super.placeFirstSettlement(settlement(fallback));
    }

    @Override
    protected void placeInitSettlement(int fallback) {
        super.placeInitSettlement(settlement(fallback));
    }

    @Override
    protected void planAndPlaceInitRoad() {
        List<Choice> menu = new ArrayList<>();
        int node = ourPlayerData.getLastSettlementCoord();
        addTargets(menu, "BUILD_ROAD", view().edges, edge ->
                ourPlayerData.isPotentialRoad(edge) && view().board.isEdgeAdjacentToNode(node, edge));
        Choice action = choose("BUILD_INITIAL_ROAD", menu);
        if (action == null) {
            super.planAndPlaceInitRoad();
            return;
        }
        lastStartingPieceCoord = action.target;
        client.putPiece(game, new SOCRoad(ourPlayerData, action.target, null));
    }

    @Override
    protected void rollOrPlayKnightOrExpectDice() {
        if (workerFailed || !ourTurn || waitingForOurTurn || expectPLAY1 || expectDISCARD
                || expectPLACING_ROBBER || (expectDICERESULT && counter < 4000)) {
            super.rollOrPlayKnightOrExpectDice();
            return;
        }
        List<Choice> menu = new ArrayList<>();
        menu.add(new Choice("ROLL"));
        if (game.canPlayKnight(ourPlayerNumber) && rejectedPlayDevCardType != SOCDevCardConstants.KNIGHT)
            menu.add(new Choice("PLAY_KNIGHT_CARD"));
        addRoadBuilding(menu);
        Choice action = choose("PLAY_TURN", menu);
        if (action == null) {
            super.rollOrPlayKnightOrExpectDice();
            return;
        }
        expectROLL_OR_CARD = false;
        if (action.kind.equals("PLAY_KNIGHT_CARD")) {
            expectPLACING_ROBBER = true;
            playCard(SOCDevCardConstants.KNIGHT);
        } else if (action.kind.equals("PLAY_ROAD_BUILDING")) {
            playRoadBuilding();
        } else {
            expectDICERESULT = true;
            counter = 0;
            client.rollDice(game);
        }
    }

    private List<Choice> normalMenu() {
        List<Choice> menu = new ArrayList<>();
        menu.add(new Choice("END_TURN"));
        int pn = ourPlayerNumber;
        if (failedBuildingAttempts < MAX_DENIED_BUILDING_PER_TURN) {
            if (game.couldBuildRoad(pn))
                addTargets(menu, "BUILD_ROAD", view().edges, ourPlayerData::isPotentialRoad);
            if (game.couldBuildSettlement(pn))
                addTargets(menu, "BUILD_SETTLEMENT", view().nodes, ourPlayerData::isPotentialSettlement);
            if (game.couldBuildCity(pn))
                addTargets(menu, "BUILD_CITY", view().nodes, ourPlayerData::isPotentialCity);
            if (game.couldBuyDevCard(pn))
                menu.add(new Choice("BUY_DEVELOPMENT_CARD"));
        }
        addCards(menu);
        if (failedBankTrades < MAX_DENIED_BANK_TRADES_PER_TURN)
            addMaritimeTrades(menu);
        return menu;
    }

    private void addCards(List<Choice> menu) {
        int pn = ourPlayerNumber;
        if (game.canPlayKnight(pn) && rejectedPlayDevCardType != SOCDevCardConstants.KNIGHT)
            menu.add(new Choice("PLAY_KNIGHT_CARD"));
        addRoadBuilding(menu);
        boolean monopoly = game.canPlayMonopoly(pn) && rejectedPlayDevCardType != SOCDevCardConstants.MONO;
        boolean plenty = game.canPlayDiscovery(pn) && rejectedPlayDevCardType != SOCDevCardConstants.DISC;
        PlannerView.addResourceCardChoices(game, menu, monopoly, plenty);
    }

    private void addRoadBuilding(List<Choice> menu) {
        if (game.canPlayRoadBuilding(ourPlayerNumber) && rejectedPlayDevCardType != SOCDevCardConstants.ROADS
                && ourPlayerData.hasPotentialRoad())
            menu.add(new Choice("PLAY_ROAD_BUILDING"));
    }

    private void addMaritimeTrades(List<Choice> menu) {
        for (int donor : RESOURCES) {
            int ratio = ourPlayerData.getPortFlag(donor) ? 2
                    : ourPlayerData.getPortFlag(SOCBoard.MISC_PORT) ? 3 : 4;
            SOCResourceSet give = cards(donor, ratio);
            for (int recipient : RESOURCES) {
                if (recipient == donor)
                    continue;
                SOCResourceSet get = cards(recipient, 1);
                if (game.canMakeBankTrade(give, get))
                    menu.add(new Choice("MARITIME_TRADE", null, null, null, null, give, get));
            }
        }
    }

    @Override
    protected void planAndDoActionForPLAY1() {
        plannerRoadBuilding = false;
        TabletopPractice.Offer market = tabletopOffer;
        if (TabletopPractice.enabled(game) && (tabletopPendingOffer != null
                || (market != null && market.owner == ourPlayerNumber)))
            return;
        if (dynamicTrading && waitingForTradeResponse)
            return;
        boolean propose = robotParameters.getTradeFlag() == 1 && !game.isGameOptionSet("NT")
                && (offeredTurn != game.getTurnCount() || (dynamicTrading && offersThisTurn < 3));
        PracticeCoalition team = coalition();
        if (team != null) {
            if (offeredTurn != game.getTurnCount())
                coalitionInvited = 0;
            SOCTradeOffer offer = propose ? team.nextOffer(game, ourPlayerNumber, coalitionInvited) : null;
            if (offer != null) {
                for (int seat = 0; seat < game.maxPlayers; seat++)
                    if (offer.getTo()[seat])
                        coalitionInvited |= 1 << seat;
                sendOffer(offer, false);
                log("OFFER_TRADE", offer);
                return;
            }
            if (ourPlayerNumber != team.carry) {
                endPlannerTurn();
                return;
            }
            propose = false;
        }
        Choice action = workerFailed ? null
                : choose("PLAY_TURN", normalMenu(), 0, 0, ourPlayerData.getResources(), propose, null);
        if (action == null) {
            if (!waitingForTradeResponse) {
                // Only the planner prices player offers. Native bank trades and builds
                // still run after the player-trading stage is marked complete.
                setDoneTrading(true);
                super.planAndDoActionForPLAY1();
            }
            return;
        }
        switch (action.kind) {
        case "END_TURN":
            endPlannerTurn();
            break;
        case "BUILD_ROAD":
            expectPLACING_ROAD = true;
            requestBuild(new SOCRoad(ourPlayerData, action.target, null));
            break;
        case "BUILD_SETTLEMENT":
            expectPLACING_SETTLEMENT = true;
            requestBuild(new SOCSettlement(ourPlayerData, action.target, null));
            break;
        case "BUILD_CITY":
            expectPLACING_CITY = true;
            requestBuild(new SOCCity(ourPlayerData, action.target, null));
            break;
        case "BUY_DEVELOPMENT_CARD":
            waitingForDevCard = true;
            client.buyDevCard(game);
            break;
        case "MARITIME_TRADE":
            waitingForTradeMsg = true;
            client.bankTrade(game, action.give, action.receive);
            break;
        case "PLAY_KNIGHT_CARD":
            expectPLACING_ROBBER = true;
            playCard(SOCDevCardConstants.KNIGHT);
            break;
        case "PLAY_ROAD_BUILDING":
            playRoadBuilding();
            break;
        case "PLAY_YEAR_OF_PLENTY":
            SOCResourceSet picks = decisionMaker.getResourceChoices();
            picks.clear();
            picks.add(1, action.resource);
            if (action.second != null)
                picks.add(1, action.second);
            expectWAITING_FOR_DISCOVERY = true;
            playCard(SOCDevCardConstants.DISC);
            break;
        case "PLAY_MONOPOLY":
            monopolyStrategy.setMonopolyChoice(action.resource);
            expectWAITING_FOR_MONOPOLY = true;
            playCard(SOCDevCardConstants.MONO);
            break;
        default:
            throw new IllegalStateException("Unexpected action " + action.kind);
        }
    }

    private void endPlannerTurn() {
        resetFieldsAtEndTurn();
        client.endTurn(game);
    }

    private void requestBuild(SOCPlayingPiece piece) {
        whatWeWantToBuild = piece;
        waitingForGameState = true;
        counter = 0;
        client.buildRequest(game, piece.getType());
    }

    private void playRoadBuilding() {
        plannerRoadBuilding = true;
        expectPLACING_FREE_ROAD1 = true;
        playCard(SOCDevCardConstants.ROADS);
    }

    private void playCard(int type) {
        waitingForGameState = true;
        counter = 0;
        client.playDevCard(game, type);
    }

    @Override
    protected void placeIfExpectPlacing() {
        int state = game.getGameState();
        if (plannerRoadBuilding && ourTurn && !waitingForOurTurn && !waitingForGameState
                && (state == SOCGame.PLACING_FREE_ROAD1 || state == SOCGame.PLACING_FREE_ROAD2)) {
            placeFreeRoad(state);
        } else {
            super.placeIfExpectPlacing();
        }
    }

    private void placeFreeRoad(int state) {
        List<Choice> menu = new ArrayList<>();
        addTargets(menu, "BUILD_ROAD", view().edges, ourPlayerData::isPotentialRoad);
        int remaining = state == SOCGame.PLACING_FREE_ROAD1 ? 2 : 1;
        Choice action = choose("PLAY_TURN", menu, 0, remaining, ourPlayerData.getResources(), false, null);
        expectPLACING_FREE_ROAD1 = false;
        expectPLACING_FREE_ROAD2 = false;
        // JSettlers resumes ROLL_OR_CARD after a pre-roll Road Building.
        expectPLAY1 = game.getCurrentDice() > 0;
        expectROLL_OR_CARD = !expectPLAY1;
        waitingForGameState = true;
        counter = 0;
        if (menu.isEmpty()) {
            plannerRoadBuilding = false;
            client.cancelBuildRequest(game, SOCPlayingPiece.ROAD);
        } else {
            int edge = (action == null ? menu.get(0) : action).target;
            whatWeWantToBuild = new SOCRoad(ourPlayerData, edge, null);
            client.putPiece(game, whatWeWantToBuild);
        }
    }

    @Override
    protected void moveRobber() {
        List<Choice> menu = new ArrayList<>();
        for (int hex : view().hexes) {
            if (!game.canMoveRobber(ourPlayerNumber, hex))
                continue;
            boolean victim = false;
            for (int pn = 0; pn < game.maxPlayers; pn++) {
                if (pn == ourPlayerNumber || game.isSeatVacant(pn))
                    continue;
                SOCPlayer player = game.getPlayer(pn);
                if (player.getResources().getTotal() > 0 && bordersHex(player, hex)) {
                    menu.add(new Choice("MOVE_ROBBER", hex, pn, null, null, null, null));
                    victim = true;
                }
            }
            if (!victim)
                menu.add(new Choice("MOVE_ROBBER", hex));
        }
        PracticeCoalition team = coalition();
        Choice action = team == null ? choose("MOVE_ROBBER", menu) : team.robberMove(game, menu);
        if (team != null && action != null)
            log(action.kind, null);
        robberPartner = action == null ? null : action.partner;
        if (action == null)
            super.moveRobber();
        else
            client.moveRobber(game, ourPlayerData, action.target);
    }

    @Override
    protected void handleMAKEOFFER(SOCMakeOffer message) {
        if (TabletopPractice.enabled(game)) {
            if (message instanceof TabletopMarketWake)
                handleTabletopMarket(((TabletopMarketWake) message).market);
            return;
        }
        // Keep JSettlers' current-offer checks and replies. The team has no
        // reason to wait for a human response before deciding.
        replyingAsCoalition = coalition() != null;
        try {
            super.handleMAKEOFFER(message);
        } finally {
            replyingAsCoalition = false;
        }
    }

    @Override
    public void pause(int milliseconds) {
        if (!replyingAsCoalition)
            super.pause(milliseconds);
    }

    private boolean bordersHex(SOCPlayer player, int hex) {
        for (SOCPlayingPiece piece : player.getPieces())
            if ((piece.getType() == SOCPlayingPiece.SETTLEMENT || piece.getType() == SOCPlayingPiece.CITY)
                    && view().board.getAdjacentHexesToNode(piece.getCoordinates()).contains(hex))
                return true;
        return false;
    }

    @Override
    protected void setStrategyFields() {
        super.setStrategyFields();
        robberStrategy = new RobberStrategy(game, ourPlayerData, this, rand) {
            @Override
            public int chooseRobberVictim(boolean[] eligible, boolean canChooseNone) {
                Integer partner = robberPartner;
                robberPartner = null;
                if (partner != null && eligible[partner])
                    return partner;
                return super.chooseRobberVictim(eligible, canChooseNone);
            }
        };
    }

    @Override
    protected void discard(int count) {
        SOCResourceSet hand = ourPlayerData.getResources().copy();
        SOCResourceSet discard = new SOCResourceSet();
        for (int remaining = count; remaining > 0; remaining--) {
            List<Choice> menu = new ArrayList<>();
            for (int resource : RESOURCES)
                if (hand.getAmount(resource) > 0)
                    menu.add(new Choice("DISCARD_RESOURCE", null, null, resource, null, null, null));
            Choice action = choose("DISCARD", menu, remaining, 0, hand, false, null);
            if (action == null) {
                super.discard(count);
                return;
            }
            hand.subtract(1, action.resource);
            discard.add(1, action.resource);
        }
        client.discard(game, discard);
    }

    @Override
    protected int considerOffer(SOCTradeOffer offer) {
        int from = offer.getFrom();
        if (!offer.getTo()[ourPlayerNumber] || from != game.getCurrentPlayerNumber()
                || from == ourPlayerNumber || game.getGameState() != SOCGame.PLAY1)
            return SOCRobotNegotiator.IGNORE_OFFER;
        if (game.isGameOptionSet("NT") || offer.getGiveSet().getTotal() == 0
                || offer.getGetSet().getTotal() == 0
                || !ourPlayerData.getResources().contains(offer.getGetSet()))
            return SOCRobotNegotiator.REJECT_OFFER;
        PracticeCoalition team = coalition();
        if (team != null) {
            boolean accept = team.accepts(offer, ourPlayerNumber);
            log(accept ? "ACCEPT_TRADE" : "REJECT_TRADE", offer);
            return accept ? SOCRobotNegotiator.ACCEPT_OFFER : SOCRobotNegotiator.REJECT_OFFER;
        }
        List<Choice> menu = Arrays.asList(new Choice("REJECT_TRADE"), new Choice("ACCEPT_TRADE"));
        Choice action = choose("TRADE_RESPONSE", menu, 0, 0, ourPlayerData.getResources(), false, offer);
        return action != null && action.kind.equals("ACCEPT_TRADE")
                ? SOCRobotNegotiator.ACCEPT_OFFER : SOCRobotNegotiator.REJECT_OFFER;
    }

    /** Wake the robot's own thread when a public market snapshot changes. */
    void tabletopUpdate(TabletopPractice.Offer market) {
        if (market == null)
            return;
        try {
            gameEventQ.put(new TabletopMarketWake(game, market));
        } catch (CutoffExceededException overloaded) {
            System.err.println("Tabletop Practice market update dropped for " + ourPlayerName);
        }
    }

    static final class TabletopMarketWake extends SOCMakeOffer {
        final TabletopPractice.Offer market;

        TabletopMarketWake(SOCGame game, TabletopPractice.Offer market) {
            super(game.getName(), market.standardOffer(game));
            this.market = market;
        }
    }

    private void handleTabletopMarket(TabletopPractice.Offer market) {
        if (ourPlayerData == null || market.generation <= tabletopClosedThrough
                || (tabletopOffer != null && market.generation < tabletopOffer.generation))
            return;
        tradeReplies.observeTabletop(market);
        if (!"open".equals(market.outcome)) {
            tabletopOffer = null;
            tabletopClosedThrough = market.generation;
            if (market.generation == tabletopPendingGeneration)
                finishTabletopWait();
            return;
        }
        tabletopOffer = market;
        if (tabletopPendingOffer != null && tabletopPendingGeneration == 0
                && market.matches(tabletopPendingOffer))
            tabletopPendingGeneration = market.generation;
        if (market.generation == tabletopSent)
            return;
        int next = market.nextSeller(game.maxPlayers);
        if (next == ourPlayerNumber) {
            tabletopSent = market.generation;
            int choice = considerOffer(market.standardOffer(game));
            TabletopPractice.respond(client, game, market, choice == SOCRobotNegotiator.ACCEPT_OFFER);
        } else if (market.owner == ourPlayerNumber && next == -1) {
            tabletopSent = market.generation;
            for (int offset = 1; offset < game.maxPlayers; offset++) {
                TabletopPractice.Reply reply = market.reply((market.owner + offset) % game.maxPlayers);
                // These legacy planners price original offers only, and take the first willing seller.
                if (reply != null && "willing".equals(reply.kind)
                        && ourPlayerData.getResources().contains(reply.give)) {
                    TabletopPractice.choose(client, game, market, reply);
                    return;
                }
            }
            TabletopPractice.cancel(client, game, market);
        }
    }

    private SOCTradeOffer outgoingTrade(int[] answer) {
        int target = answer[1];
        if (!dynamicTrading && (target < 0 || target >= game.maxPlayers))
            return null;
        int mask = dynamicTrading ? target : 1 << target;
        if (mask <= 0 || (mask >>> game.maxPlayers) != 0)
            return null;
        boolean[] recipients = new boolean[game.maxPlayers];
        for (int seat = 0; seat < recipients.length; seat++) {
            recipients[seat] = (mask & (1 << seat)) != 0;
            if (recipients[seat] && (seat == ourPlayerNumber || game.isSeatVacant(seat)))
                return null;
        }
        SOCResourceSet give = PlannerView.resourceSet(answer, 2);
        SOCResourceSet get = PlannerView.resourceSet(answer, 7);
        for (int resource : RESOURCES)
            if (give.getAmount(resource) < 0 || get.getAmount(resource) < 0
                    || (give.getAmount(resource) > 0 && get.getAmount(resource) > 0))
                return null;
        if (give.getTotal() == 0 || get.getTotal() == 0 || !ourPlayerData.getResources().contains(give))
            return null;
        if (dynamicTrading && (give.getTotal() > 2 || get.getTotal() > 2))
            return null;
        return new SOCTradeOffer(game.getName(), ourPlayerNumber, recipients, give, get);
    }

    @Override
    protected void handleREJECTOFFER(SOCRejectOffer message) {
        if (TabletopPractice.enabled(game)
                && message.getReasonCode() == SOCRejectOffer.REASON_CANNOT_MAKE_OFFER
                && message.getPlayerNumber() == ourPlayerNumber) {
            if (tabletopPendingOffer != null && tabletopPendingGeneration == 0) {
                tradeReplies.expire();
                finishTabletopWait();
            }
            return;
        }
        super.handleREJECTOFFER(message);
    }

    @Override
    protected void handleTradeResponse(int seat, boolean accepted) {
        // The stock acceptance updates resource holdings before the referee's typed close.
        if (!TabletopPractice.enabled(game))
            super.handleTradeResponse(seat, accepted);
    }

    @Override
    protected void tradeStopWaitingClearOffer() {
        if (TabletopPractice.enabled(game))
            return;  // Only an exact referee close, rejected submission, or turn change releases the wait.
        tradeReplies.expire();
        super.tradeStopWaitingClearOffer();
    }

    private void finishTabletopWait() {
        tabletopPendingOffer = null;
        tabletopPendingGeneration = 0;
        waitingForTradeResponse = false;
        counter = 0;
        ourPlayerData.setCurrentOffer(null);
    }

    private void sendOffer(SOCTradeOffer offer, boolean trackMarketReply) {
        if (offeredTurn != game.getTurnCount())
            offersThisTurn = 0;
        offeredTurn = game.getTurnCount();
        offersThisTurn++;
        if (TabletopPractice.enabled(game))
            tabletopPendingOffer = new SOCTradeOffer(offer);
        ourPlayerData.setCurrentOffer(offer);
        Arrays.fill(offerRejections, false);
        waitingForTradeResponse = true;
        tradeResponseTimeoutSec = TRADE_RESPONSE_TIMEOUT_SEC_BOTS_ONLY;
        for (int pn = 0; pn < game.maxPlayers; pn++)
            if (offer.getTo()[pn] && !game.getPlayer(pn).isRobot())
                tradeResponseTimeoutSec = TRADE_RESPONSE_TIMEOUT_SEC_HUMANS;
        counter = 0;
        if (trackMarketReply)
            tradeReplies.submit(offer, sequence, offeredTurn);
        client.offerTrade(game, offer);
    }
}
