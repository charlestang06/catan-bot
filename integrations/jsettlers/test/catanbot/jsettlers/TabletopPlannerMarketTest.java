// SPDX-License-Identifier: GPL-3.0-only
package catanbot.jsettlers;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Collections;
import soc.baseclient.SOCDisplaylessPlayerClient;
import soc.baseclient.ServerConnectInfo;
import soc.game.SOCGame;
import soc.game.SOCResourceConstants;
import soc.game.SOCResourceSet;
import soc.game.SOCTradeOffer;
import soc.message.SOCAcceptOffer;
import soc.message.SOCMakeOffer;
import soc.message.SOCMessage;
import soc.message.SOCRejectOffer;
import soc.message.SOCTabletopTrade;
import soc.robot.SOCRobotBrain;
import soc.util.CappedQueue;
import soc.util.SOCRobotParameters;

/** Drive the production brain and public event queue without a worker or a live game. */
public final class TabletopPlannerMarketTest {
    private static final String ROOM = "planner market";

    private static SOCResourceSet cards(int resource) {
        SOCResourceSet out = new SOCResourceSet();
        out.add(1, resource);
        return out;
    }

    private static void check(boolean ok, String message) {
        if (!ok)
            throw new AssertionError(message);
    }

    public static void main(String[] args) throws Exception {
        System.setProperty("jsettlers.tabletopPractice", "true");
        SOCGame game = new SOCGame(ROOM);
        game.isPractice = true;
        game.addPlayer("buyer", 0);
        game.addPlayer("seller", 1);
        game.setCurrentPlayerNumber(0);
        game.setGameState(SOCGame.PLAY1);
        SOCResourceSet ore = cards(SOCResourceConstants.ORE);
        SOCResourceSet wood = cards(SOCResourceConstants.WOOD);
        game.getPlayer(0).getResources().add(ore);
        game.getPlayer(0).getResources().add(ore);
        game.getPlayer(1).getResources().add(wood);
        SOCTradeOffer terms = new SOCTradeOffer(ROOM, 0, new boolean[] {false, true, false, false}, ore, wood);
        CappedQueue<SOCMessage> queue = new CappedQueue<>();
        PlannerClient client = new PlannerClient(new ServerConnectInfo("offline", ""), "buyer", "");
        PlannerBrain brain = new PlannerBrain(client,
            new SOCRobotParameters(0, 0, 0, 0, 0, 0, 0, 0, 1), game, queue);
        brain.setOurPlayerData();
        Field waiting = SOCRobotBrain.class.getDeclaredField("waitingForTradeResponse");
        waiting.setAccessible(true);
        Method submit = PlannerBrain.class.getDeclaredMethod("sendOffer", SOCTradeOffer.class, boolean.class);
        submit.setAccessible(true);
        SOCTabletopTrade.Reply pending = new SOCTabletopTrade.Reply(1, "pending", 0,
            SOCResourceSet.EMPTY_SET, SOCResourceSet.EMPTY_SET);
        SOCTabletopTrade.Reply willing = new SOCTabletopTrade.Reply(1, "willing", 101, ore, wood);
        SOCTabletopTrade.Reply decline = new SOCTabletopTrade.Reply(1, "declined", 0,
            SOCResourceSet.EMPTY_SET, SOCResourceSet.EMPTY_SET);
        TabletopPractice.Offer firstOpen = frame(100, "open", 0, pending, ore, wood);
        TabletopPractice.Offer firstPaid = frame(100, "settled", 101, willing, ore, wood);
        TabletopPractice.Offer nextOpen = frame(102, "open", 0, pending, ore, wood);
        TabletopPractice.Offer nextClosed = frame(102, "no_partner", 0, decline, ore, wood);

        submit.invoke(brain, terms, true);
        queue.put(new SOCMakeOffer(ROOM, terms));
        brain.tabletopUpdate(firstOpen);
        // Listeners can enqueue past an ordinary cash message while the brain is behind.
        queue.put(new SOCAcceptOffer(ROOM, 1, 0, ore, wood));
        brain.tabletopUpdate(firstPaid);
        brain.handleMAKEOFFER((SOCMakeOffer) queue.get());  // Ordinary MAKEOFFER is no typed close.
        brain.handleMAKEOFFER((SOCMakeOffer) queue.get());  // Bind the exact first generation.
        SOCAcceptOffer payment = (SOCAcceptOffer) queue.get();
        SOCDisplaylessPlayerClient.handleACCEPTOFFER(payment, game);
        brain.handleTradeResponse(payment.getAcceptingNumber(), true);
        check(waiting.getBoolean(brain), "the stock cash echo released the first wait before its typed close");
        check(game.getPlayer(0).getResources().contains(wood), "the ordinary resource cash update was lost");
        brain.handleMAKEOFFER((SOCMakeOffer) queue.get());
        check(!waiting.getBoolean(brain), "the matched paid close did not release the first wait");

        submit.invoke(brain, terms, true);  // Even an identical second quote is a distinct flight.
        brain.tabletopUpdate(firstPaid);
        brain.handleMAKEOFFER((SOCMakeOffer) queue.get());
        check(waiting.getBoolean(brain) && game.getPlayer(0).getCurrentOffer() == terms,
            "a delayed old close touched the newer unacknowledged submission");
        brain.tabletopUpdate(nextOpen);
        brain.handleMAKEOFFER((SOCMakeOffer) queue.get());
        brain.tabletopUpdate(firstPaid);
        brain.handleMAKEOFFER((SOCMakeOffer) queue.get());
        brain.tradeStopWaitingClearOffer();
        brain.handleREJECTOFFER(new SOCRejectOffer(ROOM, 0, SOCRejectOffer.REASON_CANNOT_MAKE_OFFER));
        check(waiting.getBoolean(brain), "a stale close, timer or old rejection released an open generation");
        brain.tabletopUpdate(nextClosed);
        brain.handleMAKEOFFER((SOCMakeOffer) queue.get());
        check(!waiting.getBoolean(brain) && game.getPlayer(0).getCurrentOffer() == null,
            "the matched no-partner close did not wake the bot");

        submit.invoke(brain, terms, true);
        brain.tradeStopWaitingClearOffer();
        check(waiting.getBoolean(brain), "a timer discarded a submission before the referee answered");
        brain.handleREJECTOFFER(new SOCRejectOffer(ROOM, 0, SOCRejectOffer.REASON_CANNOT_MAKE_OFFER));
        check(!waiting.getBoolean(brain) && game.getPlayer(0).getCurrentOffer() == null,
            "a definite submission rejection did not release the wait");
        System.out.println("Legacy planner matched paid, declined, stale and refused tabletop generations");
    }

    private static TabletopPractice.Offer frame(long generation, String outcome, long choice,
            SOCTabletopTrade.Reply reply, SOCResourceSet give, SOCResourceSet get) {
        SOCTabletopTrade message = SOCTabletopTrade.state(ROOM, generation, 0, 2, outcome.equals("open") ? 1 : -1,
            outcome, choice, give, get, Collections.singletonList(reply));
        return TabletopPractice.offer(SOCMessage.toMsg(message.toCmd()));
    }
}
