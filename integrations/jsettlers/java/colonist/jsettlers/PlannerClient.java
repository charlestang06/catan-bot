// SPDX-License-Identifier: GPL-3.0-only
package colonist.jsettlers;

import soc.baseclient.ServerConnectInfo;
import soc.game.SOCGame;
import soc.message.SOCMessage;
import soc.robot.SOCRobotBrain;
import soc.robot.SOCRobotClient;
import soc.util.CappedQueue;
import soc.util.SOCFeatureSet;
import soc.util.SOCRobotParameters;

/** Registers the public planner through JSettlers' third-party robot API. */
public final class PlannerClient extends SOCRobotClient {
    public static boolean usesHumanTraining() {
        return "human-trained".equals(System.getenv("CATAN_PRACTICE_OPPONENT"));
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
