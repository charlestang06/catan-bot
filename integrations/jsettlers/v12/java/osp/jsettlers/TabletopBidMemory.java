package osp.jsettlers;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Reject an identical bid while the same player-visible position still stands. */
final class TabletopBidMemory
{
    private int turn = -1;
    private String position;
    private final Set<String> bids = new HashSet<>();

    @SuppressWarnings("unchecked")
    boolean firstAt(int turnNumber, int seat, Map<String, Object> state, List<Object> move)
    {
        if (! "offer".equals(move.get(0)))
            return true;
        Map<String, Object> view = OSPGame.hide(state, seat);
        view.remove("offer");
        String material = Json.write(view, true);
        if (turnNumber != turn || ! material.equals(position))
        {
            bids.clear();
            position = material;
            turn = turnNumber;
        }
        Map<String, Object> bid = (Map<String, Object>) move.get(1);
        List<Integer> audience = new ArrayList<>();
        for (Object player : (List<?>) bid.get("to"))
            audience.add(Json.integer(player));
        audience.sort(null);
        return bids.add(Json.write(Json.object("give", bid.get("give"), "get", bid.get("get"), "to", audience), true));
    }
}
