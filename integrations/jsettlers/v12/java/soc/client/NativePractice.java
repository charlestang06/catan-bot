// SPDX-License-Identifier: GPL-3.0-only
package soc.client;

import java.util.concurrent.TimeUnit;
import javax.swing.SwingUtilities;
import osp.jsettlers.OSPRobotClient;
import osp.jsettlers.OSPServer;
import soc.server.SOCServer;

/** The stock Swing desktop with three V12 Compact256 robot connections. */
public final class NativePractice extends PlannerPractice {
    @Override
    protected SOCServer createPracticeServer() {
        return newServer();
    }

    private static SOCServer newServer() {
        return OSPServer.practice(properties(OSPRobotClient.class.getName()));
    }

    private static void checkConnections() throws Exception {
        SOCServer server = newServer();
        server.start();
        try {
            long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(20);
            while (server.getRobotCount() < 3 && System.nanoTime() < deadline) {
                Thread.sleep(25);
            }
            if (server.getRobotCount() != 3) {
                throw new IllegalStateException("Expected three " + OSPRobotClient.opponentLabel() + " clients in local Practice");
            }
            System.out.println("Three " + OSPRobotClient.opponentLabel() + " clients connected to local Practice.");
        } finally {
            server.stopServer();
        }
    }

    public static void main(String[] args) {
        if (args.length == 1 && args[0].equals("--smoke")) {
            try {
                checkConnections();
                System.exit(0);
            } catch (Exception error) {
                error.printStackTrace();
                System.exit(1);
            }
            return;
        }
        SwingUtilities.invokeLater(() -> showDesktop(NativePractice::new, OSPRobotClient.opponentLabel()));
    }
}
