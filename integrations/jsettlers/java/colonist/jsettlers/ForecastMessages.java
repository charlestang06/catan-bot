// SPDX-License-Identifier: GPL-3.0-only
package colonist.jsettlers;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import soc.game.ResourceSet;
import soc.game.SOCResourceConstants;
import soc.game.SOCTradeOffer;
import soc.message.*;
import soc.util.CappedQueue;
import soc.util.CutoffExceededException;

/** Decode only messages delivered to this seated robot, in its brain's processing order. */
final class ForecastMessages extends CappedQueue<SOCMessage> {
    private final CappedQueue<SOCMessage> source;
    private final List<Object[]> events = new ArrayList<>();
    private final Map<Integer, SOCTradeOffer> offers = new HashMap<>();
    private final Map<Integer, boolean[]> answered = new HashMap<>();
    private int sequence;

    ForecastMessages(CappedQueue<SOCMessage> source) { this.source = source; }

    @Override public SOCMessage get() {
        SOCMessage msg = source.get();
        if (!(msg instanceof PlannerBrain.TabletopMarketWake))
            record(msg);
        return msg;
    }
    @Override public void put(SOCMessage msg) throws CutoffExceededException { source.put(msg); }
    @Override public boolean empty() { return source.empty(); }

    private void add(Object... row) {
        events.add(row);
        ++sequence;
    }

    Object[] take(ResourceSet own) {
        Object[] packet = new Object[]{sequence - events.size(), sequence, cards(own), events.toArray()};
        events.clear();
        return packet;
    }

    private static int[] cards(ResourceSet resources) {
        int[] out = new int[5];
        for (int i = 0; i < 5; i++)
            out[i] = resources.getAmount(PlannerView.RESOURCES[i]);
        return out;
    }

    private static int index(int resource) {
        for (int i = 0; i < 5; i++) if (PlannerView.RESOURCES[i] == resource) return i;
        return -1;
    }

    private void delta(int seat, ResourceSet lost, ResourceSet gained) {
        int[] d = new int[5];
        for (int i = 0; i < 5; i++) {
            int r = PlannerView.RESOURCES[i];
            d[i] = (gained == null ? 0 : gained.getAmount(r)) - (lost == null ? 0 : lost.getAmount(r));
        }
        add("delta", seat, d);
    }

    private void element(int seat, int action, int resource, int amount) {
        int i = index(resource);
        if (amount == 0 || action == SOCPlayerElement.SET) return; // verified against visible bounds
        if (resource == SOCResourceConstants.UNKNOWN) {
            add("resync");
        } else if (i >= 0 && (action == SOCPlayerElement.GAIN || action == SOCPlayerElement.LOSE)) {
            int[] d = new int[5];
            d[i] = action == SOCPlayerElement.GAIN ? amount : -amount;
            add("delta", seat, d);
        }
    }

    void record(SOCMessage msg) {
        if (msg instanceof SOCPlayerElement) {
            SOCPlayerElement m = (SOCPlayerElement) msg;
            element(m.getPlayerNumber(), m.getAction(), m.getElementType(), m.getAmount());
        } else if (msg instanceof SOCPlayerElements) {
            SOCPlayerElements m = (SOCPlayerElements) msg;
            int[] types = m.getElementTypes(), amounts = m.getAmounts();
            for (int i = 0; i < types.length; i++)
                element(m.getPlayerNumber(), m.getAction(), types[i], amounts[i]);
        } else if (msg instanceof SOCDiceResultResources) {
            SOCDiceResultResources m = (SOCDiceResultResources) msg;
            for (int i = 0; i < m.playerNum.size(); i++) delta(m.playerNum.get(i), null, m.playerRsrc.get(i));
        } else if (msg instanceof SOCPickResources) {
            SOCPickResources m = (SOCPickResources) msg;
            delta(m.getPlayerNumber(), null, m.getResources());
        } else if (msg instanceof SOCDiscard) {
            SOCDiscard m = (SOCDiscard) msg;
            ResourceSet r = m.getResources();
            int hidden = r.getAmount(SOCResourceConstants.UNKNOWN);
            if (r.getTotal() > hidden) delta(m.getPlayerNumber(), r, null);
            if (hidden > 0) add("discard", m.getPlayerNumber(), hidden);
        } else if (msg instanceof SOCRobberyResult) {
            SOCRobberyResult m = (SOCRobberyResult) msg;
            if (m.isGainLose && m.peType == null && m.resSet == null && m.amount == 1
                    && (index(m.resType) >= 0 || m.resType == SOCResourceConstants.UNKNOWN))
                add("steal", m.victimPN, m.perpPN, index(m.resType));
            else add("resync");
        } else if (msg instanceof SOCBankTrade) {
            SOCBankTrade m = (SOCBankTrade) msg;
            delta(m.getPlayerNumber(), m.getGiveSet(), m.getGetSet());
        } else if (msg instanceof SOCMakeOffer) {
            SOCTradeOffer o = ((SOCMakeOffer) msg).getOffer();
            offers.put(o.getFrom(), new SOCTradeOffer(o));
            answered.put(o.getFrom(), new boolean[o.getTo().length]);
            add("offer", o.getFrom(), cards(o.getGiveSet()), cards(o.getGetSet()));
        } else if (msg instanceof SOCRejectOffer) {
            SOCRejectOffer m = (SOCRejectOffer) msg;
            if (m.getReasonCode() != 0) return;
            int seat = m.getPlayerNumber();
            SOCTradeOffer active = null;
            int eligible = 0;
            for (SOCTradeOffer o : offers.values()) {
                if (seat >= 0 && seat < o.getTo().length && o.getTo()[seat]) {
                    active = o;
                    eligible++;
                }
            }
            // A native rejection names the responder, without identifying a proposer.
            if (eligible == 1 && !answered.get(active.getFrom())[seat]) {
                answered.get(active.getFrom())[seat] = true;
                add("reply", seat, cards(active.getGiveSet()), cards(active.getGetSet()), false);
            }
        } else if (msg instanceof SOCAcceptOffer) {
            SOCAcceptOffer m = (SOCAcceptOffer) msg;
            ResourceSet give = m.getResToAcceptingPlayer(), get = m.getResToOfferingPlayer();
            if (give != null && get != null) {
                add("reply", m.getAcceptingNumber(), cards(give), cards(get), true);
                delta(m.getOfferingNumber(), give, get);
                delta(m.getAcceptingNumber(), get, give);
            } else add("resync");
            offers.clear();
            answered.clear();
        } else if (msg instanceof SOCClearOffer) {
            int seat = ((SOCClearOffer) msg).getPlayerNumber();
            if (seat == -1) { offers.clear(); answered.clear(); }
            else { offers.remove(seat); answered.remove(seat); }
        } else if (msg instanceof SOCTurn) {
            offers.clear();
            answered.clear();
        }
    }
}
