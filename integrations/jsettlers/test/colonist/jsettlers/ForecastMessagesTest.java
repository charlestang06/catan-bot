// SPDX-License-Identifier: GPL-3.0-only
package colonist.jsettlers;

import java.util.Arrays;
import soc.game.SOCResourceConstants;
import soc.game.SOCResourceSet;
import soc.game.SOCTradeOffer;
import soc.message.*;
import soc.util.CappedQueue;

public final class ForecastMessagesTest {
    public static void main(String[] args) throws Exception {
        String game = "classic";
        SOCResourceSet wood = new SOCResourceSet(), ore = new SOCResourceSet(), empty = new SOCResourceSet();
        wood.add(1, SOCResourceConstants.WOOD);
        ore.add(1, SOCResourceConstants.ORE);
        CappedQueue<SOCMessage> inbound = new CappedQueue<>();
        ForecastMessages tap = new ForecastMessages(inbound);
        SOCTradeOffer offered = new SOCTradeOffer(game, 2, new boolean[]{true, true, false, false}, wood, ore);
        inbound.put(new SOCMakeOffer(game, offered));
        inbound.put(new SOCRejectOffer(game, 0));
        inbound.put(new SOCClearOffer(game, 2));
        if ((int) tap.take(empty)[1] != 0) throw new AssertionError("lookahead");
        tap.get(); tap.get(); tap.get();
        Object[] packet = tap.take(empty);
        Object[] rows = (Object[]) packet[3];
        if ((int) packet[0] != 0 || (int) packet[1] != 2 || rows.length != 2)
            throw new AssertionError("unanswered invite became a rejection");
        Object[] refused = (Object[]) rows[1];
        if (!"reply".equals(refused[0]) || (int) refused[1] != 0 || (boolean) refused[4])
            throw new AssertionError("incorrect reply");
        SOCResourceSet hidden = new SOCResourceSet();
        hidden.add(3, SOCResourceConstants.UNKNOWN);
        tap.record(new SOCDiscard(game, 3, hidden));
        tap.record(new SOCRobberyResult(game, 1, 2, SOCResourceConstants.UNKNOWN, true, 1, 0, 0));
        tap.record(new SOCRobberyResult(game, 0, 1, SOCResourceConstants.ORE, true, 1, 0, 0));
        tap.record(new SOCAcceptOffer(game, 0, 2, wood, ore));
        packet = tap.take(wood);
        Object[] expected = {new Object[]{"discard", 3, 3},
            new Object[]{"steal", 2, 1, -1}, new Object[]{"steal", 1, 0, 4},
            new Object[]{"reply", 0, new int[]{1,0,0,0,0}, new int[]{0,0,0,0,1}, true},
            new Object[]{"delta", 2, new int[]{-1,0,0,0,1}},
            new Object[]{"delta", 0, new int[]{1,0,0,0,-1}}};
        if ((int) packet[0] != 2 || (int) packet[1] != 8
                || !Arrays.deepEquals((Object[]) packet[3], expected))
            throw new AssertionError(Arrays.deepToString(packet));
    }
}
