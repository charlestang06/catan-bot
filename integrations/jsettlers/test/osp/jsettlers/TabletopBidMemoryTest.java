package osp.jsettlers;

import java.util.List;
import java.util.Map;

public final class TabletopBidMemoryTest
{
    private static void check(boolean expected, boolean observed, String scenario)
    {
        if (expected != observed)
            throw new AssertionError(scenario);
    }

    private static Map<String, Object> position(long own, long rival)
    {
        return Json.object("prompt", "main", "on_turn", 0L, "current", 0L, "offer", null, "players",
            Json.array(Json.object("seat", 0L, "hand", Json.object("ore", own), "hand_size", 19L),
                Json.object("seat", 1L, "hand", Json.object("ore", rival), "hand_size", 19L)));
    }

    private static List<Object> bid(int amount, long a, long b)
    {
        return Json.array("offer", Json.object("give", Json.object("ore", (long) amount),
            "get", Json.object("grain", 1L), "to", Json.array(a, b)));
    }

    public static void main(String[] args)
    {
        TabletopBidMemory memory = new TabletopBidMemory();
        for (int price = 1; price <= 14; price++)
            check(true, memory.firstAt(3, 0, position(19L, 10L), bid(price, 1L, 3L)),
                "legal different price after any number of posts");
        check(false, memory.firstAt(3, 0, position(19L, 10L), bid(3, 3L, 1L)),
            "audience ordering does not create another bid");
        check(false, memory.firstAt(3, 0, position(19L, 7L), bid(3, 1L, 3L)),
            "private rival resource types do not re-enable bidding");
        check(true, memory.firstAt(3, 0, position(17L, 7L), bid(3, 1L, 3L)),
            "focal material state changed");
        check(true, memory.firstAt(4, 0, position(17L, 7L), bid(3, 1L, 3L)),
            "new turn restores bidding eligibility");
        check(true, memory.firstAt(4, 0, position(17L, 7L), Json.array("end_turn")),
            "ordinary actions stay available");
    }
}
