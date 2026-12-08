// SPDX-License-Identifier: GPL-3.0-only
package soc.web;

import catanbot.jsettlers.PracticeReplayServer;
import java.nio.file.Path;
import java.util.Properties;
import soc.server.SOCGameHandler;
import soc.server.SOCServer;

/** Adds the browser's trade confirmation to the existing public Practice replay recorder. */
public final class PlannerWebReplayServer extends PracticeReplayServer {
    private TradeConfirmation confirmations;

    public PlannerWebReplayServer(String socket, Properties settings) {
        super(socket, settings, Path.of(System.getProperty("catan.replayDir")));
    }

    /** Tabletop accepts and records trades through the authoritative fork handler. */
    public static SOCServer practice(Properties settings) {
        return new PracticeReplayServer(SOCServer.PRACTICE_STRINGPORT, settings,
                Path.of(System.getProperty("catan.replayDir")));
    }

    @Override
    protected SOCGameHandler buildGameHandler() {
        confirmations = new TradeConfirmation(this);
        return confirmations;
    }

    public TradeConfirmation confirmations() {
        return confirmations;
    }
}
