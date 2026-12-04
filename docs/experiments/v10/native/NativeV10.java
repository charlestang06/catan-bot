// SPDX-License-Identifier: GPL-3.0-only
import colonist.jsettlers.PlannerClient;
import colonist.jsettlers.PracticeReplayServer;
import java.nio.file.Paths;
import java.util.Properties;
import soc.server.SOCServer;

/** Run one four-robot game using the desktop Practice server and worker bridge. */
public final class NativeV10 {
    public static void main(String[] args) {
        Properties props = new Properties();
        // JSettlers requires built-ins to enable its bot-only scheduler.
        props.setProperty(SOCServer.PROP_JSETTLERS_STARTROBOTS, "4");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_START3P, "12," + PlannerClient.class.getName());
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_PERCENT3P, "100");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_BOTGAMES_TOTAL, "1");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_BOTGAMES_PARALLEL, "1");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_BOTGAMES_GAMETYPES, "1");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_BOTGAMES_WAIT__SEC, "12");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_BOTGAMES_SHUTDOWN, "Y");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_FAST__PAUSE__PERCENT, "0");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_TIMEOUT_TURN, "180");
        props.setProperty(SOCServer.PROP_JSETTLERS_GAME_DISALLOW_6PLAYER, "Y");
        props.setProperty(SOCServer.PROP_JSETTLERS_GAME_DISALLOW_SEA__BOARD, "Y");
        new PracticeReplayServer(SOCServer.PRACTICE_STRINGPORT, props, Paths.get(args[0])).start();
    }
}
