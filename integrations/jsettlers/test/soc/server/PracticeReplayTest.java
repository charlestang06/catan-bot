// SPDX-License-Identifier: GPL-3.0-only
package soc.server;

import colonist.jsettlers.PracticeReplayServer;
import java.nio.file.Paths;
import java.util.Properties;
import soc.game.SOCDevCardConstants;
import soc.game.SOCGame;
import soc.game.SOCResourceConstants;
import soc.game.SOCResourceSet;
import soc.game.SOCTradeOffer;
import soc.message.SOCDevCardAction;
import soc.message.SOCMakeOffer;

/** Drive a legal human-robot exchange through the native game and trade broadcast. */
public final class PracticeReplayTest {
    public static void main(String[] args) {
        try {
            Properties props = new Properties();
            props.setProperty(SOCServer.PROP_JSETTLERS_STARTROBOTS, "0");
            PracticeReplayServer server = new PracticeReplayServer(
                    SOCServer.PRACTICE_STRINGPORT, props, Paths.get(args[0]));
            SOCGame game = server.createGameAndBroadcast(null, "practice replay test", null, false);
            String name = game.getName();
            for (int seat = 0; seat < 4; seat++) {
                game.addPlayer("seat" + seat, seat);
                game.getPlayer(seat).setRobotFlag(seat != 1, false);
            }
            SOCGameHandler handler = new SOCGameHandler(server);
            handler.startGame(game);
            game.setGameState(SOCGame.PLAY1);
            game.setCurrentPlayerNumber(1);

            SOCResourceSet give = new SOCResourceSet();
            SOCResourceSet get = new SOCResourceSet();
            give.add(1, SOCResourceConstants.ORE);
            get.add(1, SOCResourceConstants.WHEAT);
            game.getPlayer(1).getResources().add(give);
            game.getPlayer(2).getResources().add(get);
            SOCTradeOffer offer = new SOCTradeOffer(name, 1, new boolean[] {false, false, true, false}, give, get);
            game.getPlayer(1).setCurrentOffer(offer);
            server.messageToGame(name, true, new SOCMakeOffer(name, offer));
            if (!game.canMakeTrade(1, 2))
                throw new AssertionError("Expected a legal human-to-robot trade");
            game.makeTrade(1, 2);
            handler.reportTrade(game, 1, 2);
            server.recordGameEventTo(name, 1, new SOCDevCardAction(name, 1, SOCDevCardAction.DRAW,
                    SOCDevCardConstants.KNIGHT));
            System.exit(0);
        } catch (Throwable e) {
            e.printStackTrace();
            System.exit(1);
        }
    }
}
