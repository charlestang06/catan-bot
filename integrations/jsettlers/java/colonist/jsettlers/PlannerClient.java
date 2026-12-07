// SPDX-License-Identifier: GPL-3.0-only
package colonist.jsettlers;

import soc.baseclient.ServerConnectInfo;
import soc.game.SOCGame;
import soc.message.SOCMessage;
import soc.message.SOCMessageForGame;
import soc.robot.SOCRobotBrain;
import soc.robot.SOCRobotClient;
import soc.util.CappedQueue;
import soc.util.SOCFeatureSet;
import soc.util.SOCRobotParameters;

/** Registers the public planner through JSettlers' third-party robot API. */
public final class PlannerClient extends SOCRobotClient {
    static final String JOKE_OPPONENT = "v10-joke";

    public static String opponentName() {
        String name = System.getenv().getOrDefault("CATAN_PRACTICE_OPPONENT", "v10");
        switch (name) {
        case "human-trained":
        case "v9-hand-forecast":
        case "v10-hand-forecast":
        case "v10-joint-hand-forecast":
        case "v10-stock-hands":
        case "v10-pilot":
        case "v10-ladder-forecast":
        case "v10-ladder":
        case "v10":
        case JOKE_OPPONENT:
        case "v8":
        case "v9-dynamic-control":
        case "v9-discard-heuristic":
        case "v9-discard-value":
        case "v9-discard-search":
        case "v9-negotiated":
        case "v9-learned-contest":
        case "v9-directed":
        case "v9-robber":
        case "v9-neural-value":
        case "v9-robber-neural-value": return name;
        default: return "v9-dynamic";
        }
    }

    static boolean usesHandForecast(String name) {
        return "v10-ladder-forecast".equals(name) || "v10-hand-forecast".equals(name)
                || "v10-joint-hand-forecast".equals(name) || "v9-hand-forecast".equals(name);
    }

    static boolean usesDynamicTrading(String name) {
        return JOKE_OPPONENT.equals(name) || usesHandForecast(name) || "v10".equals(name) || "v10-stock-hands".equals(name)
                || "v10-pilot".equals(name) || "v10-ladder".equals(name)
                || "v9-dynamic".equals(name) || "v9-dynamic-control".equals(name)
                || "v9-learned-contest".equals(name) || "v9-negotiated".equals(name)
                || "v9-discard-value".equals(name) || "v9-discard-search".equals(name)
                || "v9-discard-heuristic".equals(name);
    }

    public static String opponentLabel() {
        switch (opponentName()) {
        case "v9-hand-forecast": return "V9 opponents with hand forecasts";
        case "v10-hand-forecast": return "V10 pilot opponents with hand forecasts";
        case "v10-joint-hand-forecast": return "V10 opponents with joint trade scoring";
        case "v10-ladder-forecast": return "V10 price ladder with hand forecasts";
        case "v10": return "V10 individualized price ladder opponents";
        case JOKE_OPPONENT: return "V10 Joke (three bots vs. you)";
        case "v10-ladder": return "V10 plain price ladder opponents";
        case "v10-pilot":
        case "v10-stock-hands": return "V10 opponents with sampled hands";
        case "v9-dynamic":
        case "v9-discard-value": return "V9 whole-hand discards and dynamic trading";
        case "v9-dynamic-control": return "V9 original dynamic trading opponents";
        case "v9-negotiated": return "V9 negotiated pricing opponents";
        case "v9-discard-heuristic": return "V9 heuristic discards and dynamic trading";
        case "v9-discard-search": return "V9 experimental discard search";
        case "v9-learned-contest": return "V9 opponents (learned contested settlements)";
        case "v9-directed": return "V9 directed trading opponents";
        case "v9-robber": return "V9 experimental robber planner";
        case "v9-neural-value": return "V9 experimental neural economy";
        case "v9-robber-neural-value": return "V9 experimental robber planner and neural economy";
        case "human-trained": return "Human-trained opponents";
        default: return "V8 opponents";
        }
    }

    @Override
    public void treat(SOCMessage message) {
        if (message instanceof SOCMessageForGame) {
            String game = ((SOCMessageForGame) message).getGame();
            SOCRobotBrain brain = game == null ? null : robotBrains.get(game);
            if (brain instanceof PlannerBrain) {
                PlannerBrain planner = (PlannerBrain) brain;
                if (TabletopPractice.isMessage((SOCMessageForGame) message)) {
                    planner.tabletopUpdate(TabletopPractice.offer(message));
                    return;
                }
                if (!TabletopPractice.enabled(brain.getGame()))
                    planner.tradeReplies.observe(message);
            }
        }
        super.treat(message);
    }

    public PlannerClient(ServerConnectInfo server, String nickname, String password) {
        super(server, nickname, password);
        rbclass = getClass().getName();
    }

    @Override
    protected SOCFeatureSet buildClientFeats() {
        return new SOCFeatureSet(false, false);
    }

    @Override
    public SOCRobotBrain createBrain(SOCRobotParameters params, SOCGame game,
            CappedQueue<SOCMessage> messages) {
        return new PlannerBrain(this, params, game, messages);
    }
}
