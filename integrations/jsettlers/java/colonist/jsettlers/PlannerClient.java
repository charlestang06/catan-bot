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
    private static final String DEFAULT_OPPONENT = "v9-dynamic";

    public static String opponentName() {
        String name = System.getenv("CATAN_PRACTICE_OPPONENT");
        if (name == null) return DEFAULT_OPPONENT;
        switch (name) {
        case "v9-dynamic": case "v9-negotiated": case "v8": case "human-trained": return name;
        default: return DEFAULT_OPPONENT;
        }
    }

    static boolean usesMarket() {
        String name = opponentName();
        return "v9-dynamic".equals(name) || "v9-negotiated".equals(name);
    }

    public static String opponentLabel() {
        switch (opponentName()) {
        case "v9-dynamic": return "V9 dynamic trading opponents (pricing V1)";
        case "v9-negotiated": return "V9 dynamic trading opponents (negotiated pricing V2)";
        case "human-trained": return "Human-trained opponents";
        default: return "V8 opponents";
        }
    }

    @Override
    public void treat(SOCMessage message) {
        if (message instanceof SOCMessageForGame && usesMarket()) {
            String game = ((SOCMessageForGame) message).getGame();
            SOCRobotBrain brain = game == null ? null : robotBrains.get(game);
            if (brain instanceof PlannerBrain)
                ((PlannerBrain) brain).tradeReplies.observe(message);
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
