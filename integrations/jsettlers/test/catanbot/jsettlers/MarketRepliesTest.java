// SPDX-License-Identifier: GPL-3.0-only
package catanbot.jsettlers;

import java.util.Arrays;
import soc.game.SOCResourceConstants;
import soc.game.SOCResourceSet;
import soc.game.SOCTradeOffer;
import soc.message.SOCAcceptOffer;
import soc.message.SOCClearOffer;
import soc.message.SOCMakeOffer;
import soc.message.SOCRejectOffer;
import soc.message.SOCTurn;

public final class MarketRepliesTest {
    public static void main(String[] args) {
        String game = "market";
        SOCResourceSet wood = new SOCResourceSet();
        wood.add(1, SOCResourceConstants.WOOD);
        SOCResourceSet ore = new SOCResourceSet();
        ore.add(1, SOCResourceConstants.ORE);
        SOCTradeOffer multi = new SOCTradeOffer(game, 3, new boolean[] {true, true, false, false}, wood, ore);
        SOCTradeOffer single = new SOCTradeOffer(game, 3, new boolean[] {true, false, false, false}, wood, ore);
        MarketReplies replies = new MarketReplies(false);
        replies.submit(multi, 31, 15);
        replies.observe(new SOCRejectOffer(game, 0));                 // before server echo
        replies.observe(new SOCMakeOffer(game, multi));
        replies.observe(new SOCRejectOffer(game, 2));                 // uninvited
        replies.observe(new SOCRejectOffer(game, 0, SOCRejectOffer.REASON_CANNOT_MAKE_TRADE));
        replies.observe(new SOCAcceptOffer(game, 1, 3, ore, wood));   // wrong price
        replies.observe(new SOCRejectOffer(game, 0));
        replies.observe(new SOCRejectOffer(game, 0));                 // duplicated reject
        replies.observe(new SOCClearOffer(game, 1));                 // another player's quote
        replies.observe(new SOCAcceptOffer(game, 1, 3, wood, ore));
        replies.observe(new SOCAcceptOffer(game, 0, 3, wood, ore));   // already filled
        if (!Arrays.deepEquals(replies.take(), new Object[] {
                new int[] {31, 15, 0, 0}, new int[] {31, 15, 1, 1}}))
            throw new AssertionError("expected one explicit refusal followed by one settlement");
        for (int i = 0; i < 4; i++) {
            replies.submit(multi, 32 + i, 15);
            replies.observe(new SOCMakeOffer(game, multi));
            switch (i) {
            case 0: replies.observe(new SOCClearOffer(game, -1)); break;
            case 1: replies.observe(new SOCTurn(game, 0, 0)); break;
            case 2: replies.observe(new SOCMakeOffer(game, single)); break;
            default: replies.expire();
            }
            replies.observe(new SOCRejectOffer(game, 1));
            if (replies.take().length != 0)
                throw new AssertionError("stale outcome recorded after expiry");
        }
        MarketReplies directed = new MarketReplies(true);
        directed.submit(single, 40, 16);
        directed.observe(new SOCMakeOffer(game, single));
        directed.observe(new SOCRejectOffer(game, 1)); // different addressee
        directed.observe(new SOCRejectOffer(game, 0));
        directed.observe(new SOCAcceptOffer(game, 0, 3, wood, ore)); // already declined
        if (!Arrays.equals(directed.take(), new Object[] {40, 16, 0, false}) || directed.take() != null)
            throw new AssertionError("one directed refusal must resolve the quote once");
        directed.submit(single, 41, 17);
        directed.observe(new SOCMakeOffer(game, single));
        directed.observe(new SOCRejectOffer(game, 0, SOCRejectOffer.REASON_CANNOT_MAKE_TRADE));
        directed.observe(new SOCRejectOffer(game, 0));
        if (directed.take() != null)
            throw new AssertionError("a server-denied quote cannot receive a later reply");
        directed.submit(single, 42, 18);
        directed.observe(new SOCAcceptOffer(game, 0, 3, wood, ore)); // missing server echo
        directed.observe(new SOCMakeOffer(game, single));
        directed.observe(new SOCAcceptOffer(game, 0, 3, ore, wood)); // terms do not match
        if (directed.take() != null)
            throw new AssertionError("a directed acceptance must match the echoed terms");
        directed.observe(new SOCAcceptOffer(game, 0, 3, wood, ore));
        if (!Arrays.equals(directed.take(), new Object[] {42, 18, 0, true}) || directed.take() != null)
            throw new AssertionError("one directed acceptance must resolve the quote once");
    }
}
