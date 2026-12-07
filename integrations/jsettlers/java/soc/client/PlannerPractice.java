// SPDX-License-Identifier: GPL-3.0-only
// Swing startup adapted from JSettlers2 SOCPlayerClient.
// Copyright (C) 2003 Robert S. Thomas
// Portions copyright (C) 2007-2021 Jeremy D Monin and 2012-2013 Paul Bilnoski.
package soc.client;

import colonist.jsettlers.PlannerClient;
import colonist.jsettlers.PracticeReplayServer;
import colonist.jsettlers.TabletopPractice;
import java.awt.BorderLayout;
import java.awt.Color;
import java.nio.file.Paths;
import java.util.Properties;
import java.util.function.Supplier;
import javax.swing.JFrame;
import javax.swing.SwingUtilities;
import javax.swing.UIManager;
import javax.swing.WindowConstants;
import soc.game.SOCGameOptionSet;
import soc.server.SOCServer;
import soc.util.Version;

/** Starts the stock Swing desktop with an agent-backed in-process Practice server. */
public class PlannerPractice extends SOCPlayerClient {
    @Override
    public boolean startPracticeGame(String name, SOCGameOptionSet options, boolean mainPanelActive) {
        ClientNetwork network = getNet();
        if (network.practiceServer == null) {
            network.practiceServer = createPracticeServer();
            network.practiceServer.start();
        }
        return super.startPracticeGame(name, TabletopPractice.classicOptions(options), mainPanelActive);
    }

    protected SOCServer createPracticeServer() {
        String directory = System.getProperty("catan.replayDir", "");
        return directory.isEmpty()
                ? new SOCServer(SOCServer.PRACTICE_STRINGPORT, properties(PlannerClient.class.getName()))
                : new PracticeReplayServer(SOCServer.PRACTICE_STRINGPORT,
                        properties(PlannerClient.class.getName()), Paths.get(directory));
    }

    protected static Properties properties(String robotClass) {
        Properties props = new Properties();
        props.setProperty(SOCServer.PROP_JSETTLERS_STARTROBOTS, "0");
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_START3P,
                "3," + robotClass);
        props.setProperty(SOCServer.PROP_JSETTLERS_BOTS_TIMEOUT_TURN, "180");
        props.setProperty(SOCServer.PROP_JSETTLERS_GAME_DISALLOW_6PLAYER, "Y");
        props.setProperty(SOCServer.PROP_JSETTLERS_GAME_DISALLOW_SEA__BOARD, "Y");
        return props;
    }

    protected static void showDesktop(Supplier<PlannerPractice> clientFactory, String opponent) {
        try {
            UIManager.setLookAndFeel(UIManager.getSystemLookAndFeelClassName());
        } catch (Exception ignored) {
            // The default Swing look and feel remains available.
        }

        PlannerPractice client = clientFactory.get();
        JFrame frame = new JFrame("JSettlers " + Version.version() + " · " + opponent);
        int scale = SwingMainDisplay.checkDisplayScaleFactor(frame);
        SwingMainDisplay.scaleUIManagerFonts(scale);
        Color[] colors = SwingMainDisplay.getForegroundBackgroundColors(false, false);
        if (colors != null) {
            frame.setBackground(colors[2]);
            frame.setForeground(colors[0]);
        }

        SwingMainDisplay display = new SwingMainDisplay(true, client, scale);
        client.setMainDisplay(display);
        frame.setDefaultCloseOperation(WindowConstants.DO_NOTHING_ON_CLOSE);
        frame.addWindowListener(display.createWindowAdapter());
        display.initVisualElements();
        frame.add(display, BorderLayout.CENTER);
        frame.setLocationByPlatform(true);
        frame.setSize(650 * scale, 400 * scale);
        frame.setVisible(true);
    }

    public static void main(String[] args) {
        SwingUtilities.invokeLater(() -> showDesktop(PlannerPractice::new, PlannerClient.opponentLabel()));
    }
}
