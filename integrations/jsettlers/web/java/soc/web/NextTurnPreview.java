// SPDX-License-Identifier: GPL-3.0-only
package soc.web;

import java.util.Map;
import soc.game.SOCGame;
import soc.game.SOCPlayer;

/** Optional model extension for the authenticated human Practice seat. */
public interface NextTurnPreview {
    Map<String, Object> view(SOCGame game, SOCPlayer player, String phase);

    void close();

    static NextTurnPreview create() {
        try {
            return Class.forName(System.getProperty("jsettlers.web.nextTurnPreview"))
                    .asSubclass(NextTurnPreview.class).getConstructor().newInstance();
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException("Could not load the Practice preview", e);
        }
    }
}
