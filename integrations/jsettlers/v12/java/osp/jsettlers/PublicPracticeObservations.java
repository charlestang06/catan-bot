// SPDX-License-Identifier: GPL-3.0-or-later
// Colonist RL desktop Practice changes, December 2026.
package osp.jsettlers;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import soc.game.SOCGame;

/** Present to all seats the event details used by the native worker's fair observer. */
final class PublicPracticeObservations {
    static final boolean ENABLED = Boolean.getBoolean("osp.publicPracticeObservations");
    static final String RULE_NOTICE =
        "Practice table rule: every seat can see counteroffer terms and completed discard resources.";

    private static final List<String> RESOURCES = List.of("lumber", "brick", "wool", "grain", "ore");

    static void announce(
        SOCGame game, OSPGame osp, int seat, List<Object> action, Map<String, Object> before
    ) {
        if (!ENABLED)
            return;
        final Object kind = action.get(0);
        if (!"discard".equals(kind) && !"counter".equals(kind))
            return;
        final String actor = game.getPlayer(osp.playerOf(seat)).getName();
        final String owner = "counter".equals(kind)
            ? game.getPlayer(osp.playerOf(Json.integer(before.get("on_turn")))).getName()
            : null;
        final String text = description(actor, owner, action);
        OSPServer.broadcastPracticeObservation(game.getName(), text);
    }

    static String description(String actor, String owner, List<Object> action) {
        switch ((String) action.get(0)) {
        case "discard":
            return "Public discard: " + actor + " discarded " + basket((Map<?, ?>) action.get(1)) + ".";
        case "counter":
            // In Open Seat, both baskets are written from the original buyer's perspective.
            final Map<?, ?> terms = (Map<?, ?>) action.get(1);
            return "Public counteroffer: " + actor + " offers " + basket((Map<?, ?>) terms.get("get"))
                + " to " + owner + " for " + basket((Map<?, ?>) terms.get("give")) + ".";
        default:
            return null;
        }
    }

    private static String basket(Map<?, ?> cards) {
        final List<String> parts = new ArrayList<>();
        for (final String resource : RESOURCES) {
            Object count = cards.get(resource);
            if (count != null && Json.integer(count) > 0)
                parts.add(count + " " + resource);
        }
        return String.join(", ", parts);
    }
}
