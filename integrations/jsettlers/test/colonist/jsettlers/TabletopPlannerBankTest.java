// SPDX-License-Identifier: GPL-3.0-only
package colonist.jsettlers;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import soc.game.SOCGame;
import soc.game.SOCResourceConstants;

/** Verify the stock and tabletop resource-card menus the legacy worker sees. */
public final class TabletopPlannerBankTest {
    private static List<PlannerView.Choice> choices(SOCGame game, boolean monopoly) {
        List<PlannerView.Choice> menu = new ArrayList<>();
        PlannerView.addResourceCardChoices(game, menu, monopoly, true);
        return menu;
    }

    public static void main(String[] args) {
        System.setProperty("jsettlers.tabletopPractice", "true");
        SOCGame game = new SOCGame("tabletop planner");
        game.isPractice = true;
        if (PlannerView.publicBank(game) != null || !choices(game, false).isEmpty())
            throw new AssertionError("resource menu needs an actual public bank message");

        game.setTabletopBankSnapshot(new int[] {1, 0, 0, 0, 2});
        if (!Arrays.equals(PlannerView.publicBank(game), new int[] {2, 1, 0, 0, 0}))
            throw new AssertionError("bank must follow the policy's resource order");
        List<PlannerView.Choice> pair = choices(game, false);
        if (pair.size() != 2 || pair.get(0).resource != SOCResourceConstants.WOOD
                || pair.get(0).second != SOCResourceConstants.WOOD
                || pair.get(1).resource != SOCResourceConstants.WOOD
                || pair.get(1).second != SOCResourceConstants.CLAY)
            throw new AssertionError("only funded resource pairs are legal");

        game.setTabletopBankSnapshot(new int[] {0, 1, 0, 0, 0});
        List<PlannerView.Choice> single = choices(game, false);
        if (single.size() != 1 || single.get(0).resource != SOCResourceConstants.ORE || single.get(0).second != null)
            throw new AssertionError("the single remaining card is the only legal choice");
        game.setTabletopBankSnapshot(new int[5]);
        if (!choices(game, false).isEmpty())
            throw new AssertionError("empty bank cannot pay Year of Plenty");

        game.isPractice = false;
        List<PlannerView.Choice> unlimited = choices(game, true);
        if (PlannerView.publicBank(game) != null || unlimited.size() != 20
                || !unlimited.get(0).kind.equals("PLAY_MONOPOLY") || unlimited.get(0).resource != SOCResourceConstants.WOOD
                || !unlimited.get(1).kind.equals("PLAY_YEAR_OF_PLENTY") || unlimited.get(1).resource != SOCResourceConstants.WOOD
                || !unlimited.get(6).kind.equals("PLAY_MONOPOLY") || unlimited.get(6).resource != SOCResourceConstants.CLAY)
            throw new AssertionError("original menu order must remain intact outside tabletop");
        System.out.println("Legacy planner tabletop resource menu passed");
    }
}
