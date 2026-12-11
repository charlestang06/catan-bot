// SPDX-License-Identifier: GPL-3.0-only
package osp.jsettlers;

import static osp.jsettlers.Json.object;

import java.util.List;
import java.util.Map;

public final class NativeNextTurnPreviewTest {
    public static void main(String[] args) {
        Map<String, Object> ownHand = object("brick", 1L, "ore", 0L, "wool", 0L, "grain", 0L, "lumber", 0L);
        Map<String, Object> ownCards = object("knight", 0L, "road_building", 0L, "year_of_plenty", 0L,
                "monopoly", 0L, "victory_point", 0L);
        Map<String, Object> bank = object("brick", 18L, "ore", 18L, "wool", 19L, "grain", 19L,
                "lumber", 18L, "development", 23L);
        Map<String, Object> own = player(1L, 0L, ownHand, ownCards);
        Map<String, Object> rival = player(2L, 1L, null, null);
        Map<String, Object> third = player(0L, 0L, null, null);
        Map<String, Object> fourth = player(0L, 0L, null, null);
        Map<String, Object> state = object("bank", bank, "players", List.of(own, rival, third, fourth));

        bank.put("lumber", 19L);
        if (NativeNextTurnPreview.sampleHiddenCards(state, 0) || rival.get("hand") != null)
            throw new AssertionError("An incomplete bank update must not produce a search position");

        bank.put("lumber", 18L);
        if (!NativeNextTurnPreview.sampleHiddenCards(state, 0))
            throw new AssertionError("The public card counts are consistent");
        if (own.get("hand") != ownHand || own.get("development") != ownCards)
            throw new AssertionError("The player's own cards must be preserved");
        Map<String, Object> expected = object("brick", 0L, "ore", 1L, "wool", 0L, "grain", 0L, "lumber", 1L);
        if (!expected.equals(rival.get("hand")))
            throw new AssertionError("The rival hand must match the bank, seat counts, and own hand");
        Map<?, ?> development = (Map<?, ?>) rival.get("development");
        if (development.values().stream().mapToInt(Json::integer).sum() != 1)
            throw new AssertionError("The sample must preserve the public development card count");
    }

    private static Map<String, Object> player(long resources, long development, Object hand, Object cards) {
        return object("hand_size", resources, "development_size", development, "hand", hand, "development", cards,
                "public_vp", 2L, "played", object("knight", 0L));
    }
}
