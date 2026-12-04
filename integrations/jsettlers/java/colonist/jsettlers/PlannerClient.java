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
    public static String opponentName() {
        String name = System.getenv("CATAN_PRACTICE_OPPONENT");
        return "human-trained".equals(name) || "v8".equals(name) ? name : "v9-dynamic";
    }

    public static String opponentLabel() {
        switch (opponentName()) {
        case "v9-dynamic": return "V9 dynamic trading opponents";
        case "human-trained": return "Human-trained opponents";
        default: return "V8 opponents";
        }
    }

    @Override
    public void treat(SOCMessage message) {
        if (message instanceof SOCMessageForGame && "v9-dynamic".equals(opponentName())) {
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
