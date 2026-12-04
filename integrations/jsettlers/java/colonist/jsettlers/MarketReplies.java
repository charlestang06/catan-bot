// SPDX-License-Identifier: GPL-3.0-only
package colonist.jsettlers;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import soc.game.SOCTradeOffer;
import soc.message.SOCAcceptOffer;
import soc.message.SOCClearOffer;
import soc.message.SOCMakeOffer;
import soc.message.SOCMessage;
import soc.message.SOCRejectOffer;
import soc.message.SOCTurn;

/** Records explicit replies to our active player's offer across the client and brain threads. */
final class MarketReplies {
    private final List<int[]> receipts = new ArrayList<>();
    private SOCTradeOffer offer;
    private int sequence, turn;
    private boolean echoed;
    private boolean[] declined;

    synchronized void submit(SOCTradeOffer sent, int quoteSequence, int quoteTurn) {
        offer = new SOCTradeOffer(sent);
        sequence = quoteSequence;
        turn = quoteTurn;
        echoed = false;
        declined = new boolean[sent.getTo().length];
    }

    synchronized void expire() {
        offer = null;
    }

    synchronized Object[] take() {
        Object[] rows = receipts.toArray();
        receipts.clear();
        return rows;
    }

    synchronized void observe(SOCMessage message) {
        if (offer == null)
            return;
        int owner = offer.getFrom();
        if (message instanceof SOCTurn) {
            expire();
        } else if (message instanceof SOCClearOffer) {
            int seat = ((SOCClearOffer) message).getPlayerNumber();
            if (seat == owner || seat == -1)
                expire();
        } else if (message instanceof SOCMakeOffer) {
            SOCTradeOffer seen = ((SOCMakeOffer) message).getOffer();
            if (seen.getFrom() == owner) {
                if (Arrays.equals(offer.getTo(), seen.getTo())
                        && offer.getGiveSet().equals(seen.getGiveSet())
                        && offer.getGetSet().equals(seen.getGetSet()))
                    echoed = true;
                else
                    expire();
            }
        } else if (echoed && message instanceof SOCRejectOffer) {
            SOCRejectOffer reply = (SOCRejectOffer) message;
            int seat = reply.getPlayerNumber();
            if (reply.getReasonCode() == 0 && invited(seat) && !declined[seat]) {
                receipts.add(new int[] {sequence, turn, seat, 0});
                declined[seat] = true;
            }
        } else if (echoed && message instanceof SOCAcceptOffer) {
            SOCAcceptOffer reply = (SOCAcceptOffer) message;
            int seat = reply.getAcceptingNumber();
            if (reply.getOfferingNumber() == owner && invited(seat)
                    && offer.getGiveSet().equals(reply.getResToAcceptingPlayer())
                    && offer.getGetSet().equals(reply.getResToOfferingPlayer())) {
                receipts.add(new int[] {sequence, turn, seat, 1});
                expire();
            }
        }
    }

    private boolean invited(int seat) {
        return seat >= 0 && seat < declined.length && offer.getTo()[seat];
    }
}
