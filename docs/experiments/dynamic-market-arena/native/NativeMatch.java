// SPDX-License-Identifier: GPL-3.0-only
import colonist.jsettlers.PlannerClient;
import colonist.jsettlers.PracticeReplayServer;
import java.nio.file.Paths;
import java.util.Properties;
import soc.server.SOCServer;

/** Play one full classic game over the in-process Practice transport. */
public final class NativeMatch {
    public static void main(String[] args) {
        Properties props = new Properties();
        // JSettlers checks this count when enabling its robot-only scheduler.
        props.setProperty(SOCServer.PROP_JSETTLERS_STARTROBOTS, "4");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_START3P, "4," + PlannerClient.class.getName());
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_PERCENT3P, "100");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_BOTGAMES_TOTAL, "1");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_BOTGAMES_PARALLEL, "1");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_BOTGAMES_GAMETYPES, "1");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_BOTGAMES_WAIT__SEC, "3");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_BOTGAMES_SHUTDOWN, "Y");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_FAST__PAUSE__PERCENT, "0");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_TIMEOUT_TURN, "180");
        props.setProperty(SOCServer.PROP_JSETTLERS_GAME_DISALLOW_6PLAYER, "Y");
        props.setProperty(SOCServer.PROP_JSETTLERS_GAME_DISALLOW_SEA__BOARD, "Y");
        new PracticeReplayServer(SOCServer.PRACTICE_STRINGPORT, props, Paths.get(args[0])) {
            @Override
            public boolean setupLocalRobots(int fast, int smart) {
                // The scheduler accepts any connected robot, including built-ins.
                // Register only the four configured third-party clients, as in Practice.
                return super.setupLocalRobots(0, 0);
            }
        }.start();
    }
}
