// SPDX-License-Identifier: GPL-3.0-only
package soc.client;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Properties;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import catanbot.jsettlers.PlannerClient;
import osp.jsettlers.OSPRobotClient;
import osp.jsettlers.OSPServer;
import soc.robot.SOCRobotClient;
import soc.server.SOCServer;

/** One completed game on the same local in-process referee used by Swing Practice. */
public final class TabletopModelGame {
    private static boolean rosterReady(SOCServer server, Class<? extends SOCRobotClient> model) {
        for (int seat = 1; seat <= 4; seat++) {
            String name = "extrabot " + seat;
            if (server.getRobotConnection(name) == null)
                return false;
            SOCRobotClient client = server.getRobotClient(name);
            if (client == null || client.getClass() != model)
                throw new IllegalStateException("Practice robot " + name + " did not register as " + model.getName());
        }
        if (server.getRobotCount() != 4)
            throw new IllegalStateException("The headless Practice server also registered unexpected robots");
        return true;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 1 || !args[0].matches("v(?:8|9|10|11|12|13)")
                || !Boolean.getBoolean("jsettlers.tabletopPractice"))
            throw new IllegalArgumentException("Select a Practice policy and enable tabletop rules");
        boolean openSeat = args[0].equals("v11") || args[0].equals("v12") || args[0].equals("v13");
        Class<? extends SOCRobotClient> robot = openSeat ? OSPRobotClient.class : PlannerClient.class;
        Properties props = PlannerPractice.properties(robot.getName());
        props.setProperty(SOCServer.PROP_JSETTLERS_STARTROBOTS, "0");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_START3P, "4," + robot.getName());
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_BOTGAMES_SHUTDOWN, "Y");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_FAST__PAUSE__PERCENT, "0");

        // The pinned 2.6.10 automatic scheduler requires stock reserves and may seat them even at 100% third-party.
        // Leave its initial count at zero; register only the four model clients, then invoke ordinary game startup.
        Field remaining = SOCServer.class.getDeclaredField("numRobotOnlyGamesRemaining");
        Method play = SOCServer.class.getDeclaredMethod("startRobotOnlyGames", boolean.class, boolean.class);
        remaining.setAccessible(true);
        play.setAccessible(true);
        SOCServer server = OSPServer.practice(props);
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_BOTGAMES_TOTAL, "1");  // Let stock shutdown end this process.
        server.start();
        try {
            long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(30);
            while (!rosterReady(server, robot)) {
                if (System.nanoTime() >= deadline)
                    throw new IllegalStateException("Timed out waiting for four authenticated " + args[0] + " Practice robots");
                Thread.sleep(25);
            }
            CompletableFuture<Void> scheduled = new CompletableFuture<>();
            server.inQueue.post(() -> {
                try {
                    if (!rosterReady(server, robot))
                        throw new IllegalStateException("A Practice robot disconnected before scheduling");
                    System.out.println("Four Practice robots authenticated: " + robot.getName());
                    remaining.setInt(server, 1);
                    play.invoke(server, false, false);
                    if (server.getGame("~botsOnly~1") == null)
                        throw new IllegalStateException("The headless Practice game was not created");
                    scheduled.complete(null);
                } catch (ReflectiveOperationException | RuntimeException error) {
                    scheduled.completeExceptionally(error);
                }
            });
            scheduled.get(Math.max(1L, deadline - System.nanoTime()), TimeUnit.NANOSECONDS);
        } catch (Exception error) {
            server.stopServer("Headless tabletop startup failed");
            throw error;
        }
    }
}
